"""Admin session login/logout."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from app.api.deps import SettingsDep
from app.schemas import LoginRequest, SessionInfo
from app.security import credentials_match

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/login")
def login(body: LoginRequest, request: Request, settings: SettingsDep) -> SessionInfo:
    throttle = request.app.state.login_throttle
    client = _client_key(request)
    if throttle.is_blocked(client):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again later."
        )

    if not credentials_match(
        body.username, body.password, settings.admin_username, settings.admin_password
    ):
        throttle.record_failure(client)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")

    throttle.reset(client)
    request.session.clear()
    request.session["admin"] = body.username
    return SessionInfo(authenticated=True, username=body.username)


@router.post("/logout")
def logout(request: Request) -> SessionInfo:
    request.session.clear()
    return SessionInfo(authenticated=False)


@router.get("/session")
def session(request: Request) -> SessionInfo:
    username = request.session.get("admin")
    return SessionInfo(authenticated=bool(username), username=username)
