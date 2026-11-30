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
from voice_orchestrator.settings import Settings

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
ADMIN = {"X-Admin-Key": "test-admin-key"}
CSV = (
    "Lead ID,Phone,First Name,Last Name,State,Consent,Debt\n"
    "A1,(415) 555-2671,John,Smith,CA,yes,24000\n"
    "A2,12345,Bad,Phone,NJ,yes,15000\n"
    "A3,(212) 555-0187,No,Consent,NY,no,15000\n"
    "A4,(312) 555-0142,Low,Debt,IL,yes,5000\n"
    "A5,(415) 555-2671,Same,Phone,CA,yes,9000\n"
)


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
            admin_api_key="test-admin-key",
        )
    )
    async with application.router.lifespan_context(application):
        async with application.state.engine.begin() as conn:
            await conn.execute(text("TRUNCATE leads, lead_imports, dnc_numbers"))
        yield application


def admin_client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://t", headers=ADMIN)


async def _upload(app: FastAPI, name: str, body: bytes) -> tuple[int, dict]:  # type: ignore[type-arg]
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://t", headers=ADMIN
    ) as client:
        resp = await client.post(
            "/tenants/client-a/leads/import", files={"file": (name, body, "text/csv")}
        )
    return resp.status_code, resp.json()


async def test_import_screens_stores_and_reports(app: FastAPI) -> None:
    status, report = await _upload(app, "leads.csv", CSV.encode())
    assert status == 200, report
    assert (report["total"], report["ready"], report["rejected"]) == (5, 1, 4)
    assert report["rejected_by_reason"] == {
        "invalid_phone": 1,
        "no_consent": 1,
        "listed_debt_below_7k": 1,
        "duplicate_phone": 1,
    }

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://t", headers=ADMIN
    ) as client:
        listing = (await client.get("/tenants/client-a/leads")).json()
        stored = (await client.get(f"/tenants/client-a/leads/imports/{report['import_id']}")).json()
    assert listing["counts"] == {"ready": 1, "rejected": 4}
    assert stored["import_id"] == report["import_id"]
    async with admin_client(app) as client:
        history = (await client.get("/tenants/client-a/leads/imports")).json()
    assert history[0]["import_id"] == report["import_id"]
    assert history[0]["ready"] == 1

    # Re-import is idempotent on (tenant, external_id).
    status, again = await _upload(app, "leads.csv", CSV.encode())
    assert status == 200
    assert again["ready"] == 1
    async with tenant_tx(app.state.engine, "client-a") as conn:
        n = await conn.scalar(text("SELECT count(*) FROM leads"))
    assert n == 5


async def test_dnc_list_is_applied(app: FastAPI) -> None:
    async with tenant_tx(app.state.engine, "client-a") as conn:
        await conn.execute(
            text(
                "INSERT INTO dnc_numbers (tenant_id, phone_e164, source) VALUES "
                "('client-a', '+14155552671', 'test')"
            )
        )
    _, report = await _upload(app, "leads.csv", CSV.encode())
    assert report["rejected_by_reason"].get("on_dnc") == 2


async def test_rls_hides_other_tenants(app: FastAPI) -> None:
    await _upload(app, "leads.csv", CSV.encode())
    async with tenant_tx(app.state.engine, "someone-else") as conn:
        assert await conn.scalar(text("SELECT count(*) FROM leads")) == 0
        with pytest.raises(Exception, match="row-level security"):
            await conn.execute(
                text(
                    "INSERT INTO dnc_numbers (tenant_id, phone_e164, source) "
                    "VALUES ('client-a', '+1', 'x')"
                )
            )


@pytest.mark.parametrize(
    ("name", "body", "code"),
    [
        ("leads.xls", b"x", 422),
        ("leads.csv", b"Phone,First Name\n4155552671,J\n", 422),  # missing columns
    ],
)
async def test_bad_uploads(app: FastAPI, name: str, body: bytes, code: int) -> None:
    status, _ = await _upload(app, name, body)
    assert status == code


async def test_unknown_tenant_is_404(app: FastAPI) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://t", headers=ADMIN
    ) as client:
        resp = await client.post(
            "/tenants/nope/leads/import", files={"file": ("l.csv", CSV.encode(), "text/csv")}
        )
    assert resp.status_code == 404
