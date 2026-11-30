"""POST /tools/decide_next_step: the ElevenLabs webhook tool (contracts-v1 §1, ADR-002/004).

Always answers 200 with a DecisionResponse, except a bad tool secret (401). A malformed body
still gets the fallback line, so the agent ends politely instead of improvising.
"""

import hmac
import uuid
from typing import Annotated, Any

import structlog
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from pydantic import ValidationError

from voice_orchestrator.contracts import DecisionRequest, DecisionResponse
from voice_orchestrator.decision.engine import fallback_response
from voice_orchestrator.decision.service import DecisionService

log = structlog.get_logger(__name__)
router = APIRouter(tags=["tools"])


def _flatten(body: Any) -> dict[str, Any]:
    """Accept our flat schema or a {"parameters": {...}, "conversation_id": ...} envelope."""
    if not isinstance(body, dict):
        return {}
    params = body.get("parameters")
    if isinstance(params, dict):
        merged = {k: v for k, v in body.items() if k != "parameters"}
        merged.update(params)
        return merged
    return body


def _check_secret(request: Request, tenant_id: str, given: str | None) -> None:
    settings = request.app.state.settings
    expected = settings.tool_secrets.get(tenant_id)
    if expected is None:
        if settings.app_env in ("local", "test"):
            return
        raise HTTPException(401, "tool secret not configured for tenant")
    if given is None or not hmac.compare_digest(given, expected.get_secret_value()):
        raise HTTPException(401, "invalid tool secret")


@router.post("/tools/decide_next_step", response_model=DecisionResponse)
async def decide_next_step(
    request: Request,
    background: BackgroundTasks,
    x_tool_secret: Annotated[str | None, Header()] = None,
) -> DecisionResponse:
    service: DecisionService = request.app.state.decisions
    try:
        body = await request.json()
    except ValueError:
        body = None
    try:
        req = DecisionRequest.model_validate(_flatten(body))
    except ValidationError as exc:
        log.warning("decision_bad_request", errors=exc.error_count())
        return fallback_response(None, "unknown", str(uuid.uuid4()))
    _check_secret(request, req.tenant_id, x_tool_secret)
    result = await service.handle(req)
    background.add_task(service.after_response, result)
    return result.response
