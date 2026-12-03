"""Knowledge base for the console: list documents, ingest a pack's folder, search (ADR-024)."""

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from voice_orchestrator.api.deps import Principal, get_app_settings, require_tenant_access
from voice_orchestrator.compiler.loader import PackLoadError
from voice_orchestrator.knowledge import store
from voice_orchestrator.knowledge.embed import embedder_from_settings
from voice_orchestrator.knowledge.pack_source import pack_documents
from voice_orchestrator.settings import Settings
from voice_orchestrator.tenants import (
    PackNotFoundError,
    TenantConfig,
    TenantNotFoundError,
    find_pack,
    find_pack_dir,
    load_tenant,
)

router = APIRouter(prefix="/tenants/{tenant_id}/knowledge", tags=["knowledge"])


def _tenant_pack(
    settings: Settings, tenant_id: str, pack_id: str | None
) -> tuple[TenantConfig, str]:
    try:
        tenant = load_tenant(Path(settings.tenants_dir), tenant_id)
    except TenantNotFoundError as exc:
        raise HTTPException(404, "unknown tenant") from exc
    pack_id = pack_id or tenant.packs[0]
    if pack_id not in tenant.packs:
        raise HTTPException(404, "pack not enabled for this tenant")
    return tenant, pack_id


@router.get("")
async def knowledge_overview(
    tenant_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    pack_id: str | None = None,
) -> dict[str, Any]:
    _tenant, pack_id = _tenant_pack(settings, tenant_id, pack_id)
    embedder, off_reason = embedder_from_settings(settings)
    try:
        pack, _rules = find_pack(Path(settings.packs_dir), pack_id)
    except (PackNotFoundError, PackLoadError) as exc:
        raise HTTPException(404, "pack not found") from exc
    knowledge = pack.knowledge
    return {
        "pack_id": pack_id,
        "mode": "vector" if embedder else "keyword",
        "mode_reason": off_reason,
        "embedding_model": settings.embedding_model if embedder else None,
        "config": None if knowledge is None else knowledge.model_dump(mode="json"),
        "documents": await store.list_documents(request.app.state.engine, tenant_id, pack_id),
    }


@router.post("/ingest")
async def ingest_pack_folder(
    tenant_id: str,
    request: Request,
    principal: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    pack_id: str | None = None,
) -> dict[str, Any]:
    if not principal.is_admin:
        raise HTTPException(403, "admins only")
    _tenant, pack_id = _tenant_pack(settings, tenant_id, pack_id)
    try:
        pack_dir = find_pack_dir(Path(settings.packs_dir), pack_id)
    except PackNotFoundError as exc:
        raise HTTPException(404, "pack not found") from exc
    docs = pack_documents(pack_dir, tenant_id, pack_id)
    embedder, off_reason = embedder_from_settings(settings)
    report = await store.ingest(
        request.app.state.engine,
        docs,
        tenant_id=tenant_id,
        pack_id=pack_id,
        embedder=embedder,
        embedder_off_reason=off_reason,
    )
    return report.__dict__


@router.get("/search")
async def search_knowledge(
    tenant_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    q: Annotated[str, Query(min_length=1, max_length=500)],
    pack_id: str | None = None,
    k: Annotated[int, Query(ge=1, le=10)] = 5,
) -> dict[str, Any]:
    _tenant, pack_id = _tenant_pack(settings, tenant_id, pack_id)
    pack, _rules = find_pack(Path(settings.packs_dir), pack_id)
    min_score = pack.knowledge.min_score if pack.knowledge else 0.5
    embedder, _off = embedder_from_settings(settings)
    result = await store.search(
        request.app.state.engine,
        tenant_id=tenant_id,
        pack_id=pack_id,
        query=q,
        k=k,
        min_score=min_score,
        embedder=embedder,
    )
    return {
        "mode": result.mode,
        "warning": result.warning,
        "min_score": min_score if result.mode == "vector" else None,
        "hits": [h.model_dump(mode="json") for h in result.hits],
    }
