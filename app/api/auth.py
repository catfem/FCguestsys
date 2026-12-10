"""Signing in: accounts with their own passwords (see services.accounts). Mentors and admins
use the admin panel and the app; a student's own login opens the app's student mode."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.api.deps import AccountDep, DbDep, MentorDep, SessionAccountDep, SettingsDep
from app.models import Account, AccountRole, Person
from app.schemas import (
    Alerts,
    LoginRequest,
    Message,
    PasswordChange,
    QrSignInCheck,
    QrSignInCode,
    QrSignInLook,
    QrSignInOut,
    QrSignInStatus,
    SessionInfo,
    UsernameChange,
)
from app.security import on_local_network
from app.services.accounts import AccountService, is_placeholder
from app.services.alerts import AlertService
from app.services.errors import AuthenticationError, ForbiddenError, RateLimitedError
from app.services.phone_links import STUDENT_COOKIE, STUDENT_COOKIE_MAX_AGE, PhoneLinks
from app.services.student import StudentRecords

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


def _start_session(request: Request, account: Account, forget_on_close: bool | None = None) -> None:
    """Sign the browser in as `account`. `forget_on_close` None keeps what the session had (a
    new password in the admin panel stays a tab's session)."""
    if forget_on_close is None:
        forget_on_close = bool(request.session.get("tab"))
    request.session.clear()
    request.session["account"] = account.id
    request.session["v"] = account.session_version
    if forget_on_close:
        request.session["tab"] = True  # app.main._Sessions leaves Max-Age off the cookie


def _student_signin(
    request: Request, response: Response, db, settings, account: Account, device_name: str | None
) -> SessionInfo:
    """A student signed in with their own login, in the app: link this phone to them (student
    mode, the fc_student cookie). With a temporary password, only a session to change it."""
    if device_name is None:
        raise ForbiddenError(
            "This is a student's login: sign in on the team website or in the app.",
            "student_login",
        )
    AccountService(db, settings).can_sign_in(account)
    if account.must_change_password:
        _start_session(request, account, forget_on_close=False)
        return _info(account)
    person = db.get(Person, account.person_id)
    _, token = PhoneLinks(db, settings).sign_in(person, device_name)
    request.session.clear()  # student mode is the phone link, not an account session
    response.set_cookie(
        STUDENT_COOKIE,
        token,
        max_age=STUDENT_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    info = _info(account)
    info.student = StudentRecords(db, settings, person).me()
    return info


@router.post("/login")
def login(
    body: LoginRequest, request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> SessionInfo:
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
    if account.role == AccountRole.STUDENT:
        return _student_signin(request, response, db, settings, account, body.device_name)
    _start_session(request, account, body.forget_on_close)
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
    body: PasswordChange,
    request: Request,
    response: Response,
    account: SessionAccountDep,
    db: DbDep,
    settings: SettingsDep,
) -> SessionInfo:
    """Change your own password. Signs out your other sessions; this one stays signed in. A
    student who had a temporary password then gets student mode on this phone."""
    account = AccountService(db, settings).change_password(
        account, body.current_password, body.new_password
    )
    if account.role == AccountRole.STUDENT and body.device_name is not None:
        return _student_signin(request, response, db, settings, account, body.device_name)
    _start_session(request, account)
    return _info(account)


@router.post("/username")
def change_username(
    body: UsernameChange, request: Request, account: AccountDep, db: DbDep, settings: SettingsDep
) -> SessionInfo:
    """Choose another username for yourself; your password confirms it."""
    account = AccountService(db, settings).change_username(account, body.username, body.password)
    return _info(account)


@router.get("/alerts")
def alerts(account: AccountDep, db: DbDep, settings: SettingsDep) -> Alerts:
    """What the app should notify this account about (it asks every few minutes)."""
    return AlertService(db, settings).for_account(account)


# ------------------------------------------------------ signing in with the app
@router.post("/qr-signin", status_code=201)
def qr_signin_request(request: Request) -> QrSignInOut:
    """A QR code for the sign-in page: a mentor's or admin's app scans it to sign the page in."""
    new = request.app.state.qr_signins.create(
        request.headers.get("user-agent", "")[:400], on_local_network(request), _client_key(request)
    )
    return QrSignInOut(id=new.id, secret=new.secret, payload=new.payload, expires_in=new.expires_in)


@router.post("/qr-signin/look")
def qr_signin_look(body: QrSignInCode, request: Request, _: MentorDep) -> QrSignInLook:
    """The app scanned a sign-in code: which computer asked, for the app to show first."""
    return QrSignInLook(**request.app.state.qr_signins.look(body.code))


@router.post("/qr-signin/approve")
def qr_signin_approve(body: QrSignInCode, request: Request, account: MentorDep) -> Message:
    """Sign the page that shows this code in as the app's account (mentors and admins)."""
    request.app.state.qr_signins.approve(body.code, account)
    return Message(message="The computer is signed in.")


@router.post("/qr-signin/{request_id}")
def qr_signin_check(
    request_id: str, body: QrSignInCheck, request: Request, db: DbDep
) -> QrSignInStatus:
    """The sign-in page asks every two seconds whether its code was approved."""
    approval = request.app.state.qr_signins.collect(request_id, body.secret)
    if approval is None:
        return QrSignInStatus(status="waiting")
    account = db.get(Account, approval.account_id) if approval else None
    if (
        account is None
        or not account.is_active
        or account.session_version != approval.session_version
    ):
        return QrSignInStatus(status="expired")
    _start_session(request, account, forget_on_close=True)
    return QrSignInStatus(status="signed_in", session=_info(account))
