"""Console login endpoints."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from voice_orchestrator.api.deps import SESSION_COOKIE, get_app_settings, require_user
from voice_orchestrator.auth import SESSION_TTL_SECS, make_session_token
from voice_orchestrator.settings import session_secret
from voice_orchestrator.users import User, authenticate

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginBody(BaseModel):
    email: str
    password: str


def _me(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "tenants": sorted(user.tenants),
    }


@router.post("/login")
async def login(body: LoginBody, request: Request, response: Response) -> dict[str, Any]:
    user = await authenticate(request.app.state.engine, body.email, body.password)
    if user is None:
        raise HTTPException(401, "wrong email or password")
    settings = get_app_settings(request)
    response.set_cookie(
        SESSION_COOKIE,
        make_session_token(user.id, session_secret(settings)),
        max_age=SESSION_TTL_SECS,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    return _me(user)


@router.post("/logout", status_code=204)
async def logout(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me")
async def me(user: Annotated[User, Depends(require_user)]) -> dict[str, Any]:
    return _me(user)
