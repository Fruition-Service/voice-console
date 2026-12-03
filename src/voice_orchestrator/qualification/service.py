"""Abstract qualification flow overrides and worker-executed lead actions."""

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import structlog
from arq.connections import ArqRedis
from pydantic import BaseModel, ConfigDict, Field
from redis.asyncio import Redis
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from voice_orchestrator import tables
from voice_orchestrator.compiler.loader import validate_pack_rules
from voice_orchestrator.contracts import (
    CallState,
    Computed,
    DecisionEvent,
    DecisionRequest,
    FlowState,
    LeadStatus,
    Outcome,
    Pack,
    Rule,
    RuleSet,
)
from voice_orchestrator.db import tenant_tx
from voice_orchestrator.decision.classify import keyword_category
from voice_orchestrator.decision.engine import decide, new_call_state
from voice_orchestrator.decision.persist import persist_decision_payload
from voice_orchestrator.decision.store import CallStore, qual_stream_key
from voice_orchestrator.gate.lead_screen import screen_rows
from voice_orchestrator.tenants import TenantConfig, find_pack, load_tenant

log = structlog.get_logger(__name__)

FLOW_CACHE_TTL_SECS = 24 * 3600

ActionKind = Literal[
    "step_answer",
    "re_screen_batch",
    "qualify_pool",
    "seed_pool",
    "mark_dnc",
    "book_callback",
    "qualify_transfer",
    "disqualify",
    "reset_ready",
]


class FlowConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    flow: list[FlowState] = Field(min_length=1)
    rules: list[Rule] = Field(default_factory=list)
    lead_rules: list[Rule] = Field(default_factory=list)
    computed: list[Computed] = Field(default_factory=list)
    is_active: bool = True


class FlowConfigView(BaseModel):
    tenant_id: str
    pack_id: str
    name: str
    source: Literal["db", "yaml"]
    is_active: bool
    flow: list[FlowState]
    rules: list[Rule]
    lead_rules: list[Rule]
    computed: list[Computed]
    yaml_baseline: FlowConfigUpdate
    updated_by: str | None = None
    updated_at: datetime | None = None


class QualificationActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pack_id: str | None = None
    lead_id: str | None = None
    action: ActionKind
    payload: dict[str, Any] = Field(default_factory=dict)


def flow_cache_key(tenant_id: str, pack_id: str) -> str:
    return f"flow_override:{tenant_id}:{pack_id}"


def workbench_conversation_id(tenant_id: str, lead_id: str) -> str:
    return f"wb-{tenant_id}-{lead_id}"


def _merge_pack(
    base_pack: Pack,
    flow: list[FlowState],
    rules: list[Rule],
    lead_rules: list[Rule],
    computed: list[Computed],
) -> tuple[Pack, RuleSet]:
    merged_pack = Pack.model_validate({**base_pack.model_dump(mode="python"), "flow": flow})
    merged_rules = RuleSet(rules=rules, lead_rules=lead_rules, computed=computed)
    validate_pack_rules(merged_pack, merged_rules)
    return merged_pack, merged_rules


async def _write_flow_cache(
    redis: Redis | None, tenant_id: str, pack_id: str, data: dict[str, Any] | None
) -> None:
    if redis is None:
        return
    key = flow_cache_key(tenant_id, pack_id)
    if data is None:
        await redis.set(key, json.dumps({"active": False}), ex=FLOW_CACHE_TTL_SECS)
        return
    await redis.set(key, json.dumps({"active": True, **data}), ex=FLOW_CACHE_TTL_SECS)


async def apply_flow_override(
    engine: AsyncEngine,
    redis: Redis | None,
    tenant_id: str,
    base_pack: Pack,
    base_rules: RuleSet,
) -> tuple[Pack, RuleSet]:
    pack_id = base_pack.meta.id
    override: dict[str, Any] | None = None
    if redis is not None:
        cached = await redis.get(flow_cache_key(tenant_id, pack_id))
        if cached is not None:
            parsed = json.loads(cached)
            if not parsed.get("active"):
                return base_pack, base_rules
            override = parsed

    if override is None:
        async with tenant_tx(engine, tenant_id) as conn:
            row = (
                (
                    await conn.execute(
                        select(tables.qualification_flows).where(
                            (tables.qualification_flows.c.tenant_id == tenant_id)
                            & (tables.qualification_flows.c.pack_id == pack_id)
                        )
                    )
                )
                .mappings()
                .first()
            )
        if row is None or not row["is_active"]:
            await _write_flow_cache(redis, tenant_id, pack_id, None)
            return base_pack, base_rules
        override = {
            "flow": row["flow"],
            "rules": row["rules"],
            "lead_rules": row["lead_rules"],
            "computed": row["computed"],
        }
        await _write_flow_cache(redis, tenant_id, pack_id, override)

    return _merge_pack(
        base_pack,
        [FlowState.model_validate(x) for x in override["flow"]],
        [Rule.model_validate(x) for x in override["rules"]],
        [Rule.model_validate(x) for x in override["lead_rules"]],
        [Computed.model_validate(x) for x in override["computed"]],
    )


async def resolve_pack_and_rules(
    engine: AsyncEngine,
    redis: Redis | None,
    packs_dir: Path,
    tenants_dir: Path,
    tenant_id: str,
    pack_id: str,
) -> tuple[TenantConfig, Pack, RuleSet]:
    tenant = load_tenant(tenants_dir, tenant_id)
    if pack_id not in tenant.packs:
        raise ValueError(f"pack {pack_id!r} is not enabled for tenant {tenant_id!r}")
    base_pack, base_rules = find_pack(packs_dir, pack_id)
    merged_pack, merged_rules = await apply_flow_override(
        engine, redis, tenant_id, base_pack, base_rules
    )
    return tenant, merged_pack, merged_rules


async def get_flow_config(
    engine: AsyncEngine,
    packs_dir: Path,
    tenants_dir: Path,
    tenant_id: str,
    pack_id: str,
) -> FlowConfigView:
    tenant = load_tenant(tenants_dir, tenant_id)
    if pack_id not in tenant.packs:
        raise ValueError(f"pack {pack_id!r} is not enabled for tenant {tenant_id!r}")
    base_pack, base_rules = find_pack(packs_dir, pack_id)
    baseline = FlowConfigUpdate(
        name=f"{base_pack.meta.id} (YAML baseline)",
        flow=base_pack.flow,
        rules=base_rules.rules,
        lead_rules=base_rules.lead_rules,
        computed=base_rules.computed,
        is_active=False,
    )
    async with tenant_tx(engine, tenant_id) as conn:
        row = (
            (
                await conn.execute(
                    select(tables.qualification_flows).where(
                        (tables.qualification_flows.c.tenant_id == tenant_id)
                        & (tables.qualification_flows.c.pack_id == pack_id)
                    )
                )
            )
            .mappings()
            .first()
        )
    if row is None:
        return FlowConfigView(
            tenant_id=tenant_id,
            pack_id=pack_id,
            name=baseline.name,
            source="yaml",
            is_active=False,
            flow=baseline.flow,
            rules=baseline.rules,
            lead_rules=baseline.lead_rules,
            computed=baseline.computed,
            yaml_baseline=baseline,
        )
    return FlowConfigView(
        tenant_id=tenant_id,
        pack_id=pack_id,
        name=row["name"],
        source="db",
        is_active=bool(row["is_active"]),
        flow=[FlowState.model_validate(x) for x in row["flow"]],
        rules=[Rule.model_validate(x) for x in row["rules"]],
        lead_rules=[Rule.model_validate(x) for x in row["lead_rules"]],
        computed=[Computed.model_validate(x) for x in row["computed"]],
        yaml_baseline=baseline,
        updated_by=row["updated_by"],
        updated_at=row["updated_at"],
    )


async def save_flow_config(
    engine: AsyncEngine,
    redis: Redis | None,
    packs_dir: Path,
    tenants_dir: Path,
    tenant_id: str,
    pack_id: str,
    body: FlowConfigUpdate,
    *,
    actor_email: str | None,
) -> FlowConfigView:
    tenant = load_tenant(tenants_dir, tenant_id)
    if pack_id not in tenant.packs:
        raise ValueError(f"pack {pack_id!r} is not enabled for tenant {tenant_id!r}")
    base_pack, _ = find_pack(packs_dir, pack_id)
    merged_pack, merged_rules = _merge_pack(
        base_pack, body.flow, body.rules, body.lead_rules, body.computed
    )
    flow_json = [s.model_dump(mode="json") for s in merged_pack.flow]
    rules_json = [r.model_dump(mode="json") for r in merged_rules.rules]
    lead_rules_json = [r.model_dump(mode="json") for r in merged_rules.lead_rules]
    computed_json = [c.model_dump(mode="json") for c in merged_rules.computed]

    async with tenant_tx(engine, tenant_id) as conn:
        stmt = insert(tables.qualification_flows).values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            pack_id=pack_id,
            name=body.name,
            flow=flow_json,
            rules=rules_json,
            lead_rules=lead_rules_json,
            computed=computed_json,
            is_active=body.is_active,
            updated_by=actor_email,
        )
        await conn.execute(
            stmt.on_conflict_do_update(
                constraint="uq_qualification_flows_tenant_pack",
                set_={
                    "name": stmt.excluded.name,
                    "flow": stmt.excluded.flow,
                    "rules": stmt.excluded.rules,
                    "lead_rules": stmt.excluded.lead_rules,
                    "computed": stmt.excluded.computed,
                    "is_active": stmt.excluded.is_active,
                    "updated_by": stmt.excluded.updated_by,
                    "updated_at": func.now(),
                },
            )
        )
    if body.is_active:
        await _write_flow_cache(
            redis,
            tenant_id,
            pack_id,
            {
                "flow": flow_json,
                "rules": rules_json,
                "lead_rules": lead_rules_json,
                "computed": computed_json,
            },
        )
    else:
        await _write_flow_cache(redis, tenant_id, pack_id, None)
    return await get_flow_config(engine, packs_dir, tenants_dir, tenant_id, pack_id)


async def reset_flow_config(
    engine: AsyncEngine,
    redis: Redis | None,
    packs_dir: Path,
    tenants_dir: Path,
    tenant_id: str,
    pack_id: str,
) -> FlowConfigView:
    async with tenant_tx(engine, tenant_id) as conn:
        await conn.execute(
            delete(tables.qualification_flows).where(
                (tables.qualification_flows.c.tenant_id == tenant_id)
                & (tables.qualification_flows.c.pack_id == pack_id)
            )
        )
    await _write_flow_cache(redis, tenant_id, pack_id, None)
    return await get_flow_config(engine, packs_dir, tenants_dir, tenant_id, pack_id)


async def _publish_run_event(store: CallStore, tenant_id: str, event: dict[str, Any]) -> None:
    try:
        await store.publish_stream(qual_stream_key(tenant_id), event)
    except Exception as exc:
        log.warning("qualification_stream_publish_failed", error=type(exc).__name__)


async def _set_run_status(
    engine: AsyncEngine,
    store: CallStore,
    *,
    run_id: uuid.UUID,
    tenant_id: str,
    pack_id: str,
    lead_id: str | None,
    action: str,
    status: str,
    result: dict[str, Any],
) -> None:
    async with tenant_tx(engine, tenant_id) as conn:
        await conn.execute(
            update(tables.qualification_runs)
            .where(tables.qualification_runs.c.id == run_id)
            .values(status=status, result=result, updated_at=func.now())
        )
    await _publish_run_event(
        store,
        tenant_id,
        {
            "run_id": str(run_id),
            "tenant_id": tenant_id,
            "pack_id": pack_id,
            "lead_id": lead_id,
            "action": action,
            "status": status,
            "result": result,
            "at": datetime.now(UTC).isoformat(),
        },
    )


async def enqueue_qualification_action(
    engine: AsyncEngine,
    redis: Redis,
    arq: ArqRedis | None,
    *,
    packs_dir: Path,
    tenants_dir: Path,
    tenant_id: str,
    req: QualificationActionRequest,
    actor_email: str | None,
) -> dict[str, Any]:
    tenant = load_tenant(tenants_dir, tenant_id)
    pack_id = req.pack_id or tenant.packs[0]
    if pack_id not in tenant.packs:
        raise ValueError(f"pack {pack_id!r} is not enabled for tenant {tenant_id!r}")

    run_id = uuid.uuid4()
    async with tenant_tx(engine, tenant_id) as conn:
        await conn.execute(
            insert(tables.qualification_runs).values(
                id=run_id,
                tenant_id=tenant_id,
                pack_id=pack_id,
                lead_id=req.lead_id,
                action=req.action,
                status="queued",
                payload=req.payload,
                result={},
                actor_email=actor_email,
            )
        )
    store = CallStore(redis)
    await _publish_run_event(
        store,
        tenant_id,
        {
            "run_id": str(run_id),
            "tenant_id": tenant_id,
            "pack_id": pack_id,
            "lead_id": req.lead_id,
            "action": req.action,
            "status": "queued",
            "result": {},
            "at": datetime.now(UTC).isoformat(),
        },
    )
    if arq is not None:
        await arq.enqueue_job(
            "lead_action_job",
            str(run_id),
            tenant_id,
            pack_id,
            req.lead_id,
            req.action,
            req.payload,
            actor_email,
        )
        return {"run_id": str(run_id), "status": "queued", "pack_id": pack_id}

    # Direct fallback when running without an arq pool (e.g. unit tests)
    result = await execute_qualification_action(
        engine,
        redis,
        packs_dir=packs_dir,
        tenants_dir=tenants_dir,
        run_id=str(run_id),
        tenant_id=tenant_id,
        pack_id=pack_id,
        lead_id=req.lead_id,
        action=req.action,
        payload=req.payload,
    )
    return {"run_id": str(run_id), "status": "done", "pack_id": pack_id, "result": result}


async def execute_qualification_action(
    engine: AsyncEngine,
    redis: Redis,
    *,
    packs_dir: Path,
    tenants_dir: Path,
    run_id: str,
    tenant_id: str,
    pack_id: str,
    lead_id: str | None,
    action: ActionKind,
    payload: dict[str, Any],
) -> dict[str, Any]:
    uid = uuid.UUID(run_id)
    store = CallStore(redis)
    await _set_run_status(
        engine,
        store,
        run_id=uid,
        tenant_id=tenant_id,
        pack_id=pack_id,
        lead_id=lead_id,
        action=action,
        status="running",
        result={},
    )
    try:
        result = await _run_action(
            engine,
            store,
            redis=redis,
            packs_dir=packs_dir,
            tenants_dir=tenants_dir,
            tenant_id=tenant_id,
            pack_id=pack_id,
            lead_id=lead_id,
            action=action,
            payload=payload,
        )
    except Exception as exc:
        err = {"error": f"{type(exc).__name__}: {exc}"}
        await _set_run_status(
            engine,
            store,
            run_id=uid,
            tenant_id=tenant_id,
            pack_id=pack_id,
            lead_id=lead_id,
            action=action,
            status="failed",
            result=err,
        )
        raise

    await _set_run_status(
        engine,
        store,
        run_id=uid,
        tenant_id=tenant_id,
        pack_id=pack_id,
        lead_id=lead_id,
        action=action,
        status="done",
        result=result,
    )
    return result


async def _run_action(
    engine: AsyncEngine,
    store: CallStore,
    *,
    redis: Redis,
    packs_dir: Path,
    tenants_dir: Path,
    tenant_id: str,
    pack_id: str,
    lead_id: str | None,
    action: ActionKind,
    payload: dict[str, Any],
) -> dict[str, Any]:
    tenant, pack, rules = await resolve_pack_and_rules(
        engine, redis, packs_dir, tenants_dir, tenant_id, pack_id
    )

    if action == "step_answer":
        if not lead_id:
            raise ValueError("lead_id is required for step_answer")
        conv_id = str(
            payload.get("conversation_id") or workbench_conversation_id(tenant_id, lead_id)
        )
        now = datetime.now(UTC)
        decision_id = str(uuid.uuid4())
        event = DecisionEvent(str(payload.get("event") or "answer"))
        raw_val = payload.get("value")
        utterance = str(
            payload.get("caller_utterance") or ("" if raw_val is None else str(raw_val))
        )
        req = DecisionRequest(
            conversation_id=conv_id,
            tenant_id=tenant_id,
            pack_id=pack_id,
            pack_version=pack.meta.version,
            lead_id=lead_id,
            event=event,
            slot=payload.get("slot"),
            value=None if raw_val is None else str(raw_val),
            caller_utterance=utterance,
        )
        state = await store.get(tenant_id, conv_id)
        if state is None:
            state = new_call_state(pack, req, now)
        category = keyword_category(req.caller_utterance, pack.classifier)
        decision = decide(
            pack,
            rules,
            state,
            req,
            category=category,
            variables=tenant.dynamic_variables,
            decision_id=decision_id,
            now=now,
        )
        await store.put(decision.state)
        record = {
            "decision_id": decision_id,
            "at": now.isoformat(),
            "latency_ms": 1,
            "event": req.event.value,
            "slot": req.slot,
            "value": req.value,
            "caller_utterance": req.caller_utterance,
            "category": category,
            "response": decision.response.model_dump(mode="json"),
            "state": decision.state.model_dump(mode="json"),
        }
        await store.publish(tenant_id, conv_id, record)
        await persist_decision_payload(
            engine,
            {
                "request": req.model_dump(mode="json"),
                "response": decision.response.model_dump(mode="json"),
                "state": decision.state.model_dump(mode="json"),
                "lead_effect": decision.lead_effect,
                "latency_ms": 1,
                "at": now.isoformat(),
            },
        )
        return {
            "conversation_id": conv_id,
            "response": decision.response.model_dump(mode="json"),
            "state": decision.state.model_dump(mode="json"),
        }

    if action in ("re_screen_batch", "qualify_pool"):
        raw_ids = payload.get("lead_ids")
        target_ids = [str(x) for x in raw_ids] if isinstance(raw_ids, list) and raw_ids else None
        if action == "qualify_pool" and target_ids is None and not lead_id:
            raise ValueError("select at least one lead to qualify")
        async with tenant_tx(engine, tenant_id) as conn:
            dnc = set((await conn.execute(select(tables.dnc_numbers.c.phone_e164))).scalars())
            query = select(tables.leads)
            if target_ids is not None:
                query = query.where(tables.leads.c.external_id.in_(target_ids))
            elif lead_id:
                query = query.where(tables.leads.c.external_id == lead_id)
            else:
                query = query.where(
                    tables.leads.c.status.in_([LeadStatus.READY.value, LeadStatus.REJECTED.value])
                )
            lead_rows = [dict(r._mapping) for r in await conn.execute(query)]
            existing = {
                phone: ext
                for phone, ext in await conn.execute(
                    select(tables.leads.c.phone_e164, tables.leads.c.external_id).where(
                        tables.leads.c.phone_e164.is_not(None),
                        tables.leads.c.status != LeadStatus.REJECTED.value,
                    )
                )
                if ext is not None
            }
            raw_dicts = [dict(r["raw"]) for r in lead_rows if r.get("raw")]
            screened = screen_rows(
                raw_dicts,
                tenant_id=tenant_id,
                mapping=tenant.crm.mapping,
                lead_rules=rules.lead_rules,
                default_country=tenant.default_country,
                dnc_phones=dnc,
                existing_phone_owner=existing,
            )
            ready_n = 0
            rejected_n = 0
            by_reason: dict[str, int] = {}
            for db_row, scr in zip(lead_rows, screened, strict=False):
                if scr.check.status is LeadStatus.READY:
                    ready_n += 1
                else:
                    rejected_n += 1
                    for code in scr.check.reason_codes:
                        by_reason[code] = by_reason.get(code, 0) + 1
                await conn.execute(
                    update(tables.leads)
                    .where(tables.leads.c.id == db_row["id"])
                    .values(
                        status=scr.check.status.value,
                        reason_codes=scr.check.reason_codes,
                        updated_at=func.now(),
                    )
                )
        return {
            "screened": len(screened),
            "ready": ready_n,
            "rejected": rejected_n,
            "rejected_by_reason": by_reason,
        }

    if action == "seed_pool":
        from voice_orchestrator.connectors.lead_import import import_lead_file

        sample_path = tenants_dir / tenant_id / "samples" / "leads-50.csv"
        if not sample_path.is_file():
            raise ValueError(f"sample pool not found for tenant {tenant_id!r}")
        report = await import_lead_file(
            engine,
            tenants_dir=tenants_dir,
            packs_dir=packs_dir,
            tenant_id=tenant_id,
            filename=sample_path.name,
            data=sample_path.read_bytes(),
            pack_id=pack_id,
            redis=redis,
        )
        return report.model_dump(mode="json")

    if action == "reset_ready":
        raw_ids = payload.get("lead_ids")
        target_ids = (
            [str(x) for x in raw_ids]
            if isinstance(raw_ids, list) and raw_ids
            else ([lead_id] if lead_id else [])
        )
        if not target_ids:
            raise ValueError("lead_id or lead_ids is required for reset_ready")
        for tid in target_ids:
            cid = str(payload.get("conversation_id") or workbench_conversation_id(tenant_id, tid))
            await redis.delete(f"call:{tenant_id}:{cid}")
        async with tenant_tx(engine, tenant_id) as conn:
            await conn.execute(
                update(tables.leads)
                .where(
                    tables.leads.c.external_id.in_(target_ids)
                    & (tables.leads.c.status != LeadStatus.REJECTED.value)
                )
                .values(status=LeadStatus.READY.value, updated_at=func.now())
            )
        return {"reset": len(target_ids), "lead_ids": target_ids, "status": "ready"}

    if not lead_id:
        raise ValueError(f"lead_id is required for action {action!r}")

    conv_id = str(payload.get("conversation_id") or workbench_conversation_id(tenant_id, lead_id))

    async with tenant_tx(engine, tenant_id) as conn:
        lead_row = (
            (await conn.execute(select(tables.leads).where(tables.leads.c.external_id == lead_id)))
            .mappings()
            .first()
        )
        if lead_row is None:
            raise ValueError(f"unknown lead {lead_id!r}")

        if action == "mark_dnc":
            if lead_row["phone_e164"]:
                await conn.execute(
                    insert(tables.dnc_numbers)
                    .values(
                        tenant_id=tenant_id,
                        phone_e164=lead_row["phone_e164"],
                        source=f"workbench:{conv_id}",
                    )
                    .on_conflict_do_nothing()
                )
            reasons = list(lead_row["reason_codes"] or [])
            if "dnc_requested" not in reasons:
                reasons.append("dnc_requested")
            await conn.execute(
                update(tables.leads)
                .where(tables.leads.c.id == lead_row["id"])
                .values(status=LeadStatus.DONE.value, reason_codes=reasons, updated_at=func.now())
            )
            state = await store.get(tenant_id, conv_id)
            if state is not None:
                state = state.model_copy(
                    update={"outcome": Outcome.DNC, "updated_at": datetime.now(UTC)}
                )
                await store.put(state)
            return {"lead_id": lead_id, "outcome": "dnc", "status": "done"}

        if action in ("book_callback", "qualify_transfer", "disqualify"):
            outcome_map = {
                "book_callback": Outcome.CALLBACK,
                "qualify_transfer": Outcome.TRANSFERRED,
                "disqualify": Outcome.NOT_QUALIFIED,
            }
            outcome = outcome_map[action]
            reason = payload.get("reason")
            attrs = dict(lead_row["attributes"] or {})
            if action == "book_callback" and payload.get("callback_at"):
                attrs["callback_at"] = str(payload["callback_at"])
            new_status = (
                LeadStatus.READY.value if action == "book_callback" else LeadStatus.DONE.value
            )
            await conn.execute(
                update(tables.leads)
                .where(tables.leads.c.id == lead_row["id"])
                .values(status=new_status, attributes=attrs, updated_at=func.now())
            )
            state = await store.get(tenant_id, conv_id)
            now = datetime.now(UTC)
            if state is None:
                state = CallState(
                    conversation_id=conv_id,
                    tenant_id=tenant_id,
                    lead_id=lead_id,
                    pack_id=pack_id,
                    pack_version=pack.meta.version,
                    state=pack.flow[-1].id if outcome is Outcome.TRANSFERRED else pack.flow[0].id,
                    outcome=outcome,
                    qualified=(
                        True
                        if outcome is Outcome.TRANSFERRED
                        else False
                        if outcome is Outcome.NOT_QUALIFIED
                        else None
                    ),
                    disqualify_reason=str(reason) if reason else None,
                    started_at=now,
                    updated_at=now,
                )
            else:
                state = state.model_copy(
                    update={
                        "outcome": outcome,
                        "qualified": (
                            True
                            if outcome is Outcome.TRANSFERRED
                            else False
                            if outcome is Outcome.NOT_QUALIFIED
                            else state.qualified
                        ),
                        "disqualify_reason": str(reason) if reason else state.disqualify_reason,
                        "updated_at": now,
                    }
                )
            await store.put(state)
            return {
                "lead_id": lead_id,
                "conversation_id": conv_id,
                "outcome": outcome.value,
                "status": new_status,
            }

    raise ValueError(f"unsupported action: {action}")


async def list_qualification_runs(
    engine: AsyncEngine, tenant_id: str, limit: int = 30
) -> list[dict[str, Any]]:
    qr = tables.qualification_runs
    async with tenant_tx(engine, tenant_id) as conn:
        rows = (
            await conn.execute(
                select(
                    qr.c.id,
                    qr.c.pack_id,
                    qr.c.lead_id,
                    qr.c.action,
                    qr.c.status,
                    qr.c.payload,
                    qr.c.result,
                    qr.c.actor_email,
                    qr.c.created_at,
                    qr.c.updated_at,
                )
                .order_by(qr.c.created_at.desc())
                .limit(limit)
            )
        ).all()
    return [
        {
            "run_id": str(r.id),
            "pack_id": r.pack_id,
            "lead_id": r.lead_id,
            "action": r.action,
            "status": r.status,
            "payload": r.payload,
            "result": r.result,
            "actor_email": r.actor_email,
            "created_at": r.created_at,
            "updated_at": r.updated_at,
        }
        for r in rows
    ]
