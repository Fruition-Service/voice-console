import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from voice_orchestrator.api.app import create_app
from voice_orchestrator.settings import Settings
from voice_orchestrator.users import create_user

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
PW = "a-long-password"


@pytest.fixture
async def app(postgres_url: str, redis_url: str) -> AsyncIterator[FastAPI]:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = postgres_url
    await asyncio.to_thread(command.upgrade, cfg, "head")
    application = create_app(
        Settings(
            app_env="test",
            database_url=postgres_url,
            redis_url=redis_url,
            tenants_dir=str(ROOT / "tenants"),
            packs_dir=str(ROOT / "packs"),
        )
    )
    async with application.router.lifespan_context(application):
        engine = application.state.engine
        async with engine.begin() as conn:
            await conn.execute(text("TRUNCATE users CASCADE"))
        await create_user(
            engine, email="Admin@Fruition.test", name="Admin", password=PW, role="admin", tenants=[]
        )
        await create_user(
            engine,
            email="viewer@client.test",
            name="Viewer",
            password=PW,
            role="viewer",
            tenants=[],
        )
        yield application


def client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://t")


async def test_login_me_logout(app: FastAPI) -> None:
    async with client(app) as c:
        assert (await c.get("/auth/me")).status_code == 401
        bad = await c.post("/auth/login", json={"email": "admin@fruition.test", "password": "nope"})
        assert bad.status_code == 401
        ok = await c.post("/auth/login", json={"email": "admin@fruition.test", "password": PW})
        assert ok.status_code == 200
        assert "httponly" in ok.headers["set-cookie"].lower()
        me = (await c.get("/auth/me")).json()
        assert me["role"] == "admin"
        tenants = (await c.get("/tenants")).json()
        assert [t["tenant_id"] for t in tenants] == ["client-a", "fruition"]
        pack = (await c.get("/tenants/client-a/packs/client-a-qualifier")).json()
        assert pack["pack"]["meta"]["id"] == "client-a-qualifier"
        assert pack["rules"]["computed"][0]["floor"] == 250
        await c.post("/auth/logout")
        c.cookies.clear()
        assert (await c.get("/auth/me")).status_code == 401


async def test_viewer_needs_a_grant(app: FastAPI) -> None:
    async with client(app) as c:
        await c.post("/auth/login", json={"email": "viewer@client.test", "password": PW})
        assert (await c.get("/tenants")).json() == []
        assert (await c.get("/tenants/client-a/leads")).status_code == 403
    await create_user(
        app.state.engine,
        email="viewer@client.test",
        name="Viewer",
        password=PW,
        role="viewer",
        tenants=["client-a"],
    )
    async with client(app) as c:
        await c.post("/auth/login", json={"email": "viewer@client.test", "password": PW})
        assert (await c.get("/tenants/client-a/leads")).status_code == 200


async def test_leads_require_auth(app: FastAPI) -> None:
    async with client(app) as c:
        assert (await c.get("/tenants/client-a/leads")).status_code == 401
