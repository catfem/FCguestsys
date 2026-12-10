"""Shared FastAPI dependencies."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request, UploadFile
from sqlalchemy.orm import Session

from app.config import Settings
from app.core import FaceService
from app.models import Account, AccountRole, KioskDevice, Person
from app.services.access import AccessService
from app.services.captures import CaptureService
from app.services.corrections import Corrections
from app.services.errors import AuthenticationError, ForbiddenError, PayloadTooLargeError
from app.services.kiosk_devices import KioskDevices
from app.services.people import PeopleService
from app.services.phone_links import STUDENT_COOKIE, PhoneLinks


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_faces(request: Request) -> FaceService:
    return request.app.state.faces


def get_db(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


SettingsDep = Annotated[Settings, Depends(get_settings)]
FacesDep = Annotated[FaceService, Depends(get_faces)]
DbDep = Annotated[Session, Depends(get_db)]


def get_people_service(db: DbDep, faces: FacesDep, settings: SettingsDep) -> PeopleService:
    return PeopleService(db, faces, settings)


def get_access_service(
    request: Request, db: DbDep, faces: FacesDep, settings: SettingsDep
) -> AccessService:
    state = request.app.state
    return AccessService(
        db, faces, settings, state.sightings, state.learning, state.liveness_memory
    )


def get_capture_service(db: DbDep, faces: FacesDep, settings: SettingsDep) -> CaptureService:
    return CaptureService(db, faces, settings)


PeopleDep = Annotated[PeopleService, Depends(get_people_service)]
AccessDep = Annotated[AccessService, Depends(get_access_service)]


def get_corrections(
    request: Request, db: DbDep, faces: FacesDep, settings: SettingsDep
) -> Corrections:
    return Corrections(db, faces, settings, request.app.state.sightings)


CorrectionsDep = Annotated[Corrections, Depends(get_corrections)]
CapturesDep = Annotated[CaptureService, Depends(get_capture_service)]


def session_account(request: Request, db: DbDep) -> Account:
    """Whoever is signed in, students' own logins too (only /api/auth uses this directly). A
    changed password, role or status ends older sessions."""
    account_id = request.session.get("account")
    account = db.get(Account, account_id) if isinstance(account_id, int) else None
    if (
        account is None
        or not account.is_active
        or account.session_version != request.session.get("v")
    ):
        request.session.clear()
        raise AuthenticationError("Admin login required")
    return account


SessionAccountDep = Annotated[Account, Depends(session_account)]


def current_account(account: SessionAccountDep) -> Account:
    """The signed-in mentor, admin or viewer. A student's own login never gets past this: it is
    for the team website and the app's student mode, not the admin panel."""
    if account.role == AccountRole.STUDENT:
        raise ForbiddenError(
            "This is a student's login: it is for the team website and the app.", "student_login"
        )
    return account


AccountDep = Annotated[Account, Depends(current_account)]


def require_account(request: Request, account: AccountDep) -> Account:
    """Any active account. View-only accounts may only read; a temporary password comes first."""
    if account.must_change_password:
        raise ForbiddenError("Change your temporary password first.", "password_change_required")
    if request.method not in ("GET", "HEAD") and account.role == AccountRole.VIEWER:
        raise ForbiddenError("This account can only view.", "view_only")
    return account


def require_admin_role(account: AccountDep) -> Account:
    if account.role != AccountRole.ADMIN:
        raise ForbiddenError("Only admins can do this.", "admin_only")
    return account


AdminDep = Annotated[Account, Depends(require_admin_role)]


def require_mentor_role(account: Annotated[Account, Depends(require_account)]) -> Account:
    """Mentors and admins: what view-only accounts may not even read (students' messages)."""
    if account.role == AccountRole.VIEWER:
        raise ForbiddenError("Only mentors and admins can do this.", "mentors_only")
    return account


MentorDep = Annotated[Account, Depends(require_mentor_role)]


def kiosk_guard(request: Request, db: DbDep, settings: SettingsDep) -> KioskDevice | None:
    """With FC_KIOSK_ACCESS=paired, only set-up kiosks (and the server's own screen) pass.
    Returns the paired screen making the request, if it is one."""
    return KioskDevices(db, settings).require(request)


# The paired kiosk screen making the request (None for an open or the server's own screen).
KioskScreenDep = Annotated[KioskDevice | None, Depends(kiosk_guard)]


def current_student(request: Request, db: DbDep, settings: SettingsDep) -> Person:
    """The student a phone is linked to (student mode), from its cookie."""
    _, person = PhoneLinks(db, settings).student_for(request.cookies.get(STUDENT_COOKIE))
    return person


StudentDep = Annotated[Person, Depends(current_student)]


def read_uploads(files: list[UploadFile], max_bytes: int) -> list[bytes]:
    """Read uploaded files into memory, enforcing a per-file size limit."""
    contents: list[bytes] = []
    for upload in files:
        data = upload.file.read(max_bytes + 1)
        if len(data) > max_bytes:
            limit_mb = max_bytes // (1024 * 1024)
            raise PayloadTooLargeError(
                f"'{upload.filename}' exceeds {limit_mb} MB",
                filename=upload.filename,
                limit_mb=limit_mb,
            )
        contents.append(data)
    return contents
