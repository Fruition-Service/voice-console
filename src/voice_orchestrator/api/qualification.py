"""Abstract qualification steps, rule builder, and worker-executed lead actions."""

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from voice_orchestrator.api.deps import (
    Principal,
    get_app_settings,
    require_tenant_access,
    sse_stream_response,
)
from voice_orchestrator.compiler.loader import PackLoadError
from voice_orchestrator.decision.service import DecisionService
from voice_orchestrator.decision.store import qual_stream_key
from voice_orchestrator.qualification.service import (
    FlowConfigUpdate,
    FlowConfigView,
    QualificationActionRequest,
    enqueue_qualification_action,
    get_flow_config,
    list_qualification_runs,
    reset_flow_config,
    save_flow_config,
    workbench_conversation_id,
)
from voice_orchestrator.settings import Settings
from voice_orchestrator.tenants import PackNotFoundError, TenantNotFoundError

router = APIRouter(prefix="/tenants/{tenant_id}/qualification", tags=["qualification"])


@router.get("/flows/{pack_id}", response_model=FlowConfigView)
async def read_flow(
    tenant_id: str,
    pack_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> FlowConfigView:
    try:
        return await get_flow_config(
            request.app.state.engine,
            Path(settings.packs_dir),
            Path(settings.tenants_dir),
            tenant_id,
            pack_id,
        )
    except (TenantNotFoundError, PackNotFoundError, ValueError) as exc:
        raise HTTPException(404, str(exc)) from exc


@router.put("/flows/{pack_id}", response_model=FlowConfigView)
async def update_flow(
    tenant_id: str,
    pack_id: str,
    body: FlowConfigUpdate,
    request: Request,
    principal: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> FlowConfigView:
    if not principal.is_admin:
        raise HTTPException(403, "admin access required to modify qualification flows")
    actor = principal.user.email if principal.user else "admin_key"
    try:
        return await save_flow_config(
            request.app.state.engine,
            request.app.state.redis,
            Path(settings.packs_dir),
            Path(settings.tenants_dir),
            tenant_id,
            pack_id,
            body,
            actor_email=actor,
        )
    except (TenantNotFoundError, PackNotFoundError) as exc:
        raise HTTPException(404, str(exc)) from exc
    except (PackLoadError, ValidationError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/flows/{pack_id}/reset", response_model=FlowConfigView)
async def reset_flow(
    tenant_id: str,
    pack_id: str,
    request: Request,
    principal: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> FlowConfigView:
    if not principal.is_admin:
        raise HTTPException(403, "admin access required to reset qualification flows")
    try:
        return await reset_flow_config(
            request.app.state.engine,
            request.app.state.redis,
            Path(settings.packs_dir),
            Path(settings.tenants_dir),
            tenant_id,
            pack_id,
        )
    except (TenantNotFoundError, PackNotFoundError, ValueError) as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/actions")
async def trigger_action(
    tenant_id: str,
    body: QualificationActionRequest,
    request: Request,
    principal: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, Any]:
    actor = principal.user.email if principal.user else "admin_key"
    try:
        return await enqueue_qualification_action(
            request.app.state.engine,
            request.app.state.redis,
            request.app.state.arq,
            packs_dir=Path(settings.packs_dir),
            tenants_dir=Path(settings.tenants_dir),
            tenant_id=tenant_id,
            req=body,
            actor_email=actor,
        )
    except (TenantNotFoundError, PackNotFoundError) as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/actions")
async def list_actions(
    tenant_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_tenant_access)],
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[dict[str, Any]]:
    return await list_qualification_runs(request.app.state.engine, tenant_id, limit=limit)


@router.get("/workbench/{lead_id}")
async def workbench_state(
    tenant_id: str,
    lead_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_tenant_access)],
) -> dict[str, Any]:
    service: DecisionService = request.app.state.decisions
    conv_id = workbench_conversation_id(tenant_id, lead_id)
    state = await service.store.get(tenant_id, conv_id)
    return {
        "conversation_id": conv_id,
        "state": None if state is None else state.model_dump(mode="json"),
    }


@router.get("/events")
async def qualification_events(
    tenant_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_tenant_access)],
    last_event_id: Annotated[str | None, Header()] = None,
    after: Annotated[str | None, Query()] = None,
) -> StreamingResponse:
    service: DecisionService = request.app.state.decisions
    return sse_stream_response(
        request,
        service.store,
        qual_stream_key(tenant_id),
        "qualification",
        last_event_id or after,
    )
