"""Async Postgres engine and tenant-scoped transactions (RLS, ADR-008)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

APP_ROLE = "orchestrator_app"


def make_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(database_url, pool_pre_ping=True, pool_size=5, max_overflow=5)


@asynccontextmanager
async def tenant_tx(engine: AsyncEngine, tenant_id: str) -> AsyncIterator[AsyncConnection]:
    """One transaction that can only see and write `tenant_id`'s rows.

    SET LOCAL ROLE drops to the RLS-bound role even if the login role is a superuser; both
    settings end with the transaction, so pooled connections never leak a tenant.
    """
    async with engine.begin() as conn:
        await conn.execute(text(f"SET LOCAL ROLE {APP_ROLE}"))
        await conn.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"), {"tenant_id": tenant_id}
        )
        yield conn
