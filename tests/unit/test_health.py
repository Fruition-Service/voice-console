from httpx import ASGITransport, AsyncClient

from voice_orchestrator.api.app import create_app
from voice_orchestrator.settings import Settings


async def test_health_needs_no_dependencies() -> None:
    app = create_app(Settings(app_env="test"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_ready_reports_degraded_when_dependencies_are_down() -> None:
    app = create_app(
        Settings(
            app_env="test",
            database_url="postgresql+asyncpg://x:x@127.0.0.1:1/x",
            redis_url="redis://127.0.0.1:1/0",
        )
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client,
    ):
        resp = await client.get("/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["checks"]["postgres"].startswith("error")
    assert body["checks"]["redis"].startswith("error")
