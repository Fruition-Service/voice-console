"""arq worker. Run with: uv run arq voice_orchestrator.workers.worker.WorkerSettings"""

from typing import Any, ClassVar

import structlog
from arq.connections import RedisSettings

from voice_orchestrator.logging import configure_logging
from voice_orchestrator.settings import get_settings

log = structlog.get_logger()


async def ping(ctx: dict[str, Any], message: str = "pong") -> str:
    """Sample job proving the worker runs. Delete once real jobs exist."""
    log.info("worker.ping", message=message)
    return message


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging(get_settings().log_level)
    log.info("worker.startup")


class WorkerSettings:
    functions: ClassVar[list[Any]] = [ping]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
