"""Browser test calls (ADR-020) and live call views for the console (docs/specs/console-ui.md).

POST /tenants/{t}/test-call/session      signed ElevenLabs URL + dynamic variables for a lead
GET  /tenants/{t}/calls/{conversation}   current call state (Redis)
GET  /tenants/{t}/calls/{conversation}/events   server-sent decisions, replayed from the start
"""

from pathlib import Path
from typing import Annotated, Any

import httpx
import structlog
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select, update

from voice_orchestrator import tables
from voice_orchestrator.api.deps import (
    Principal,
    get_app_settings,
    require_tenant_access,
    sse_stream_response,
)
from voice_orchestrator.db import tenant_tx
from voice_orchestrator.decision.engine import render
from voice_orchestrator.decision.service import DecisionService
from voice_orchestrator.decision.store import stream_key
from voice_orchestrator.settings import Settings
from voice_orchestrator.tenants import TenantNotFoundError, find_pack, load_tenant

log = structlog.get_logger(__name__)
router = APIRouter(prefix="/tenants/{tenant_id}", tags=["calls"])


class SessionRequest(BaseModel):
    lead_id: str | None = None


class SessionResponse(BaseModel):
    signed_url: str
    agent_id: str
    pack_id: str
    pack_version: str
    dynamic_variables: dict[str, str]


async def _lead(request: Request, tenant_id: str, lead_id: str) -> dict[str, Any]:
    async with tenant_tx(request.app.state.engine, tenant_id) as conn:
        row = (
            (
                await conn.execute(
                    select(tables.leads).where(
                        (tables.leads.c.tenant_id == tenant_id)
                        & (tables.leads.c.external_id == lead_id)
                    )
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise HTTPException(404, "unknown lead")
        if row["status"] == "rejected":
            raise HTTPException(409, "lead was rejected at import; it cannot be called")
        if row["status"] == "ready":
            await conn.execute(
                update(tables.leads).where(tables.leads.c.id == row["id"]).values(status="called")
            )
        return dict(row)


@router.post("/test-call/session")
async def test_call_session(
    tenant_id: str,
    body: SessionRequest,
    request: Request,
    _: Annotated[Principal, Depends(require_tenant_access)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> SessionResponse:
    try:
        tenant = load_tenant(Path(settings.tenants_dir), tenant_id)
    except TenantNotFoundError as exc:
        raise HTTPException(404, "unknown tenant") from exc
    pack_id = tenant.packs[0]
    pack, _rules = find_pack(Path(settings.packs_dir), pack_id)
    agent_id = tenant.agents.get(pack_id) or settings.elevenlabs_agent_id
    if not agent_id:
        raise HTTPException(409, "No ElevenLabs agent set: ELEVENLABS_AGENT_ID or tenant agents")
    if settings.elevenlabs_api_key is None:
        raise HTTPException(409, "ELEVENLABS_API_KEY is not set on the API")

    variables = {
        **tenant.dynamic_variables,
        "tenant_id": tenant_id,
        "pack_id": pack_id,
        "pack_version": pack.meta.version,
        "lead_id": "",
        "first_name": "there",
        "lead_company": "their organisation",
        "lead_role": "a business contact",
    }
    if body.lead_id:
        lead = await _lead(request, tenant_id, body.lead_id)
        variables["lead_id"] = body.lead_id
        variables["first_name"] = lead["first_name"] or "there"
        # The lead's source is deliberately not sent: "how did you get my number" is answered
        # only by the tool's approved line (lead_policy), never by the agent from a variable.
        attrs = lead["attributes"] if isinstance(lead["attributes"], dict) else {}
        if str(attrs.get("company") or "").strip():
            variables["lead_company"] = str(attrs["company"]).strip()
        if str(attrs.get("role") or "").strip():
            variables["lead_role"] = str(attrs["role"]).strip()
    # One ElevenLabs agent can serve every tenant: its first message is {{first_message}} and
    # the persona comes from these variables (docs/setup/fruition-agent.md).
    variables["agent_name"] = pack.persona.agent_name
    variables["handoff_role"] = pack.persona.handoff_role
    variables["call_context"] = pack.classifier.context
    variables["first_message"] = render(pack.lines.first_message, variables)

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                f"{settings.elevenlabs_api_base}/v1/convai/conversation/get-signed-url",
                params={"agent_id": agent_id},
                headers={"xi-api-key": settings.elevenlabs_api_key.get_secret_value()},
            )
        resp.raise_for_status()
        signed_url = str(resp.json()["signed_url"])
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        log.warning("signed_url_failed", error=type(exc).__name__, status=status)
        raise HTTPException(
            502, f"ElevenLabs refused the session ({status or 'no response'})"
        ) from exc

    return SessionResponse(
        signed_url=signed_url,
        agent_id=agent_id,
        pack_id=pack_id,
        pack_version=pack.meta.version,
        dynamic_variables=variables,
    )


@router.get("/calls/{conversation_id}")
async def call_state(
    tenant_id: str,
    conversation_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_tenant_access)],
) -> dict[str, Any]:
    service: DecisionService = request.app.state.decisions
    state = await service.store.get(tenant_id, conversation_id)
    if state is None:
        raise HTTPException(404, "no decisions for this conversation yet")
    return state.model_dump(mode="json")


@router.get("/calls/{conversation_id}/events")
async def call_events(
    tenant_id: str,
    conversation_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_tenant_access)],
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    service: DecisionService = request.app.state.decisions
    return sse_stream_response(
        request, service.store, stream_key(tenant_id, conversation_id), "decision", last_event_id
    )
