"""Qualification flows, user actions, and arq worker persistence end to end."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from arq.connections import RedisSettings
from arq.worker import Worker
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text

from voice_orchestrator.api.app import create_app
from voice_orchestrator.db import make_engine, tenant_tx
from voice_orchestrator.decision.store import qual_stream_key
from voice_orchestrator.settings import Settings
from voice_orchestrator.users import create_user
from voice_orchestrator.workers.worker import WorkerSettings

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
ADMIN = {"X-Admin-Key": "test-admin-key"}
CSV = (
    "Lead ID,Phone,First Name,Last Name,State,Consent,Debt\n"
    "L1,(415) 555-2671,John,Smith,CA,yes,8000\n"
    "L2,(415) 555-2672,Jane,Doe,NJ,yes,18000\n"
)


def _settings(postgres_url: str, redis_url: str) -> Settings:
    return Settings(
        app_env="test",
        database_url=postgres_url,
        redis_url=redis_url,
        tenants_dir=str(ROOT / "tenants"),
        packs_dir=str(ROOT / "packs"),
        admin_api_key="test-admin-key",
        use_worker=True,
    )


async def _drain_worker(settings: Settings) -> None:
    engine = make_engine(settings.database_url)
    redis = Redis.from_url(settings.redis_url)
    worker = Worker(
        functions=WorkerSettings.functions,
        redis_settings=RedisSettings.from_dsn(settings.redis_url),
        burst=True,
        ctx={"settings": settings, "engine": engine, "redis": redis},
    )
    try:
        await worker.main()
    finally:
        await worker.close()
        await redis.aclose()
        await engine.dispose()


@pytest.fixture
async def app(postgres_url: str, redis_url: str) -> AsyncIterator[FastAPI]:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = postgres_url
    await asyncio.to_thread(command.upgrade, cfg, "head")
    application = create_app(_settings(postgres_url, redis_url))
    async with application.router.lifespan_context(application):
        async with application.state.engine.begin() as conn:
            await conn.execute(
                text(
                    "TRUNCATE leads, lead_imports, dnc_numbers, calls, decisions,"
                    " qualification_flows, qualification_runs, users CASCADE"
                )
            )
        await application.state.redis.flushdb()
        yield application


def client(app: FastAPI, headers: dict[str, str] | None = None) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://t", headers=headers)


async def _import_sample(app: FastAPI) -> None:
    async with client(app, ADMIN) as c:
        r = await c.post(
            "/tenants/client-a/leads/import", files={"file": ("l.csv", CSV.encode(), "text/csv")}
        )
        assert r.status_code == 200
        assert r.json()["ready"] == 2


async def test_arq_persists_decision_and_streams_events(app: FastAPI) -> None:
    await _import_sample(app)
    async with client(app) as c:
        r = await c.post(
            "/tools/decide_next_step",
            json={
                "conversation_id": "conv-w1",
                "tenant_id": "client-a",
                "pack_id": "client-a-qualifier",
                "pack_version": "0.1.0",
                "lead_id": "L1",
                "event": "answer",
                "value": "yes",
                "caller_utterance": "Yes that is me",
            },
        )
        assert r.status_code == 200

    # Before worker runs, Postgres has no decision rows yet.
    async with tenant_tx(app.state.engine, "client-a") as conn:
        before = (await conn.execute(text("SELECT count(*) FROM decisions"))).scalar_one()
    assert before == 0

    await _drain_worker(app.state.settings)

    async with tenant_tx(app.state.engine, "client-a") as conn:
        after = (await conn.execute(text("SELECT count(*) FROM decisions"))).scalar_one()
        call_state = (await conn.execute(text("SELECT state FROM calls"))).scalar_one()
    assert after == 1
    assert call_state == "total_debt"


async def test_flow_builder_overrides_live_calls_and_rescreens(app: FastAPI) -> None:
    await _import_sample(app)
    await create_user(
        app.state.engine,
        email="viewer@client-a.com",
        name="Viewer",
        password="long-password-123",
        role="viewer",
        tenants=["client-a"],
    )

    # Viewer cannot modify flow config
    async with client(app) as c:
        login = await c.post(
            "/auth/login", json={"email": "viewer@client-a.com", "password": "long-password-123"}
        )
        assert login.status_code == 200
        base_cfg = (await c.get("/tenants/client-a/qualification/flows/client-a-qualifier")).json()
        assert base_cfg["source"] == "yaml"
        forbidden = await c.put(
            "/tenants/client-a/qualification/flows/client-a-qualifier",
            json={
                "name": "Attempt",
                "flow": base_cfg["flow"],
                "rules": base_cfg["rules"],
                "lead_rules": base_cfg["lead_rules"],
                "computed": base_cfg["computed"],
                "is_active": True,
            },
        )
        assert forbidden.status_code == 403

    # Admin raises min debt + listed_debt threshold to 10000
    updated_rules = [
        {**r, "value": 10000, "educate_attempts": 0} if r["id"] == "min_debt" else r
        for r in base_cfg["rules"]
    ]
    updated_lead_rules = [
        {**r, "value": 10000} if r["id"] == "listed_debt_min" else r for r in base_cfg["lead_rules"]
    ]
    async with client(app, ADMIN) as c:
        saved = await c.put(
            "/tenants/client-a/qualification/flows/client-a-qualifier",
            json={
                "name": "Tighter $10k Debt Rule",
                "flow": base_cfg["flow"],
                "rules": updated_rules,
                "lead_rules": updated_lead_rules,
                "computed": base_cfg["computed"],
                "is_active": True,
            },
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["source"] == "db"
        assert saved.json()["is_active"] is True

        # Trigger batch re-screen in arq worker: L1 ($8k) becomes rejected, L2 ($18k) stays ready
        res = await c.post(
            "/tenants/client-a/qualification/actions",
            json={"pack_id": "client-a-qualifier", "action": "re_screen_batch", "payload": {}},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "queued"

    await _drain_worker(app.state.settings)

    async with client(app, ADMIN) as c:
        leads = (await c.get("/tenants/client-a/leads")).json()["leads"]
    by_id = {x["external_id"]: x for x in leads}
    assert by_id["L1"]["status"] == "rejected"
    assert by_id["L2"]["status"] == "ready"

    # Workbench step actions execute sequentially in worker and advance state + stream SSE events
    async with client(app, ADMIN) as c:
        r1 = await c.post(
            "/tenants/client-a/qualification/actions",
            json={
                "pack_id": "client-a-qualifier",
                "lead_id": "L2",
                "action": "step_answer",
                "payload": {"slot": "is_decision_maker", "value": "yes"},
            },
        )
        assert r1.status_code == 200

    await _drain_worker(app.state.settings)

    async with client(app, ADMIN) as c:
        r2 = await c.post(
            "/tenants/client-a/qualification/actions",
            json={
                "pack_id": "client-a-qualifier",
                "lead_id": "L2",
                "action": "step_answer",
                "payload": {"slot": "total_unsecured_debt_usd", "value": "9000"},
            },
        )
        assert r2.status_code == 200

    await _drain_worker(app.state.settings)

    async with client(app, ADMIN) as c:
        wb = (await c.get("/tenants/client-a/qualification/workbench/L2")).json()
    assert wb["state"]["outcome"] == "not_qualified"
    assert wb["state"]["disqualify_reason"] == "debt_below_7k"

    stream = await app.state.decisions.store.read_stream(qual_stream_key("client-a"), "0", 0)
    statuses = [entry[1]["status"] for entry in stream]
    assert "queued" in statuses
    assert "running" in statuses
    assert "done" in statuses

    # RLS isolation: client-b sees 0 qualification flows and 0 runs
    async with tenant_tx(app.state.engine, "client-b") as conn:
        flows_b = (
            await conn.execute(text("SELECT count(*) FROM qualification_flows"))
        ).scalar_one()
        runs_b = (await conn.execute(text("SELECT count(*) FROM qualification_runs"))).scalar_one()
    assert flows_b == 0
    assert runs_b == 0

    # Reset restores YAML baseline
    async with client(app, ADMIN) as c:
        rst = await c.post("/tenants/client-a/qualification/flows/client-a-qualifier/reset")
        assert rst.status_code == 200
        assert rst.json()["source"] == "yaml"


async def test_seed_50_lead_pool_and_qualify_selected(app: FastAPI) -> None:
    async with client(app, ADMIN) as c:
        seed = await c.post(
            "/tenants/client-a/qualification/actions",
            json={"pack_id": "client-a-qualifier", "action": "seed_pool", "payload": {}},
        )
        assert seed.status_code == 200

    await _drain_worker(app.state.settings)

    async with client(app, ADMIN) as c:
        leads_res = (await c.get("/tenants/client-a/leads?limit=500")).json()
        assert len(leads_res["leads"]) == 50

        # Qualify only 3 selected leads from the pool
        sel = await c.post(
            "/tenants/client-a/qualification/actions",
            json={
                "pack_id": "client-a-qualifier",
                "action": "qualify_pool",
                "payload": {"lead_ids": ["TVH-001", "TVH-007", "TVH-012"]},
            },
        )
        assert sel.status_code == 200

    await _drain_worker(app.state.settings)

    async with client(app, ADMIN) as c:
        runs = (await c.get("/tenants/client-a/qualification/actions")).json()
    pool_run = next(r for r in runs if r["action"] == "qualify_pool")
    assert pool_run["status"] == "done"
    assert pool_run["result"]["screened"] == 3
    assert pool_run["result"]["ready"] == 1
    assert pool_run["result"]["rejected"] == 2
