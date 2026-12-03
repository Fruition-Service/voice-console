"""Import a lead file for a tenant: read -> screen (ADR-021) -> store -> report.

The same `import_rows` path is used by uploads now and by CRM connector syncs later.
"""

import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import case, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from voice_orchestrator import tables
from voice_orchestrator.connectors.tabular import LeadFileError, read_lead_file
from voice_orchestrator.contracts import ImportReport, LeadStatus
from voice_orchestrator.db import tenant_tx
from voice_orchestrator.gate.lead_screen import ScreenedRow, missing_columns, screen_rows
from voice_orchestrator.qualification.service import apply_flow_override
from voice_orchestrator.tenants import find_pack, load_tenant


async def import_lead_file(
    engine: AsyncEngine,
    *,
    tenants_dir: Path,
    packs_dir: Path,
    tenant_id: str,
    filename: str,
    data: bytes,
    pack_id: str | None = None,
    redis: Redis | None = None,
) -> ImportReport:
    rows = read_lead_file(filename, data)
    return await import_rows(
        engine,
        tenants_dir=tenants_dir,
        packs_dir=packs_dir,
        tenant_id=tenant_id,
        rows=rows,
        source=f"upload:{Path(filename).name}",
        pack_id=pack_id,
        redis=redis,
    )


async def import_rows(
    engine: AsyncEngine,
    *,
    tenants_dir: Path,
    packs_dir: Path,
    tenant_id: str,
    rows: list[dict[str, str]],
    source: str,
    pack_id: str | None = None,
    redis: Redis | None = None,
) -> ImportReport:
    tenant = load_tenant(tenants_dir, tenant_id)
    pack_id = pack_id or tenant.packs[0]
    if pack_id not in tenant.packs:
        raise LeadFileError(f"pack {pack_id!r} is not enabled for tenant {tenant_id!r}")
    base_pack, base_rules = find_pack(packs_dir, pack_id)
    _, rules = await apply_flow_override(engine, redis, tenant_id, base_pack, base_rules)
    mapping = tenant.crm.mapping
    if not rows:
        raise LeadFileError("the file has no data rows")
    missing = missing_columns(list(rows[0].keys()), mapping)
    if missing:
        raise LeadFileError(f"missing required columns: {', '.join(missing)}")

    import_id = uuid.uuid4()
    async with tenant_tx(engine, tenant_id) as conn:
        dnc = set((await conn.execute(select(tables.dnc_numbers.c.phone_e164))).scalars())
        existing = {
            phone: ext
            for phone, ext in await conn.execute(
                select(tables.leads.c.phone_e164, tables.leads.c.external_id).where(
                    tables.leads.c.phone_e164.is_not(None),
                    # Rejected rows never own a phone number.
                    tables.leads.c.status != LeadStatus.REJECTED.value,
                )
            )
            if ext is not None
        }
        screened = screen_rows(
            rows,
            tenant_id=tenant_id,
            mapping=mapping,
            lead_rules=rules.lead_rules,
            default_country=tenant.default_country,
            dnc_phones=dnc,
            existing_phone_owner=existing,
            lead_policy=tenant.lead_policy,
        )
        report = _report(import_id, tenant_id, source, screened)
        await conn.execute(
            insert(tables.lead_imports).values(
                id=import_id,
                tenant_id=tenant_id,
                pack_id=pack_id,
                source=source,
                report=report.model_dump(mode="json"),
            )
        )
        for row in screened:
            await _store(conn, tenant_id, pack_id, import_id, row)
    return report


def _report(
    import_id: uuid.UUID, tenant_id: str, source: str, screened: list[ScreenedRow]
) -> ImportReport:
    rejected = [r.check for r in screened if r.check.status is LeadStatus.REJECTED]
    by_reason = Counter(code.split(":")[0] if code.startswith("missing_field") else code
                        for c in rejected for code in c.reason_codes)  # fmt: skip
    return ImportReport(
        import_id=str(import_id),
        tenant_id=tenant_id,
        source=source,
        total=len(screened),
        ready=len(screened) - len(rejected),
        rejected=len(rejected),
        rejected_by_reason=dict(by_reason),
        checks=rejected,
        created_at=datetime.now(UTC),
    )


async def _store(
    conn: Any, tenant_id: str, pack_id: str, import_id: uuid.UUID, row: ScreenedRow
) -> None:
    lead = row.lead
    f = row.fields
    values = {
        "id": uuid.uuid4(),
        "tenant_id": tenant_id,
        "pack_id": pack_id,
        "external_id": f["external_id"] or None,
        "phone_e164": f["phone_e164"] or None,
        "first_name": f["first_name"] or None,
        "last_name": f["last_name"] or None,
        "state": f["state"] or None,
        "timezone": lead.timezone if lead else None,
        "consent": lead.consent if lead else None,
        "attributes": lead.attributes if lead else {},
        "status": row.check.status.value,
        "reason_codes": row.check.reason_codes,
        "raw": row.raw,
        "import_id": import_id,
    }
    stmt = insert(tables.leads).values(**values)
    if values["external_id"] is None or "duplicate_external_id" in row.check.reason_codes:
        # No stable key (or a repeat inside this file): keep the row for the audit trail only.
        values["external_id"] = None
        await conn.execute(insert(tables.leads).values(**values))
        return
    # Re-import of the same lead updates it (idempotent on tenant + external_id), but never
    # resets a lead that has already been called.
    leads = tables.leads
    update: dict[str, Any] = {
        k: stmt.excluded[k] for k in values if k not in ("id", "tenant_id", "external_id")
    }
    update["status"] = case(
        (leads.c.status.in_(["called", "done"]), leads.c.status), else_=stmt.excluded.status
    )
    update["updated_at"] = datetime.now(UTC)
    await conn.execute(
        stmt.on_conflict_do_update(constraint="uq_leads_tenant_external", set_=update)
    )
