import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from voice_orchestrator.api.app import create_app
from voice_orchestrator.settings import Settings

pytestmark = pytest.mark.integration


async def test_ready_is_ok_against_real_postgres_and_redis(
    postgres_url: str, redis_url: str
) -> None:
    app = create_app(Settings(app_env="test", database_url=postgres_url, redis_url=redis_url))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client,
    ):
        resp = await client.get("/ready")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "checks": {"postgres": "ok", "redis": "ok"}}


async def test_migrations_enable_pgvector(postgres_url: str) -> None:
    import asyncio

    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = postgres_url
    await asyncio.to_thread(command.upgrade, cfg, "head")

    engine = create_async_engine(postgres_url)
    async with engine.connect() as conn:
        ext = await conn.scalar(text("SELECT extname FROM pg_extension WHERE extname = 'vector'"))
    await engine.dispose()
    assert ext == "vector"
