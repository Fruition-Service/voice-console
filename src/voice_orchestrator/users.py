"""Console users: lookup, creation, tenant access."""

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from voice_orchestrator import tables
from voice_orchestrator.auth import hash_password, verify_password

Role = Literal["admin", "viewer"]


@dataclass(frozen=True)
class User:
    id: str
    email: str
    name: str
    role: Role
    tenants: frozenset[str]  # explicit grants; admins see every tenant

    def can_access(self, tenant_id: str) -> bool:
        return self.role == "admin" or tenant_id in self.tenants


async def get_user(engine: AsyncEngine, user_id: str) -> User | None:
    try:
        uid = uuid.UUID(user_id)
    except ValueError:
        return None
    u = tables.users
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                select(u.c.id, u.c.email, u.c.name, u.c.role).where(
                    u.c.id == uid, u.c.is_active.is_(True)
                )
            )
        ).first()
        if row is None:
            return None
        grants = (
            await conn.execute(
                select(tables.user_tenants.c.tenant_id).where(tables.user_tenants.c.user_id == uid)
            )
        ).scalars()
        return User(str(row.id), row.email, row.name, row.role, frozenset(grants))


async def authenticate(engine: AsyncEngine, email: str, password: str) -> User | None:
    u = tables.users
    async with engine.begin() as conn:
        row = (
            await conn.execute(
                select(u.c.id, u.c.password_hash).where(
                    func.lower(u.c.email) == email.strip().lower(), u.c.is_active.is_(True)
                )
            )
        ).first()
        if row is None or not verify_password(password, row.password_hash):
            return None
        await conn.execute(update(u).where(u.c.id == row.id).values(last_login_at=func.now()))
    return await get_user(engine, str(row.id))


async def create_user(
    engine: AsyncEngine,
    *,
    email: str,
    name: str,
    password: str,
    role: Role,
    tenants: list[str],
) -> str:
    """Create or update (by email) a user and set their tenant grants."""
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    u = tables.users
    async with engine.begin() as conn:
        existing = await conn.scalar(
            select(u.c.id).where(func.lower(u.c.email) == email.strip().lower())
        )
        uid = existing or uuid.uuid4()
        values = {
            "email": email.strip(),
            "name": name,
            "password_hash": hash_password(password),
            "role": role,
            "is_active": True,
        }
        if existing:
            await conn.execute(update(u).where(u.c.id == uid).values(**values))
        else:
            await conn.execute(insert(u).values(id=uid, **values))
        ut = tables.user_tenants
        await conn.execute(ut.delete().where(ut.c.user_id == uid))
        for t in tenants:
            await conn.execute(insert(ut).values(user_id=uid, tenant_id=t))
    return str(uid)
