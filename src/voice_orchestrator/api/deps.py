"""Request dependencies: settings, current user, tenant access.

Two ways in: a console session cookie (users, docs/specs/console-ui.md) or the X-Admin-Key header
(scripts and Postman, when ADMIN_API_KEY is set).
"""

import hmac
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request

from voice_orchestrator.auth import read_session_token
from voice_orchestrator.settings import Settings, session_secret
from voice_orchestrator.users import User, get_user

SESSION_COOKIE = "fo_session"


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def current_user(request: Request) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    session = read_session_token(token, session_secret(get_app_settings(request)))
    if session is None:
        return None
    return await get_user(request.app.state.engine, session.user_id)


async def require_user(user: Annotated[User | None, Depends(current_user)]) -> User:
    if user is None:
        raise HTTPException(401, "not signed in")
    return user


@dataclass(frozen=True)
class Principal:
    user: User | None  # None = admin key
    is_admin: bool


async def require_tenant_access(
    request: Request,
    tenant_id: str,
    user: Annotated[User | None, Depends(current_user)],
    x_admin_key: Annotated[str | None, Header()] = None,
) -> Principal:
    expected = get_app_settings(request).admin_api_key
    if x_admin_key is not None and expected is not None:
        if hmac.compare_digest(x_admin_key, expected.get_secret_value()):
            return Principal(user=None, is_admin=True)
        raise HTTPException(401, "invalid X-Admin-Key")
    if user is None:
        raise HTTPException(401, "not signed in")
    if not user.can_access(tenant_id):
        raise HTTPException(403, "no access to this tenant")
    return Principal(user=user, is_admin=user.role == "admin")
