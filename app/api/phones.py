"""Linking phones with a QR code (see services.phone_links), and the linked student's phone."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from app.api.auth import _client_key, _info, _start_session
from app.api.deps import AccountDep, AdminDep, DbDep, PeopleDep, SettingsDep, require_account
from app.models import AccountRole, Person, utcnow
from app.schemas import (
    AccountOut,
    AccountWithPassword,
    LinkCodeOut,
    LinkCodeStatus,
    LinkRequest,
    LinkResult,
    MessageIn,
    MessageOut,
    PhoneLinkOut,
    StudentLogin,
    StudentLoginAdmin,
    StudentLoginChange,
    StudentLoginCreate,
    StudentMe,
    StudentMessages,
)
from app.services.accounts import AccountService
from app.services.errors import AuthenticationError, RateLimitedError
from app.services.messages import MessageService
from app.services.phone_links import (
    STUDENT_COOKIE,
    STUDENT_COOKIE_MAX_AGE,
    PhoneLinks,
    link_payload,
    server_address,
)
from app.services.student import StudentRecords

router = APIRouter(tags=["phones"])
admin_router = APIRouter(
    prefix="/api/admin", tags=["phones"], dependencies=[Depends(require_account)]
)


def _student_me(db, settings, person: Person) -> StudentMe:
    return StudentRecords(db, settings, person).me()


def _code_out(
    request: Request, settings, row, code: str, student: str | None = None
) -> LinkCodeOut:
    base, pin = server_address(request, settings)
    return LinkCodeOut(
        id=row.id,
        payload=link_payload(base, pin, code),
        server=base,
        expires_at=row.expires_at,
        expires_in=max(0, int((row.expires_at - utcnow()).total_seconds())),
        student=student,
    )


# ------------------------------------------------------------- your own phone
@router.post("/api/auth/link-code", status_code=201)
def my_link_code(
    request: Request, account: AccountDep, db: DbDep, settings: SettingsDep
) -> LinkCodeOut:
    """A QR code that signs the app in as you (any role, view-only too)."""
    row, code = PhoneLinks(db, settings).code_for_account(account)
    return _code_out(request, settings, row, code)


@router.get("/api/auth/link-code/{code_id}")
def link_code_status(
    code_id: int, account: AccountDep, db: DbDep, settings: SettingsDep
) -> LinkCodeStatus:
    """Whether a QR code you showed was scanned yet (the admin panel asks every few seconds)."""
    row = PhoneLinks(db, settings).code_status(code_id, account)
    return LinkCodeStatus(
        used=row.used_at is not None,
        expired=row.used_at is None and row.expires_at < utcnow(),
        device_name=row.device_name,
    )


@router.post("/api/auth/link")
def link(
    body: LinkRequest, request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> LinkResult:
    """The app scanned a QR code: sign in as the account, or link the phone to the student."""
    throttle = request.app.state.login_throttle
    client = _client_key(request)
    if throttle.is_blocked(client):
        raise RateLimitedError("Too many attempts. Try again later.")
    try:
        account, student = PhoneLinks(db, settings).redeem(body.code, body.device_name)
    except AuthenticationError:
        throttle.record_failure(client)
        raise
    throttle.reset(client)
    secure = request.url.scheme == "https"
    if account is not None:
        response.delete_cookie(STUDENT_COOKIE, secure=secure, httponly=True, samesite="lax")
        _start_session(request, account, forget_on_close=False)  # the app keeps its sign-in
        return LinkResult(mode="account", session=_info(account))
    _, token, person = student
    request.session.clear()  # a student's phone is not signed in to any account
    response.set_cookie(
        STUDENT_COOKIE,
        token,
        max_age=STUDENT_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=secure,
    )
    return LinkResult(mode="student", student=_student_me(db, settings, person))


# ------------------------------------------------------------ a student's phone
@router.get("/api/student/me")
def student_me(request: Request, db: DbDep, settings: SettingsDep) -> StudentMe:
    """The student this phone is linked to."""
    _, person = PhoneLinks(db, settings).student_for(request.cookies.get(STUDENT_COOKIE))
    return _student_me(db, settings, person)


@router.get("/api/student/messages")
def student_messages(request: Request, db: DbDep, settings: SettingsDep) -> StudentMessages:
    """The student's conversation with the mentors, oldest first; marks answers as read."""
    _, person = PhoneLinks(db, settings).student_for(request.cookies.get(STUDENT_COOKIE))
    messages = MessageService(db, settings).for_student(person)
    return StudentMessages(messages=[MessageOut.model_validate(m) for m in messages])


@router.post("/api/student/messages", status_code=201)
def student_send(body: MessageIn, request: Request, db: DbDep, settings: SettingsDep) -> MessageOut:
    """The student writes to the mentors."""
    _, person = PhoneLinks(db, settings).student_for(request.cookies.get(STUDENT_COOKIE))
    return MessageOut.model_validate(MessageService(db, settings).student_sends(person, body.body))


# ------------------------------------- a student's own login (the website and the app)
def _login_out(account) -> StudentLogin:
    if account is None:
        return StudentLogin()
    return StudentLogin(
        username=account.username, must_change_password=account.must_change_password
    )


@router.get("/api/student/login")
def student_login(request: Request, db: DbDep, settings: SettingsDep) -> StudentLogin:
    """The username of the student's own login, if they made one."""
    _, person = PhoneLinks(db, settings).student_for(request.cookies.get(STUDENT_COOKIE))
    return _login_out(AccountService(db, settings).student_login(person.id))


@router.post("/api/student/login", status_code=201)
def make_student_login(
    body: StudentLoginCreate, request: Request, db: DbDep, settings: SettingsDep
) -> StudentLogin:
    """A student makes their own login from their linked phone: a username and password of their
    choice, for the team website and for signing the app in again later."""
    _, person = PhoneLinks(db, settings).student_for(request.cookies.get(STUDENT_COOKIE))
    account, _ = AccountService(db, settings).create(
        body.username, "", AccountRole.STUDENT, person.id, password=body.password
    )
    return _login_out(account)


@router.patch("/api/student/login")
def change_student_login(
    body: StudentLoginChange, request: Request, db: DbDep, settings: SettingsDep
) -> StudentLogin:
    """Another username or password for the student's own login (the current password first).
    A new password signs out the student's other phones that signed in with the old one."""
    link, person = PhoneLinks(db, settings).student_for(request.cookies.get(STUDENT_COOKIE))
    accounts = AccountService(db, settings)
    account = accounts.student_login(person.id)
    if account is None:
        raise AuthenticationError("You have no login yet.", "no_student_login")
    if body.username is not None:
        account = accounts.change_username(account, body.username, body.current_password)
    if body.new_password:
        account = accounts.change_password(
            account, body.current_password, body.new_password, keep_phone=link.id
        )
    return _login_out(account)


@router.post("/api/student/unlink", status_code=204)
def student_unlink(request: Request, db: DbDep, settings: SettingsDep) -> Response:
    """The student unlinks this phone themselves."""
    links = PhoneLinks(db, settings)
    try:
        link_row, person = links.student_for(request.cookies.get(STUDENT_COOKIE))
        links.unlink(person.id, link_row.id)
    except AuthenticationError:
        pass  # not linked (any more): the same result
    response = Response(status_code=204)
    response.delete_cookie(
        STUDENT_COOKIE, secure=request.url.scheme == "https", httponly=True, samesite="lax"
    )
    return response


# --------------------------------------------------- students' phones, for admins
@admin_router.post("/people/{person_id}/link-code", status_code=201)
def student_link_code(
    person_id: int,
    request: Request,
    people: PeopleDep,
    account: AdminDep,
    db: DbDep,
    settings: SettingsDep,
) -> LinkCodeOut:
    """A QR code that links a student's phone to them (admins)."""
    person = people.get(person_id)
    row, code = PhoneLinks(db, settings).code_for_student(person, account)
    return _code_out(request, settings, row, code, student=person.full_name)


@admin_router.get("/people/{person_id}/phones")
def student_phones(
    person_id: int, people: PeopleDep, db: DbDep, settings: SettingsDep
) -> list[PhoneLinkOut]:
    people.get(person_id)  # 404 for someone who does not exist
    return [PhoneLinkOut.model_validate(p) for p in PhoneLinks(db, settings).phones(person_id)]


@admin_router.get("/people/{person_id}/login")
def student_login_admin(
    person_id: int, people: PeopleDep, db: DbDep, settings: SettingsDep, _: AdminDep
) -> StudentLoginAdmin:
    """The student's own login for the team website and the app, if they have one (admins)."""
    people.get(person_id)
    account = AccountService(db, settings).student_login(person_id)
    if account is None:
        return StudentLoginAdmin()
    return StudentLoginAdmin(
        account_id=account.id,
        username=account.username,
        must_change_password=account.must_change_password,
        is_active=account.is_active,
        last_login_at=account.last_login_at,
    )


@admin_router.post("/people/{person_id}/login", status_code=201)
def give_student_login(
    person_id: int, people: PeopleDep, db: DbDep, settings: SettingsDep, _: AdminDep
) -> AccountWithPassword:
    """A login for the student, with a temporary password they change when they first sign in
    (on the team website or in the app). The username is made from their name."""
    person = people.get(person_id)
    account, password = AccountService(db, settings).create("", "", AccountRole.STUDENT, person.id)
    return AccountWithPassword(
        account=AccountOut.model_validate(account), temporary_password=password
    )


@admin_router.delete("/people/{person_id}/phones/{link_id}", status_code=204)
def unlink_student_phone(
    person_id: int, link_id: int, db: DbDep, settings: SettingsDep, _: AdminDep
) -> Response:
    PhoneLinks(db, settings).unlink(person_id, link_id)
    return Response(status_code=204)
