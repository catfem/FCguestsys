"""Admin panel sign-in: accounts with their own passwords (see services.accounts)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.deps import AccountDep, DbDep, SettingsDep
from app.models import Account
from app.schemas import Alerts, LoginRequest, PasswordChange, SessionInfo
from app.security import on_local_network
from app.services.accounts import AccountService, is_placeholder
from app.services.alerts import AlertService
from app.services.errors import AuthenticationError, ForbiddenError, RateLimitedError

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _client_key(request: Request) -> str:
    # Behind a Cloudflare Tunnel, uvicorn's proxy headers already put the visitor's IP here.
    return request.client.host if request.client else "unknown"


def _info(account: Account) -> SessionInfo:
    return SessionInfo(
        authenticated=True,
        username=account.username,
        display_name=account.display_name,
        role=account.role,
        must_change_password=account.must_change_password,
    )


def _start_session(request: Request, account: Account) -> None:
    request.session.clear()
    request.session["account"] = account.id
    request.session["v"] = account.session_version


@router.post("/login")
def login(body: LoginRequest, request: Request, db: DbDep, settings: SettingsDep) -> SessionInfo:
    throttle = request.app.state.login_throttle
    client = _client_key(request)
    if throttle.is_blocked(client):
        raise RateLimitedError("Too many attempts. Try again later.")

    account = AccountService(db, settings).authenticate(body.username, body.password)
    if account is None:
        throttle.record_failure(client)
        raise AuthenticationError("Invalid username or password", "invalid_credentials")

    # The first admin with the password from .env (FC_ADMIN_PASSWORD=change-me, or the "admin"
    # default): whoever signs in first chooses the new password. Through a tunnel that could be a
    # stranger, so it only works from the workshop network.
    placeholder = account.must_change_password and is_placeholder(body.password)
    if placeholder and not on_local_network(request):
        raise ForbiddenError(
            "This account still has its first password from the server's settings. Sign in on "
            "the workshop network and choose a new password there first.",
            "placeholder_password_remote",
        )

    throttle.reset(client)
    _start_session(request, account)
    return _info(account)


@router.post("/logout")
def logout(request: Request) -> SessionInfo:
    request.session.clear()
    return SessionInfo(authenticated=False)


@router.get("/session")
def session(request: Request, db: DbDep) -> SessionInfo:
    account_id = request.session.get("account")
    account = db.get(Account, account_id) if isinstance(account_id, int) else None
    if (
        account is None
        or not account.is_active
        or account.session_version != request.session.get("v")
    ):
        request.session.clear()
        return SessionInfo(authenticated=False)
    return _info(account)


@router.post("/password")
def change_password(
    body: PasswordChange, request: Request, account: AccountDep, db: DbDep, settings: SettingsDep
) -> SessionInfo:
    """Change your own password. Signs out your other sessions; this one stays signed in."""
    account = AccountService(db, settings).change_password(
        account, body.current_password, body.new_password
    )
    _start_session(request, account)
    return _info(account)


@router.get("/alerts")
def alerts(account: AccountDep, db: DbDep, settings: SettingsDep) -> Alerts:
    """What the app should notify this account about (it asks every few minutes)."""
    return AlertService(db, settings).for_account(account)
