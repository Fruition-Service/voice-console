"""arq worker. Run with: uv run arq voice_orchestrator.workers.worker.WorkerSettings"""

from pathlib import Path
from typing import Any, ClassVar

import structlog
from arq.connections import RedisSettings
from redis.asyncio import Redis

from voice_orchestrator.db import make_engine
from voice_orchestrator.decision.persist import persist_decision_payload
from voice_orchestrator.logging import configure_logging
from voice_orchestrator.qualification.service import ActionKind, execute_qualification_action
from voice_orchestrator.settings import get_settings

log = structlog.get_logger()


async def ping(ctx: dict[str, Any], message: str = "pong") -> str:
    """Health check job."""
    log.info("worker.ping", message=message)
    return message


async def persist_decision_job(ctx: dict[str, Any], payload: dict[str, Any]) -> str:
    """Durable write-through of decide_next_step calls/decisions/lead effects to Postgres."""
    await persist_decision_payload(ctx["engine"], payload)
    return str(payload["response"]["decision_id"])


async def lead_action_job(
    ctx: dict[str, Any],
    run_id: str,
    tenant_id: str,
    pack_id: str,
    lead_id: str | None,
    action: ActionKind,
    payload: dict[str, Any],
    actor_email: str | None,
) -> dict[str, Any]:
    """Execute a user-triggered qualification action and stream progress over Redis."""
    settings = ctx["settings"]
    return await execute_qualification_action(
        ctx["engine"],
        ctx["redis"],
        packs_dir=Path(settings.packs_dir),
        tenants_dir=Path(settings.tenants_dir),
        run_id=run_id,
        tenant_id=tenant_id,
        pack_id=pack_id,
        lead_id=lead_id,
        action=action,
        payload=payload,
    )


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    ctx["settings"] = settings
    ctx["engine"] = make_engine(settings.database_url)
    ctx["redis"] = Redis.from_url(settings.redis_url)
    log.info("worker.startup")


async def shutdown(ctx: dict[str, Any]) -> None:
    redis = ctx.get("redis")
    if redis is not None:
        await redis.aclose()
    engine = ctx.get("engine")
    if engine is not None:
        await engine.dispose()
    log.info("worker.shutdown")


class WorkerSettings:
    functions: ClassVar[list[Any]] = [ping, persist_decision_job, lead_action_job]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
