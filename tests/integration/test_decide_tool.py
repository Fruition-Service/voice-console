"""decide_next_step end to end: webhook -> engine -> Redis state + stream -> Postgres."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from voice_orchestrator.api.app import create_app
from voice_orchestrator.db import tenant_tx
from voice_orchestrator.decision import service as service_mod
from voice_orchestrator.settings import Settings

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
ADMIN = {"X-Admin-Key": "test-admin-key"}
CSV = (
    "Lead ID,Phone,First Name,Last Name,State,Consent,Debt\n"
    "L1,(415) 555-2671,John,Smith,CA,yes,24000\n"
)


def make_settings(postgres_url: str, redis_url: str, **kw: Any) -> Settings:
    return Settings(
        app_env="test",
        database_url=postgres_url,
        redis_url=redis_url,
        tenants_dir=str(ROOT / "tenants"),
        packs_dir=str(ROOT / "packs"),
        admin_api_key="test-admin-key",
        elevenlabs_api_key=None,
        elevenlabs_agent_id=None,
        use_worker=False,
        **kw,
    )


@pytest.fixture
async def app(postgres_url: str, redis_url: str) -> AsyncIterator[FastAPI]:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = postgres_url
    await asyncio.to_thread(command.upgrade, cfg, "head")
    application = create_app(make_settings(postgres_url, redis_url))
    async with application.router.lifespan_context(application):
        async with application.state.engine.begin() as conn:
            await conn.execute(text("TRUNCATE leads, lead_imports, dnc_numbers, calls, decisions"))
        await application.state.redis.flushdb()
        yield application


def client(app: FastAPI, headers: dict[str, str] | None = None) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://t", headers=headers)


def body(conv: str, event: str, value: str | None = None, **kw: str) -> dict[str, Any]:
    return {
        "conversation_id": conv,
        "tenant_id": "client-a",
        "pack_id": "client-a-qualifier",
        "pack_version": "0.1.0",
        "event": event,
        "value": value,
        **kw,
    }


async def _upload(app: FastAPI) -> None:
    async with client(app, ADMIN) as c:
        r = await c.post(
            "/tenants/client-a/leads/import", files={"file": ("l.csv", CSV.encode(), "text/csv")}
        )
        assert r.status_code == 200


async def test_qualified_call_end_to_end(app: FastAPI) -> None:
    await _upload(app)
    answers = ["yes", "about 24 thousand", "4", "yes", "650", "yeah", "employed"]
    async with client(app) as c:
        responses = []
        for a in answers:
            r = await c.post(
                "/tools/decide_next_step", json=body("conv-q", "answer", a, lead_id="L1")
            )
            assert r.status_code == 200, r.text
            responses.append(r.json())
    last = responses[-1]
    assert last["allowed_next_actions"] == ["transfer"]
    assert last["is_fallback"] is False
    assert "480 dollars" in responses[-3]["instructions"]

    async with client(app, ADMIN) as c:
        state = (await c.get("/tenants/client-a/calls/conv-q")).json()
        lead = (await c.get("/tenants/client-a/leads")).json()["leads"][0]
    assert state["outcome"] == "transferred"
    assert state["slots"]["total_unsecured_debt_usd"] == 24000
    assert lead["status"] == "done"

    async with tenant_tx(app.state.engine, "client-a") as conn:
        n = (await conn.execute(text("SELECT count(*) FROM decisions"))).scalar_one()
        call = (await conn.execute(text("SELECT outcome, qualified FROM calls"))).one()
    assert n == len(answers)
    assert tuple(call) == ("transferred", True)

    records = await app.state.decisions.store.read("client-a", "conv-q", "0", 0)
    assert len(records) == len(answers)
    assert records[-1][1]["state"]["outcome"] == "transferred"
    assert records[0][1]["latency_ms"] >= 0


async def test_elevenlabs_envelope_and_dnc_marks_lead(app: FastAPI) -> None:
    await _upload(app)
    envelope = {
        "tool_call_id": "x",
        "parameters": {
            "tenant_id": "client-a",
            "pack_id": "client-a-qualifier",
            "pack_version": "0.1.0",
            "lead_id": "L1",
            "event": "answer",
            "value": "",
            "caller_utterance": "Please stop calling me",
        },
        "conversation_id": "conv-dnc",
    }
    async with client(app) as c:
        r = await c.post("/tools/decide_next_step", json=envelope)
    assert r.json()["intent"] == "dnc"
    async with tenant_tx(app.state.engine, "client-a") as conn:
        dnc = (await conn.execute(text("SELECT count(*) FROM dnc_numbers"))).scalar_one()
        codes = (await conn.execute(text("SELECT reason_codes FROM leads"))).scalar_one()
    assert dnc == 1
    assert "dnc_requested" in codes


async def test_bad_body_gets_fallback(app: FastAPI) -> None:
    async with client(app) as c:
        r = await c.post("/tools/decide_next_step", json={"nope": 1})
    assert r.status_code == 200
    assert r.json()["is_fallback"] is True
    assert r.json()["allowed_next_actions"] == ["end_call"]


async def test_wrong_pack_gets_fallback(app: FastAPI) -> None:
    async with client(app) as c:
        r = await c.post(
            "/tools/decide_next_step", json=body("conv-x", "answer", "yes", pack_id="other")
        )
    assert r.json()["is_fallback"] is True


async def test_deadline_returns_fallback_and_ends_call(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with client(app) as c:
        await c.post("/tools/decide_next_step", json=body("conv-slow", "answer", "yes"))

        async def slow(*args: Any, **kwargs: Any) -> str:
            await asyncio.sleep(2)
            return "other"

        app.state.decisions.settings = app.state.decisions.settings.model_copy(
            update={"groq_api_key": "k", "decision_deadline_ms": 300}
        )
        monkeypatch.setattr(service_mod, "groq_category", slow)
        r = await c.post(
            "/tools/decide_next_step",
            json=body("conv-slow", "question", caller_utterance="hmm what about my dog"),
        )
    data = r.json()
    assert data["is_fallback"] is True
    assert data["approved_line"].startswith("I'm sorry, I'm having a technical problem")
    state = await app.state.decisions.store.get("client-a", "conv-slow")
    assert state is not None and state.outcome == "fallback_ended"


async def test_tool_secret_enforced(postgres_url: str, redis_url: str) -> None:
    application = create_app(
        make_settings(postgres_url, redis_url, tool_secrets={"client-a": "s3cret"})
    )
    async with application.router.lifespan_context(application), client(application) as c:
        payload = body("conv-s", "answer", "yes")
        assert (await c.post("/tools/decide_next_step", json=payload)).status_code == 401
        r = await c.post(
            "/tools/decide_next_step", json=payload, headers={"X-Tool-Secret": "s3cret"}
        )
        assert r.status_code == 200


async def test_events_stream_replays(app: FastAPI) -> None:
    async with client(app) as c:
        await c.post("/tools/decide_next_step", json=body("conv-e", "answer", "yes"))
    store = app.state.decisions.store
    records = await store.read("client-a", "conv-e", "0", 0)
    assert json.dumps(records[0][1])  # serialisable
    # Tenant isolation is by key: another tenant sees nothing.
    assert await store.read("client-b", "conv-e", "0", 0) == []


async def test_session_needs_agent_config(app: FastAPI) -> None:
    async with client(app, ADMIN) as c:
        r = await c.post("/tenants/client-a/test-call/session", json={})
    assert r.status_code == 409


async def test_lead_source_answers_how_got_my_info(app: FastAPI) -> None:
    """Tenancy v2: the lead's declared source picks the approved "how did you get my number"."""
    csv_bytes = (ROOT / "tenants" / "fruition" / "samples" / "leads-fake.csv").read_bytes()
    async with client(app, ADMIN) as c:
        r = await c.post(
            "/tenants/fruition/leads/import",
            files={"file": ("leads.csv", csv_bytes, "text/csv")},
        )
        assert r.status_code == 200, r.text
        report = r.json()
    assert report["rejected_by_reason"].get("unknown_source") == 1
    assert report["rejected_by_reason"].get("missing_field") == 1  # FAKE-008 has no source

    payload = {
        "conversation_id": "conv-src",
        "tenant_id": "fruition",
        "pack_id": "fruition-sales",
        "pack_version": "0.1.0",
        "lead_id": "FAKE-001",
        "event": "question",
        "caller_utterance": "where did you get my number?",
    }
    async with client(app) as c:
        r = await c.post("/tools/decide_next_step", json=payload)
    data = r.json()
    assert data["is_fallback"] is False
    assert data["intent"] == "how_got_my_info"
    assert data["approved_line"] == "You were referred to us by one of your contacts."
    state = await app.state.decisions.store.get("fruition", "conv-src")
    assert state is not None and state.lead_source == "referral"
