"""Tenant list and read-only pack view for the console."""

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from voice_orchestrator.api.deps import (
    Principal,
    get_app_settings,
    require_tenant_access,
    require_user,
)
from voice_orchestrator.markets import MarketNotFoundError, load_market
from voice_orchestrator.settings import Settings
from voice_orchestrator.tenants import (
    PackNotFoundError,
    TenantNotFoundError,
    find_pack,
    load_tenant,
)
from voice_orchestrator.users import User

router = APIRouter(tags=["tenants"])


def _tenant_ids(tenants_dir: Path) -> list[str]:
    return sorted(p.parent.name for p in tenants_dir.glob("*/tenant.yaml"))


@router.get("/tenants")
async def list_tenants(
    user: Annotated[User, Depends(require_user)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> list[dict[str, Any]]:
    out = []
    tenants_dir = Path(settings.tenants_dir)
    for tid in _tenant_ids(tenants_dir):
        if not user.can_access(tid):
            continue
        cfg = load_tenant(tenants_dir, tid)
        out.append(
            {
                "tenant_id": tid,
                "display_name": cfg.display_name,
                "lifecycle": cfg.lifecycle,
                "packs": cfg.packs,
            }
        )
    return out


@router.get("/tenants/{tenant_id}")
async def get_tenant(
    tenant_id: str,
    _: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, Any]:
    try:
        cfg = load_tenant(Path(settings.tenants_dir), tenant_id)
    except TenantNotFoundError as exc:
        raise HTTPException(404, "unknown tenant") from exc
    return cfg.model_dump(mode="json")


@router.get("/tenants/{tenant_id}/markets")
async def get_markets(
    tenant_id: str,
    _: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> list[dict[str, Any]]:
    """The market compliance profiles this tenant may call into (ADR-026)."""
    try:
        cfg = load_tenant(Path(settings.tenants_dir), tenant_id)
    except TenantNotFoundError as exc:
        raise HTTPException(404, "unknown tenant") from exc
    out: list[dict[str, Any]] = []
    for code in cfg.markets:
        try:
            out.append(load_market(Path(settings.markets_dir), code).model_dump(mode="json"))
        except MarketNotFoundError:
            out.append({"code": code, "status": "missing"})
    return out


@router.get("/tenants/{tenant_id}/packs/{pack_id}")
async def get_pack(
    tenant_id: str,
    pack_id: str,
    _: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, Any]:
    try:
        cfg = load_tenant(Path(settings.tenants_dir), tenant_id)
    except TenantNotFoundError as exc:
        raise HTTPException(404, "unknown tenant") from exc
    if pack_id not in cfg.packs:
        raise HTTPException(404, "pack not enabled for this tenant")
    try:
        pack, rules = find_pack(Path(settings.packs_dir), pack_id)
    except PackNotFoundError as exc:
        raise HTTPException(404, "unknown pack") from exc
    return {"pack": pack.model_dump(mode="json"), "rules": rules.model_dump(mode="json")}
