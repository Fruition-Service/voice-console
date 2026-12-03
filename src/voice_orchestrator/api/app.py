"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from arq.connections import ArqRedis, RedisSettings, create_pool
from fastapi import FastAPI
from redis.asyncio import Redis
from redis.exceptions import RedisError

from voice_orchestrator.api.auth import router as auth_router
from voice_orchestrator.api.calls import router as calls_router
from voice_orchestrator.api.health import router as health_router
from voice_orchestrator.api.knowledge import router as knowledge_router
from voice_orchestrator.api.leads import router as leads_router
from voice_orchestrator.api.qualification import router as qualification_router
from voice_orchestrator.api.tenants import router as tenants_router
from voice_orchestrator.api.tools import router as tools_router
from voice_orchestrator.db import make_engine
from voice_orchestrator.decision.service import DecisionService
from voice_orchestrator.logging import configure_logging
from voice_orchestrator.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = make_engine(settings.database_url)
        app.state.redis = Redis.from_url(settings.redis_url)
        arq_pool: ArqRedis | None = None
        if settings.use_worker:
            try:
                redis_cfg = RedisSettings.from_dsn(settings.redis_url)
                redis_cfg.conn_retries = 0
                arq_pool = await create_pool(redis_cfg)
            except (OSError, RedisError):
                arq_pool = None
        app.state.arq = arq_pool
        app.state.decisions = DecisionService(
            settings, app.state.redis, app.state.engine, arq=app.state.arq
        )
        try:
            yield
        finally:
            if app.state.arq is not None:
                await app.state.arq.aclose()
            await app.state.redis.aclose()
            await app.state.engine.dispose()

    app = FastAPI(title="voice-orchestrator", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(tenants_router)
    app.include_router(leads_router)
    app.include_router(calls_router)
    app.include_router(qualification_router)
    app.include_router(knowledge_router)
    app.include_router(tools_router)
    return app


app = create_app()
