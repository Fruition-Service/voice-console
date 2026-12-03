"""Knowledge base (ADR-024): ingest the Fruition pack folder, search, isolation, decision context.

No embedding key in tests, so search runs in keyword mode; vector search is covered by the store
taking the same path with an embedder (see unit tests for the embedder selection).
"""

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
from voice_orchestrator.db import tenant_tx
from voice_orchestrator.knowledge import store
from voice_orchestrator.settings import Settings

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
ADMIN = {"X-Admin-Key": "test-admin-key"}


@pytest.fixture
async def app(postgres_url: str, redis_url: str) -> AsyncIterator[FastAPI]:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = postgres_url
    await asyncio.to_thread(command.upgrade, cfg, "head")
    settings = Settings(
        app_env="test",
        database_url=postgres_url,
        redis_url=redis_url,
        tenants_dir=str(ROOT / "tenants"),
        packs_dir=str(ROOT / "packs"),
        markets_dir=str(ROOT / "markets"),
        admin_api_key="test-admin-key",
        embedding_api_key=None,
        use_worker=False,
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        async with application.state.engine.begin() as conn:
            await conn.execute(text("TRUNCATE knowledge_documents CASCADE"))
        await application.state.redis.flushdb()
        yield application


def client(app: FastAPI, headers: dict[str, str] | None = None) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://t", headers=headers)


async def test_ingest_is_idempotent_and_searchable(app: FastAPI) -> None:
    async with client(app, ADMIN) as c:
        first = (await c.post("/tenants/fruition/knowledge/ingest")).json()
        again = (await c.post("/tenants/fruition/knowledge/ingest")).json()
        overview = (await c.get("/tenants/fruition/knowledge")).json()
        hits = (
            await c.get(
                "/tenants/fruition/knowledge/search", params={"q": "spreadsheets migration"}
            )
        ).json()
    assert first["documents"] == 4 and first["chunks"] >= 4
    assert first["mode"] == "keyword" and "EMBEDDING_API_KEY" in first["warning"]
    assert again["documents"] == 0 and again["unchanged"] == 4
    assert overview["mode"] == "keyword"
    assert {d["title"] for d in overview["documents"]} == {
        "Company overview",
        "Services",
        "Case studies",
        "Frequently asked questions",
    }
    assert all(d["is_placeholder"] for d in overview["documents"])
    assert hits["mode"] == "keyword"
    assert hits["hits"] and hits["hits"][0]["document_title"] == "Services"


async def test_knowledge_is_tenant_isolated(app: FastAPI) -> None:
    async with client(app, ADMIN) as c:
        await c.post("/tenants/fruition/knowledge/ingest")
        other = (
            await c.get("/tenants/client-a/knowledge/search", params={"q": "spreadsheets"})
        ).json()
    assert other["hits"] == []
    async with tenant_tx(app.state.engine, "client-a") as conn:
        n = (await conn.execute(text("SELECT count(*) FROM knowledge_chunks"))).scalar_one()
    assert n == 0  # RLS: client-a cannot see Fruition's chunks
    # and a direct store call for the wrong tenant/pack pairing finds nothing
    result = await store.search(
        app.state.engine,
        tenant_id="client-a",
        pack_id="fruition-sales",
        query="spreadsheets",
        embedder=None,
    )
    assert result.hits == []


async def test_placeholders_can_be_excluded(app: FastAPI) -> None:
    async with client(app, ADMIN) as c:
        await c.post("/tenants/fruition/knowledge/ingest")
    result = await store.search(
        app.state.engine,
        tenant_id="fruition",
        pack_id="fruition-sales",
        query="spreadsheets",
        embedder=None,
        include_placeholders=False,
    )
    assert result.hits == []  # production never uses FAKE content


async def test_open_question_gets_knowledge_context(app: FastAPI) -> None:
    async with client(app, ADMIN) as c:
        await c.post("/tenants/fruition/knowledge/ingest")
    payload = {
        "conversation_id": "conv-kb",
        "tenant_id": "fruition",
        "pack_id": "fruition-sales",
        "pack_version": "0.1.0",
        "event": "question",
        "caller_utterance": "can you help us move off our spreadsheets",
    }
    async with client(app) as c:
        data = (await c.post("/tools/decide_next_step", json=payload)).json()
    assert data["is_fallback"] is False
    assert data["intent"] == "other"
    assert data["approved_line"] is None
    assert data["context"] and "spreadsheets" in data["context"].lower()


async def test_ingest_needs_admin_and_markets_endpoint(app: FastAPI) -> None:
    async with client(app, ADMIN) as c:
        markets = (await c.get("/tenants/fruition/markets")).json()
    assert [m["code"] for m in markets] == ["AU", "NZ"]
    assert {m["status"] for m in markets} == {"draft"}
