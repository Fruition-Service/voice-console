"""Write-through of a decision to Postgres: the call row, the decision row and lead effects.

Runs after the response is sent (via arq worker or direct fallback), so it never adds to the
caller's wait. Inserts are idempotent so arq job retries are safe.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from voice_orchestrator import tables
from voice_orchestrator.contracts import CallState, DecisionRequest, DecisionResponse
from voice_orchestrator.db import tenant_tx

if TYPE_CHECKING:
    from voice_orchestrator.decision.service import DecisionResult


def serialize_decision_payload(result: "DecisionResult") -> dict[str, Any]:
    return {
        "request": result.request.model_dump(mode="json"),
        "response": result.response.model_dump(mode="json"),
        "state": None if result.state is None else result.state.model_dump(mode="json"),
        "lead_effect": result.lead_effect,
        "latency_ms": result.latency_ms,
        "at": result.at.isoformat(),
    }


async def persist_decision_payload(engine: AsyncEngine, payload: dict[str, Any]) -> None:
    req = DecisionRequest.model_validate(payload["request"])
    resp = DecisionResponse.model_validate(payload["response"])
    raw_state = payload.get("state")
    state = None if raw_state is None else CallState.model_validate(raw_state)
    lead_effect: str | None = payload.get("lead_effect")
    latency_ms = int(payload["latency_ms"])
    at = datetime.fromisoformat(str(payload["at"]))

    async with tenant_tx(engine, req.tenant_id) as conn:
        if state is not None:
            row = {
                "tenant_id": state.tenant_id,
                "conversation_id": state.conversation_id,
                "lead_id": state.lead_id,
                "pack_id": state.pack_id,
                "pack_version": state.pack_version,
                "state": state.state,
                "slots": state.slots,
                "objections": state.objections,
                "qualified": state.qualified,
                "disqualify_reason": state.disqualify_reason,
                "outcome": None if state.outcome is None else state.outcome.value,
                "started_at": state.started_at,
                "updated_at": state.updated_at,
            }
            stmt = insert(tables.calls).values(**row)
            await conn.execute(
                stmt.on_conflict_do_update(
                    index_elements=["tenant_id", "conversation_id"],
                    set_={
                        k: stmt.excluded[k]
                        for k in row
                        if k not in ("tenant_id", "conversation_id", "started_at")
                    },
                )
            )
        await conn.execute(
            insert(tables.decisions)
            .values(
                id=uuid.UUID(resp.decision_id),
                tenant_id=req.tenant_id,
                conversation_id=req.conversation_id,
                event=req.event.value,
                intent=resp.intent,
                state=resp.state,
                is_fallback=resp.is_fallback,
                latency_ms=latency_ms,
                request=req.model_dump(mode="json"),
                response=resp.model_dump(mode="json"),
                created_at=at,
            )
            .on_conflict_do_nothing(index_elements=["id"])
        )
        if lead_effect is None or not req.lead_id:
            return
        lead_match = (tables.leads.c.tenant_id == req.tenant_id) & (
            tables.leads.c.external_id == req.lead_id
        )
        if lead_effect == "dnc":
            phone = (
                await conn.execute(select(tables.leads.c.phone_e164).where(lead_match))
            ).scalar_one_or_none()
            if phone:
                await conn.execute(
                    insert(tables.dnc_numbers)
                    .values(
                        tenant_id=req.tenant_id,
                        phone_e164=phone,
                        source=f"call:{req.conversation_id}",
                    )
                    .on_conflict_do_nothing()
                )
            await conn.execute(
                update(tables.leads)
                .where(
                    lead_match
                    & func.array_position(tables.leads.c.reason_codes, "dnc_requested").is_(None)
                )
                .values(
                    reason_codes=func.array_append(tables.leads.c.reason_codes, "dnc_requested")
                )
            )
        await conn.execute(
            update(tables.leads)
            .where(lead_match & (tables.leads.c.status != "rejected"))
            .values(status="done", updated_at=func.now())
        )


async def persist_decision(engine: AsyncEngine, result: "DecisionResult") -> None:
    await persist_decision_payload(engine, serialize_decision_payload(result))
