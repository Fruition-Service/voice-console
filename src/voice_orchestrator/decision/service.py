"""decide_next_step around the engine: load pack and state, label objections, decide, save.

Everything on the request path runs under the decision deadline (ADR-004, default 800 ms). On a
timeout or any error the caller gets the pack's fallback line and the call is marked
fallback_ended. Writes the console and ledger need (stream, Postgres) happen after the response.
"""

import asyncio
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog
import yaml
from arq.connections import ArqRedis
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from voice_orchestrator import tables
from voice_orchestrator.compiler.loader import load_pack
from voice_orchestrator.contracts import (
    CallState,
    DecisionEvent,
    DecisionRequest,
    DecisionResponse,
    Outcome,
    Pack,
    RuleSet,
)
from voice_orchestrator.contracts.decision import MAX_CONTEXT_CHARS
from voice_orchestrator.db import tenant_tx
from voice_orchestrator.decision.classify import groq_category, keyword_category
from voice_orchestrator.decision.engine import (
    Decision,
    LeadEffect,
    decide,
    fallback_response,
    new_call_state,
)
from voice_orchestrator.decision.persist import persist_decision, serialize_decision_payload
from voice_orchestrator.decision.store import CallStore
from voice_orchestrator.knowledge import store as knowledge_store
from voice_orchestrator.knowledge.embed import embedder_from_settings
from voice_orchestrator.qualification.service import apply_flow_override
from voice_orchestrator.settings import Settings
from voice_orchestrator.tenants import PackNotFoundError, TenantConfig, load_tenant

log = structlog.get_logger(__name__)


class DecisionRejectedError(Exception):
    """The request names a tenant/pack pairing we do not serve."""


@dataclass
class DecisionResult:
    response: DecisionResponse
    request: DecisionRequest
    state: CallState | None
    category: str | None
    lead_effect: LeadEffect | None
    latency_ms: int
    at: datetime

    def record(self) -> dict[str, Any]:
        return {
            "decision_id": self.response.decision_id,
            "at": self.at.isoformat(),
            "latency_ms": self.latency_ms,
            "event": self.request.event.value,
            "slot": self.request.slot,
            "value": self.request.value,
            "caller_utterance": self.request.caller_utterance,
            "category": self.category,
            "response": self.response.model_dump(mode="json"),
            "state": None if self.state is None else self.state.model_dump(mode="json"),
        }


class _FileCache:
    """Packs and tenants re-read only when their files change (cheap stat per request)."""

    def __init__(self, packs_dir: Path, tenants_dir: Path) -> None:
        self.packs_dir = packs_dir
        self.tenants_dir = tenants_dir
        self._pack_dirs: dict[str, Path] = {}
        self._packs: dict[Path, tuple[float, Pack, RuleSet]] = {}
        self._tenants: dict[str, tuple[float, TenantConfig]] = {}

    @staticmethod
    def _sig(paths: list[Path]) -> float:
        return max((p.stat().st_mtime for p in paths if p.exists()), default=0.0)

    def tenant(self, tenant_id: str) -> TenantConfig:
        path = self.tenants_dir / tenant_id / "tenant.yaml"
        sig = self._sig([path])
        hit = self._tenants.get(tenant_id)
        if hit is None or hit[0] != sig:
            hit = (sig, load_tenant(self.tenants_dir, tenant_id))
            self._tenants[tenant_id] = hit
        return hit[1]

    def pack(self, pack_id: str) -> tuple[Pack, RuleSet]:
        pack_dir = self._pack_dirs.get(pack_id)
        if pack_dir is None:
            for pack_yaml in sorted(self.packs_dir.glob("**/pack.yaml")):
                data = yaml.safe_load(pack_yaml.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("meta", {}).get("id") == pack_id:
                    pack_dir = pack_yaml.parent
                    self._pack_dirs[pack_id] = pack_dir
                    break
            else:
                raise PackNotFoundError(pack_id)
        files = [pack_dir / n for n in ("pack.yaml", "lines.yaml", "rules.yaml")]
        sig = self._sig(files)
        hit = self._packs.get(pack_dir)
        if hit is None or hit[0] != sig:
            pack, rules = load_pack(pack_dir)
            hit = (sig, pack, rules)
            self._packs[pack_dir] = hit
        return hit[1], hit[2]


class DecisionService:
    def __init__(
        self,
        settings: Settings,
        redis: Redis,
        engine: AsyncEngine,
        arq: ArqRedis | None = None,
    ) -> None:
        self.settings = settings
        self.store = CallStore(redis)
        self.engine = engine
        self.arq = arq
        self.files = _FileCache(Path(settings.packs_dir), Path(settings.tenants_dir))
        self.embedder, _ = embedder_from_settings(settings)

    def load(self, tenant_id: str, pack_id: str) -> tuple[TenantConfig, Pack, RuleSet]:
        tenant = self.files.tenant(tenant_id)
        if pack_id not in tenant.packs:
            raise DecisionRejectedError(f"pack {pack_id!r} not enabled for {tenant_id!r}")
        pack, rules = self.files.pack(pack_id)
        if pack.meta.tenant_id != tenant_id:
            raise DecisionRejectedError(f"pack {pack_id!r} belongs to {pack.meta.tenant_id!r}")
        return tenant, pack, rules

    async def load_async(self, tenant_id: str, pack_id: str) -> tuple[TenantConfig, Pack, RuleSet]:
        tenant, pack, rules = self.load(tenant_id, pack_id)
        pack, rules = await apply_flow_override(
            self.engine, self.store.redis, tenant_id, pack, rules
        )
        return tenant, pack, rules

    async def handle(self, req: DecisionRequest) -> DecisionResult:
        started = time.perf_counter()
        decision_id = str(uuid.uuid4())
        at = datetime.now(UTC)
        pack: Pack | None = None
        state: CallState | None = None
        category: str | None = None
        log_ctx = log.bind(
            conversation_id=req.conversation_id, tenant_id=req.tenant_id, event=req.event.value
        )
        try:
            async with asyncio.timeout(self.settings.decision_deadline_ms / 1000):
                tenant, pack, rules = await self.load_async(req.tenant_id, req.pack_id)
                if req.pack_version != pack.meta.version:
                    log_ctx.warning(
                        "pack_version_mismatch", agent=req.pack_version, server=pack.meta.version
                    )
                state = await self.store.get(req.tenant_id, req.conversation_id)
                if state is None:
                    source = await self._lead_source(req.tenant_id, req.lead_id)
                    state = new_call_state(pack, req, at, lead_source=source)
                category = await self._category(req, pack, started)
                decision = decide(
                    pack,
                    rules,
                    state,
                    req,
                    category=category,
                    variables=tenant.dynamic_variables,
                    decision_id=decision_id,
                    now=at,
                )
                context = await self._knowledge_context(req, pack, tenant, category, decision)
                if context is not None:
                    decision = Decision(
                        state=decision.state,
                        response=decision.response.model_copy(update={"context": context}),
                        lead_effect=decision.lead_effect,
                    )
                await self.store.put(decision.state)
            result = DecisionResult(
                response=decision.response,
                request=req,
                state=decision.state,
                category=category,
                lead_effect=decision.lead_effect,
                latency_ms=_ms(started),
                at=at,
            )
        except Exception as exc:
            log_ctx.warning("decision_fallback", error=type(exc).__name__, detail=str(exc)[:200])
            state = await self._mark_fallback(state)
            result = DecisionResult(
                response=fallback_response(pack, state.state if state else "unknown", decision_id),
                request=req,
                state=state,
                category=category,
                lead_effect=None,
                latency_ms=_ms(started),
                at=at,
            )
        log_ctx.info(
            "decision",
            decision_id=decision_id,
            intent=result.response.intent,
            state=result.response.state,
            latency_ms=result.latency_ms,
            is_fallback=result.response.is_fallback,
        )
        return result

    async def _category(self, req: DecisionRequest, pack: Pack, started: float) -> str | None:
        # A stop-calling phrase wins on any event, so DNC is respected however it is reported.
        found = keyword_category(req.caller_utterance, pack.classifier)
        if found == "do_not_call":
            return found
        if req.event not in (DecisionEvent.OBJECTION, DecisionEvent.QUESTION):
            return None
        if found is not None:
            return found
        key = self.settings.groq_api_key
        if key is None or not req.caller_utterance.strip():
            return "other"
        left_ms = self.settings.decision_deadline_ms - _ms(started) - 100  # room to finish
        timeout_ms = min(self.settings.groq_timeout_ms, left_ms)
        if timeout_ms <= 50:
            return "other"
        return await groq_category(
            req.caller_utterance,
            classifier=pack.classifier,
            api_key=key.get_secret_value(),
            model=self.settings.groq_model,
            timeout_s=timeout_ms / 1000,
        )

    async def _knowledge_context(
        self,
        req: DecisionRequest,
        pack: Pack,
        tenant: TenantConfig,
        category: str | None,
        decision: Decision,
    ) -> str | None:
        """ADR-022/024: an open question with no approved answer gets the best reference passage.

        Bounded by pack.knowledge.retrieval_budget_ms; a slow or failed search returns None and
        the decision goes out without context. FAKE placeholder content is used only outside
        production.
        """
        cfg = pack.knowledge
        if (
            cfg is None
            or req.event is not DecisionEvent.QUESTION
            or category != "other"
            or decision.response.approved_line is not None
            or not req.caller_utterance.strip()
        ):
            return None
        try:
            async with asyncio.timeout(cfg.retrieval_budget_ms / 1000):
                result = await knowledge_store.search(
                    self.engine,
                    tenant_id=tenant.tenant_id,
                    pack_id=pack.meta.id,
                    query=req.caller_utterance,
                    k=cfg.top_k,
                    min_score=cfg.min_score,
                    embedder=self.embedder,
                    embed_timeout_s=cfg.retrieval_budget_ms / 1000,
                    include_placeholders=self.settings.app_env != "production",
                )
        except Exception as exc:
            log.info("knowledge_skipped", error=type(exc).__name__)
            return None
        if not result.hits:
            return None
        return "\n".join(h.text for h in result.hits)[:MAX_CONTEXT_CHARS]

    async def _lead_source(self, tenant_id: str, lead_id: str | None) -> str | None:
        """The lead's declared source (tenancy v2), read once per call. Never fails the call."""
        if lead_id is None:
            return None
        try:
            async with asyncio.timeout(0.15), tenant_tx(self.engine, tenant_id) as conn:
                attrs = (
                    await conn.execute(
                        select(tables.leads.c.attributes).where(
                            tables.leads.c.external_id == lead_id
                        )
                    )
                ).scalar_one_or_none()
        except Exception as exc:
            log.warning("lead_source_lookup_failed", error=type(exc).__name__)
            return None
        source = (attrs or {}).get("source") if isinstance(attrs, dict) else None
        return str(source) if source else None

    async def _mark_fallback(self, state: CallState | None) -> CallState | None:
        if state is None or state.outcome is not None:
            return state
        state = state.model_copy(
            update={"outcome": Outcome.FALLBACK_ENDED, "updated_at": datetime.now(UTC)}
        )
        try:
            async with asyncio.timeout(0.2):
                await self.store.put(state)
        except Exception as exc:
            log.warning("fallback_state_not_saved", error=type(exc).__name__)
        return state

    async def after_response(self, result: DecisionResult) -> None:
        """Publish to the console stream and enqueue Postgres write-through to arq. Never raises."""
        req = result.request
        try:
            await self.store.publish(req.tenant_id, req.conversation_id, result.record())
        except Exception as exc:
            log.warning("decision_publish_failed", error=type(exc).__name__)
        try:
            if self.arq is not None:
                await self.arq.enqueue_job(
                    "persist_decision_job", serialize_decision_payload(result)
                )
            else:
                await persist_decision(self.engine, result)
        except Exception as exc:
            log.warning("decision_persist_failed", error=type(exc).__name__, detail=str(exc)[:200])


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
