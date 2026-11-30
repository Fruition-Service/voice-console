"""Lead import API (ADR-021). Signed-in user with tenant access, or X-Admin-Key."""

import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from sqlalchemy import func, select

from voice_orchestrator import tables
from voice_orchestrator.api.deps import get_app_settings, require_tenant_access
from voice_orchestrator.connectors.lead_import import import_lead_file
from voice_orchestrator.connectors.tabular import LeadFileError
from voice_orchestrator.contracts import ImportReport, LeadStatus
from voice_orchestrator.db import tenant_tx
from voice_orchestrator.tenants import PackNotFoundError, TenantNotFoundError

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


router = APIRouter(
    prefix="/tenants/{tenant_id}/leads",
    tags=["leads"],
    dependencies=[Depends(require_tenant_access)],
)


@router.post("/import", response_model=ImportReport)
async def import_leads(
    request: Request,
    tenant_id: str,
    file: Annotated[UploadFile, File(description=".csv or .xlsx with a header row")],
    pack_id: Annotated[str | None, Query()] = None,
) -> ImportReport:
    settings = get_app_settings(request)
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "file is larger than 10 MB")
    try:
        return await import_lead_file(
            request.app.state.engine,
            tenants_dir=Path(settings.tenants_dir),
            packs_dir=Path(settings.packs_dir),
            tenant_id=tenant_id,
            filename=file.filename or "upload",
            data=data,
            pack_id=pack_id,
            redis=request.app.state.redis,
        )
    except TenantNotFoundError as exc:
        raise HTTPException(404, f"unknown tenant {exc}") from exc
    except PackNotFoundError as exc:
        raise HTTPException(404, f"unknown pack {exc}") from exc
    except LeadFileError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/imports")
async def list_imports(
    request: Request,
    tenant_id: str,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[dict[str, Any]]:
    li = tables.lead_imports
    query = (
        select(li.c.id, li.c.pack_id, li.c.source, li.c.report, li.c.created_at)
        .order_by(li.c.created_at.desc())
        .limit(limit)
    )
    async with tenant_tx(request.app.state.engine, tenant_id) as conn:
        rows = (await conn.execute(query)).all()
    return [
        {
            "import_id": str(r.id),
            "pack_id": r.pack_id,
            "source": r.source,
            "created_at": r.created_at,
            "total": r.report["total"],
            "ready": r.report["ready"],
            "rejected": r.report["rejected"],
            "rejected_by_reason": r.report["rejected_by_reason"],
        }
        for r in rows
    ]


@router.get("/imports/{import_id}", response_model=ImportReport)
async def get_import(request: Request, tenant_id: str, import_id: uuid.UUID) -> ImportReport:
    async with tenant_tx(request.app.state.engine, tenant_id) as conn:
        report = await conn.scalar(
            select(tables.lead_imports.c.report).where(tables.lead_imports.c.id == import_id)
        )
    if report is None:
        raise HTTPException(404, "import not found")
    return ImportReport.model_validate(report)


@router.get("")
async def list_leads(
    request: Request,
    tenant_id: str,
    status: Annotated[LeadStatus | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict[str, Any]:
    leads = tables.leads
    cols = [
        leads.c.external_id, leads.c.phone_e164, leads.c.first_name, leads.c.last_name,
        leads.c.state, leads.c.timezone, leads.c.consent, leads.c.attributes, leads.c.status,
        leads.c.reason_codes, leads.c.pack_id, leads.c.updated_at,
    ]  # fmt: skip
    query = select(*cols).order_by(leads.c.updated_at.desc()).limit(limit)
    counts_q = select(leads.c.status, func.count()).group_by(leads.c.status)
    if status is not None:
        query = query.where(leads.c.status == status.value)
    async with tenant_tx(request.app.state.engine, tenant_id) as conn:
        rows = [dict(r._mapping) for r in await conn.execute(query)]
        counts = {s: n for s, n in await conn.execute(counts_q)}
    return {"counts": counts, "leads": rows}
