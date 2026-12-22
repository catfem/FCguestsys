"""Admin endpoints: people, faces, presence, calendar, points, access log, maintenance."""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app import __version__
from app.api.deps import (
    AccessDep,
    AccountDep,
    AdminDep,
    CapturesDep,
    CorrectionsDep,
    DbDep,
    FacesDep,
    MentorDep,
    PeopleDep,
    SettingsDep,
    read_uploads,
    require_account,
)
from app.models import (
    Account,
    AccountRole,
    Direction,
    KioskCamera,
    KioskDevice,
    PersonStatus,
    PersonType,
)
from app.schemas import (
    AccessEventOut,
    AccountCreate,
    AccountOut,
    AccountUpdate,
    AccountWithPassword,
    AccuracyOut,
    AdminCreateForm,
    BackupInfo,
    CalendarDayDetail,
    CalendarMonth,
    CaptureAssign,
    ExportArchive,
    ExportInfo,
    FaceSampleOut,
    HoursReport,
    KioskCameraOut,
    KioskDeviceIn,
    KioskDeviceOut,
    KioskDeviceUpdate,
    Message,
    Page,
    PersonAdmin,
    PersonDetail,
    PersonUpdate,
    PointAdjustmentIn,
    PointAdjustmentOut,
    PointsReport,
    PresenceReport,
    RestoreResult,
    Stats,
    StudentLoginMade,
    SystemInfo,
    TeamDayIn,
    UnknownFaceOut,
    UpdateInfo,
    UpdateSettings,
    UpdateStarted,
)
from app.services.access import LivenessMemory, Sightings
from app.services.accounts import KEEP, AccountService
from app.services.attendance import Attendance
from app.services.backup import Backups
from app.services.captures import CaptureService
from app.services.errors import ForbiddenError, NotFoundError
from app.services.export import DataExport
from app.services.kiosk_devices import (
    COOKIE,
    COOKIE_MAX_AGE,
    CameraChange,
    KioskDevices,
    kiosk_mode,
)
from app.services.learning import LearningMemory
from app.services.ledger import Points, TeamCalendar
from app.services.people import PeopleService
from app.services.presence import Presence
from app.services.updates import Updates, utcnow

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_account)])


# --------------------------------------------------------------------- overview
@router.get("/stats")
def stats(people: PeopleDep) -> Stats:
    return people.stats()


@router.get("/system")
def system_info(request: Request, settings: SettingsDep, faces: FacesDep, db: DbDep) -> SystemInfo:
    return SystemInfo(
        app_name=settings.app_name,
        version=__version__,
        engine=faces.description,
        liveness=faces.liveness_description,
        liveness_threshold=settings.liveness_threshold,
        indexed_samples=len(faces.index),
        indexed_people=faces.index.person_count,
        match_threshold=settings.match_threshold,
        detection_score_threshold=settings.detection_score_threshold,
        min_face_size=settings.min_face_size,
        scan_cooldown_seconds=settings.scan_cooldown_seconds,
        guest_pass_hours=settings.guest_pass_hours,
        require_user_approval=settings.require_user_approval,
        # A temporary password on an account that can open this panel (a student's own login can't).
        default_admin_password=any(
            a.must_change_password
            for a in AccountService(db, settings).list()
            if a.is_active and a.role != AccountRole.STUDENT
        ),
        timezone=settings.timezone,
        closing_time=settings.closing_time.strftime("%H:%M"),
        auto_sign_out=settings.auto_sign_out,
        auto_sign_out_time=settings.auto_sign_out_time.strftime("%H:%M"),
        unknown_retention_days=settings.unknown_retention_days,
        season_start=settings.season_start_date().isoformat(),
        public_url=settings.public_url,
        kiosk_access=kiosk_mode(settings, request),  # as it applies to this browser
    )


# ------------------------------------------------------------------------ hours
@router.get("/hours")
def hours(db: DbDep, settings: SettingsDep) -> HoursReport:
    """Workshop hours per team member: today, this week, this season."""
    return Attendance(db, settings).report()


# ----------------------------------------------------------------------- people
@router.get("/people")
def list_people(
    people: PeopleDep,
    q: str | None = None,
    person_type: Annotated[PersonType | None, Query(alias="type")] = None,
    status: PersonStatus | None = None,
    inside: bool | None = None,
) -> list[PersonAdmin]:
    return [PersonAdmin.model_validate(p) for p in people.list(q, person_type, status, inside)]


@router.post("/people", status_code=201)
def create_person(
    _: AdminDep,
    people: PeopleDep,
    settings: SettingsDep,
    form: Annotated[AdminCreateForm, Form()],
    images: Annotated[list[UploadFile], File()],
) -> PersonDetail:
    person, _ = people.enroll(
        form,
        person_type=form.person_type,
        images=read_uploads(images, settings.max_upload_bytes),
        status=form.status,
        valid_until=form.valid_until,
    )
    return PersonDetail.model_validate(people.get(person.id))


@router.get("/people/{person_id}")
def get_person(person_id: int, people: PeopleDep) -> PersonDetail:
    return PersonDetail.model_validate(people.get(person_id))


@router.patch("/people/{person_id}")
def update_person(
    person_id: int, changes: PersonUpdate, people: PeopleDep, account: MentorDep
) -> PersonDetail:
    """Change a person (admins). Mentors may only sign someone in or out (`is_inside`)."""
    if account.role != AccountRole.ADMIN and changes.model_fields_set - {"is_inside"}:
        raise ForbiddenError("Only admins can change people.", "admin_only")
    return PersonDetail.model_validate(people.update(person_id, changes))


@router.delete("/people/{person_id}", status_code=204)
def delete_person(person_id: int, people: PeopleDep, _: AdminDep) -> Response:
    people.delete(person_id)
    return Response(status_code=204)


# --------------------------------------------------------------------- presence
@router.get("/presence")
def presence(db: DbDep, settings: SettingsDep) -> PresenceReport:
    """Who is in now, which team members are not, unregistered faces today, late nights."""
    return Presence(db, settings).report()


# ------------------------------------------------------------ unregistered faces
@router.get("/captures")
def list_captures(captures: CapturesDep) -> list[UnknownFaceOut]:
    """Saved unregistered faces, newest first, each with who it may be (`suggestion`)."""
    return captures.list_with_suggestions()


@router.get("/captures/{capture_id}/photo")
def capture_photo(capture_id: int, captures: CapturesDep) -> Response:
    photo = captures.photo(captures.get(capture_id))
    return Response(
        photo, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"}
    )


@router.post("/captures/{capture_id}/register", status_code=201)
def register_capture(
    capture_id: int,
    _: AdminDep,
    captures: CapturesDep,
    people: PeopleDep,
    form: Annotated[AdminCreateForm, Form()],
) -> PersonDetail:
    """Create a person from a saved unregistered face (no new photos needed)."""
    person, _ = captures.register(
        captures.get(capture_id),
        form,
        form.person_type,
        status=form.status,
        valid_until=form.valid_until,
    )
    return PersonDetail.model_validate(people.get(person.id))


@router.post("/captures/{capture_id}/assign")
def assign_capture(
    capture_id: int,
    body: CaptureAssign,
    captures: CapturesDep,
    people: PeopleDep,
    _: AdminDep,
) -> PersonDetail:
    """This face is someone already registered: its photos become more samples of theirs."""
    person, _ = captures.assign(captures.get(capture_id), body.person_id, anyway=body.anyway)
    return PersonDetail.model_validate(people.get(person.id))


@router.delete("/captures/{capture_id}", status_code=204)
def delete_capture(capture_id: int, captures: CapturesDep, _: AdminDep) -> Response:
    captures.delete(capture_id)
    return Response(status_code=204)


# --------------------------------------------------------------------- calendar
@router.get("/calendar")
def calendar_month(db: DbDep, settings: SettingsDep, month: str | None = None) -> CalendarMonth:
    """Attendance per day for a month (YYYY-MM; default this month)."""
    return TeamCalendar(db, settings).month(month)


@router.get("/calendar/{day}")
def calendar_day(day: date, db: DbDep, settings: SettingsDep) -> CalendarDayDetail:
    """Who was in on a day and who was not."""
    return TeamCalendar(db, settings).day(day)


@router.put("/calendar/{day}/team-day")
def set_team_day(day: date, body: TeamDayIn, db: DbDep, settings: SettingsDep) -> CalendarDayDetail:
    """Mark a day the team is expected in (earns the team-day bonus)."""
    team_calendar = TeamCalendar(db, settings)
    team_calendar.set_team_day(day, body.title)
    return team_calendar.day(day)


@router.delete("/calendar/{day}/team-day")
def clear_team_day(day: date, db: DbDep, settings: SettingsDep) -> CalendarDayDetail:
    team_calendar = TeamCalendar(db, settings)
    team_calendar.clear_team_day(day)
    return team_calendar.day(day)


# ----------------------------------------------------------------------- points
@router.get("/points")
def points_report(
    db: DbDep,
    settings: SettingsDep,
    period: Literal["week", "month", "season"] = "season",
) -> PointsReport:
    return Points(db, settings).report(period)


@router.post("/points/adjustments", status_code=201)
def add_adjustment(
    body: PointAdjustmentIn,
    db: DbDep,
    settings: SettingsDep,
    account: AccountDep,
) -> PointAdjustmentOut:
    return Points(db, settings).adjust(
        body.person_id, body.points, body.reason, account.display_name
    )


@router.delete("/points/adjustments/{adjustment_id}", status_code=204)
def delete_adjustment(adjustment_id: int, db: DbDep, settings: SettingsDep) -> Response:
    Points(db, settings).delete_adjustment(adjustment_id)
    return Response(status_code=204)


# ----------------------------------------------------------------------- export
@router.get("/export")
def export_data(db: DbDep, settings: SettingsDep) -> Response:
    """Everything as CSV files in one ZIP (no face photos)."""
    exporter = DataExport(db, settings)
    return Response(
        exporter.build(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{exporter.filename()}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/exports")
def list_exports(db: DbDep, settings: SettingsDep) -> ExportInfo:
    """The automatic daily exports kept on the server."""
    exporter = DataExport(db, settings)
    return ExportInfo(
        keep_days=settings.auto_export_days,
        folder=str(exporter.folder),
        archives=[ExportArchive(name=p.name, size=p.stat().st_size) for p in exporter.archives()],
    )


@router.get("/exports/{name}")
def download_export(name: str, db: DbDep, settings: SettingsDep) -> FileResponse:
    path = DataExport(db, settings).archive(name)
    if path is None:
        raise NotFoundError("That export no longer exists.", "export_not_found")
    return FileResponse(path, media_type="application/zip", filename=path.name)


# ----------------------------------------------------------------------- backup
def _backups(request: Request) -> Backups:
    return Backups(request.app.state.db_engine, request.app.state.settings)


@router.get("/backup")
def download_backup(request: Request, _: AdminDep) -> FileResponse:
    """Everything, faces and accounts included, in one file that can be restored. Admins only:
    it holds every face photo and password hash."""
    backups = _backups(request)
    with tempfile.NamedTemporaryFile(prefix="fcguestsys-", suffix=".zip", delete=False) as out:
        try:
            backups.write(out)
        except BaseException:
            out.close()
            os.unlink(out.name)
            raise
    return FileResponse(
        out.name,
        media_type="application/zip",
        filename=backups.filename(),
        headers={"Cache-Control": "no-store"},
        background=BackgroundTask(os.unlink, out.name),
    )


@router.get("/backups")
def list_backups(request: Request, settings: SettingsDep, _: AdminDep) -> BackupInfo:
    """The backups kept on the server: the daily ones and those saved before a restore."""
    backups = _backups(request)
    return BackupInfo(
        keep_days=settings.auto_backup_days,
        folder=str(backups.folder),
        archives=[ExportArchive(name=p.name, size=p.stat().st_size) for p in backups.archives()],
    )


@router.get("/backups/{name}")
def download_saved_backup(name: str, request: Request, _: AdminDep) -> FileResponse:
    path = _backups(request).archive(name)
    if path is None:
        raise NotFoundError("That backup no longer exists.", "backup_not_found")
    return FileResponse(path, media_type="application/zip", filename=path.name)


@router.post("/backups/restore")
def restore_backup(
    request: Request,
    db: DbDep,
    actor: AdminDep,
    file: Annotated[UploadFile, File(description="A backup file (.zip) from this system")],
) -> RestoreResult:
    """Replace everything with an uploaded backup. The data as it was is saved first."""
    with tempfile.NamedTemporaryFile(prefix="fcguestsys-", suffix=".zip", delete=False) as out:
        shutil.copyfileobj(file.file, out, 1 << 20)
    try:
        return _restore(request, db, actor, Path(out.name))
    finally:
        os.unlink(out.name)


@router.post("/backups/{name}/restore")
def restore_saved_backup(name: str, request: Request, db: DbDep, actor: AdminDep) -> RestoreResult:
    """Restore a backup kept on the server: say, the one saved before the last restore."""
    path = _backups(request).archive(name)
    if path is None:
        raise NotFoundError("That backup no longer exists.", "backup_not_found")
    return _restore(request, db, actor, path)


def _restore(request: Request, db: Session, actor: Account, path: Path) -> RestoreResult:
    state = request.app.state
    actor_id, username, version = actor.id, actor.username, request.session.get("v")
    backups = _backups(request)
    backups.read_manifest(path)  # a file that is not a backup changes nothing, not even below
    db.rollback()  # end this request's read, so the restore can write
    # Until the faces are reloaded, nobody is recognised: a face must never be matched to the
    # person who had that id before the restore.
    state.faces.index.clear()
    state.faces.unknown_index.clear()
    try:
        result = backups.restore(path)
    finally:
        with state.session_factory() as fresh:
            PeopleService(fresh, state.faces, state.settings).reload_index()
            CaptureService(fresh, state.faces, state.settings).reload_index()
            AccountService(fresh, state.settings).ensure_first_account()
            account = fresh.get(Account, actor_id)
            signed_in = bool(
                account
                and account.username == username
                and account.is_active
                and account.session_version == version
            )
        state.sightings = Sightings()
        state.liveness_memory = LivenessMemory()
        state.learning = LearningMemory()
    if not signed_in:
        request.session.clear()
    manifest = result["manifest"]
    return RestoreResult(
        made_at=manifest.get("created_at"),
        app_version=manifest.get("app_version"),
        tables=result["tables"],
        before=result["before"].name if result["before"] else None,
        signed_in=signed_in,
    )


# ---------------------------------------------------------------------- updates
@router.get("/update")
def update_info(settings: SettingsDep, _: AdminDep) -> UpdateInfo:
    """This copy's version, the newest that passed CI, and how updates are set up."""
    updates = Updates(settings)
    if updates.stale():
        updates.check()  # the first look, or the version changed since: ask GitHub now
    return updates.info()


@router.post("/update/check")
def check_for_update(settings: SettingsDep, _: AdminDep) -> UpdateInfo:
    """Ask GitHub again (at most once a minute; otherwise the last answer)."""
    updates = Updates(settings)
    info = updates.info()
    if info.checked_at is None or (utcnow() - info.checked_at).total_seconds() >= 60:
        updates.check()
    return updates.info()


@router.patch("/update")
def change_update_settings(body: UpdateSettings, settings: SettingsDep, _: AdminDep) -> UpdateInfo:
    updates = Updates(settings)
    updates.set_auto(body.auto)
    return updates.info()


@router.post("/update")
async def start_update(request: Request, settings: SettingsDep, actor: AdminDep) -> UpdateStarted:
    """Stop the server to install the newest version; scripts/serve.py starts it again.

    A backup is saved first, and the old version comes back if the new one does not start.
    """
    await run_in_threadpool(Updates(settings).request, actor.username)
    stop = request.app.state.stop_server
    asyncio.get_running_loop().call_later(1.5, stop)  # once this answer has been sent
    return UpdateStarted(restarting=True)


# --------------------------------------------------------------------- accounts
@router.get("/accounts")
def list_accounts(db: DbDep, settings: SettingsDep, _: AdminDep) -> list[AccountOut]:
    return [AccountOut.model_validate(a) for a in AccountService(db, settings).list()]


@router.post("/accounts", status_code=201)
def create_account(
    body: AccountCreate, db: DbDep, settings: SettingsDep, _: AdminDep
) -> AccountWithPassword:
    """A new account with a temporary password, shown once; it must be changed at sign-in."""
    account, password = AccountService(db, settings).create(
        body.username, body.display_name, body.role, body.person_id
    )
    return AccountWithPassword(
        account=AccountOut.model_validate(account), temporary_password=password
    )


@router.post("/accounts/students", status_code=201)
def make_student_logins(db: DbDep, settings: SettingsDep, _: AdminDep) -> list[StudentLoginMade]:
    """A login for every active student who has none, each with a temporary password (shown
    once: hand them out, and each student chooses their own at the first sign-in)."""
    return [
        StudentLoginMade(
            person_id=person.id,
            full_name=person.full_name,
            username=account.username,
            temporary_password=password,
        )
        for person, account, password in AccountService(db, settings).make_student_logins()
    ]


@router.patch("/accounts/{account_id}")
def update_account(
    account_id: int, body: AccountUpdate, db: DbDep, settings: SettingsDep, actor: AdminDep
) -> AccountOut:
    account = AccountService(db, settings).update(
        account_id,
        actor,
        username=body.username,
        display_name=body.display_name,
        role=body.role,
        is_active=body.is_active,
        person_id=body.person_id if "person_id" in body.model_fields_set else KEEP,
    )
    return AccountOut.model_validate(account)


@router.post("/accounts/{account_id}/reset-password")
def reset_password(
    account_id: int, db: DbDep, settings: SettingsDep, _: AdminDep
) -> AccountWithPassword:
    account, password = AccountService(db, settings).reset_password(account_id)
    return AccountWithPassword(
        account=AccountOut.model_validate(account), temporary_password=password
    )


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(account_id: int, db: DbDep, settings: SettingsDep, actor: AdminDep) -> Response:
    AccountService(db, settings).delete(account_id, actor)
    return Response(status_code=204)


# ---------------------------------------------------------------- kiosk devices
def _device_out(device: KioskDevice, cameras: list[KioskCamera], here: bool) -> KioskDeviceOut:
    return KioskDeviceOut.model_validate(device).model_copy(
        update={
            "this_device": here,
            "cameras": [KioskCameraOut.model_validate(camera) for camera in cameras],
        }
    )


@router.get("/kiosk-devices")
def list_kiosk_devices(request: Request, db: DbDep, settings: SettingsDep) -> list[KioskDeviceOut]:
    """Paired kiosk screens, each with the webcams it reported."""
    devices = KioskDevices(db, settings)
    mine = devices.find(request.cookies.get(COOKIE))
    cameras = devices.all_cameras()
    return [
        _device_out(d, cameras.get(d.id, []), mine is not None and d.id == mine.id)
        for d in devices.list()
    ]


@router.post("/kiosk-devices", status_code=201)
def pair_kiosk_device(
    body: KioskDeviceIn,
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    account: AdminDep,
) -> KioskDeviceOut:
    """Set up the browser making this request as a kiosk (a long-lived, HTTP-only cookie)."""
    device, token = KioskDevices(db, settings).pair(body.name, account.display_name)
    response.set_cookie(
        COOKIE,
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    return KioskDeviceOut.model_validate(device).model_copy(update={"this_device": True})


@router.patch("/kiosk-devices/{device_id}")
def update_kiosk_device(
    device_id: int,
    body: KioskDeviceUpdate,
    request: Request,
    db: DbDep,
    settings: SettingsDep,
) -> KioskDeviceOut:
    """Rename a kiosk screen, or set up its cameras: which it uses, their names and what each
    records. The screen picks the change up within half a minute."""
    devices = KioskDevices(db, settings)
    device = devices.rename(device_id, body.name) if body.name else devices.get(device_id)
    if body.cameras is not None:
        changes = [CameraChange(c.id, c.used, c.name, c.mode) for c in body.cameras]
        devices.change(device.id, changes)
    mine = devices.find(request.cookies.get(COOKIE))
    return _device_out(device, devices.cameras(device), mine is not None and mine.id == device.id)


@router.delete("/kiosk-devices/{device_id}", status_code=204)
def remove_kiosk_device(
    device_id: int, db: DbDep, settings: SettingsDep, _admin: AdminDep
) -> Response:
    KioskDevices(db, settings).delete(device_id)
    return Response(status_code=204)


# ----------------------------------------------------------------- face samples
@router.post("/people/{person_id}/samples", status_code=201)
def add_samples(
    person_id: int,
    _: AdminDep,
    people: PeopleDep,
    settings: SettingsDep,
    images: Annotated[list[UploadFile], File()],
    anyway: Annotated[bool, Form()] = False,
) -> list[FaceSampleOut]:
    """More photos of a person. Photos that look like someone else are refused (409
    `face_registered`, with that person's name) unless `anyway`: the admin says it is them."""
    samples = people.add_samples(
        person_id, read_uploads(images, settings.max_upload_bytes), anyway=anyway
    )
    return [FaceSampleOut.model_validate(s) for s in samples]


@router.get("/samples/{sample_id}/image")
def sample_image(sample_id: int, people: PeopleDep) -> Response:
    sample = people.get_sample(sample_id)
    return Response(
        sample.thumbnail,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.delete("/samples/{sample_id}", status_code=204)
def delete_sample(sample_id: int, people: PeopleDep, _: AdminDep) -> Response:
    people.delete_sample(sample_id)
    return Response(status_code=204)


# ------------------------------------------------------------------- access log
@router.get("/events")
def list_events(
    access: AccessDep,
    corrections: CorrectionsDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    person_id: int | None = None,
    direction: Direction | None = None,
    granted: bool | None = None,
    q: str | None = None,
    close: bool = False,
) -> Page[AccessEventOut]:
    """The access log, newest first. `close`: only close calls and names marked wrong."""
    items, total = access.list_events(limit, offset, person_id, direction, granted, q, close)
    photos = corrections.photo_ids([e.id for e in items])
    return Page[AccessEventOut](
        items=[
            AccessEventOut.model_validate(e).model_copy(update={"has_photo": e.id in photos})
            for e in items
        ],
        total=total,
    )


@router.get("/events/accuracy")
def event_accuracy(
    corrections: CorrectionsDep, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> AccuracyOut:
    """How often the kiosk named someone lately, how often an admin marked it wrong, and the
    close calls."""
    return AccuracyOut.model_validate(corrections.accuracy(days))


@router.get("/events/{event_id}/photo")
def event_photo(event_id: int, corrections: CorrectionsDep) -> Response:
    """The face the kiosk saw for this entry (kept FC_ACCESS_PHOTO_DAYS)."""
    return Response(
        corrections.photo(event_id),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.post("/events/{event_id}/wrong-person")
def mark_wrong_person(
    event_id: int, corrections: CorrectionsDep, account: AdminDep
) -> AccessEventOut:
    """The kiosk named the wrong person ("not him/her"): the entry no longer counts for them,
    the face learned from it is forgotten, and the face is kept as an unregistered one."""
    event = corrections.mark_wrong(event_id, account.display_name or account.username)
    has_photo = bool(corrections.photo_ids([event.id]))
    return AccessEventOut.model_validate(event).model_copy(update={"has_photo": has_photo})


@router.delete("/events")
def clear_events(access: AccessDep, _: AdminDep) -> Message:
    count = access.clear_events()
    return Message(message=f"Deleted {count} access events.", count=count)


# ------------------------------------------------------------------ maintenance
@router.post("/maintenance/purge-expired-guests")
def purge_expired_guests(people: PeopleDep, _: AdminDep) -> Message:
    count = people.purge_expired_guests()
    return Message(message=f"Removed {count} expired guest(s).", count=count)


@router.post("/maintenance/sign-out-everyone")
def sign_out_everyone(db: DbDep, settings: SettingsDep) -> Message:
    count = Attendance(db, settings).sign_out_everyone()
    return Message(message=f"Signed out {count} people.", count=count)


@router.post("/maintenance/reload-index")
def reload_index(people: PeopleDep, faces: FacesDep, _: AdminDep) -> Message:
    people.reload_index()
    return Message(
        message=f"Index rebuilt with {len(faces.index)} face samples.", count=len(faces.index)
    )
