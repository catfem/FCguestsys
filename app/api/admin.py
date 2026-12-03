"""Admin endpoints: people, faces, presence, calendar, points, access log, maintenance."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app import __version__
from app.api.deps import (
    AccessDep,
    CapturesDep,
    DbDep,
    FacesDep,
    PeopleDep,
    SettingsDep,
    read_uploads,
    require_admin,
)
from app.models import Direction, PersonStatus, PersonType
from app.schemas import (
    AccessEventOut,
    AdminCreateForm,
    CalendarDayDetail,
    CalendarMonth,
    ExportArchive,
    ExportInfo,
    FaceSampleOut,
    HoursReport,
    Message,
    Page,
    PersonAdmin,
    PersonDetail,
    PersonUpdate,
    PointAdjustmentIn,
    PointAdjustmentOut,
    PointsReport,
    PresenceReport,
    Stats,
    SystemInfo,
    TeamDayIn,
    UnknownFaceOut,
)
from app.services.attendance import Attendance
from app.services.errors import NotFoundError
from app.services.export import DataExport
from app.services.ledger import Points, TeamCalendar
from app.services.presence import Presence

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


# --------------------------------------------------------------------- overview
@router.get("/stats")
def stats(people: PeopleDep) -> Stats:
    return people.stats()


@router.get("/system")
def system_info(settings: SettingsDep, faces: FacesDep) -> SystemInfo:
    return SystemInfo(
        app_name=settings.app_name,
        version=__version__,
        engine=faces.engine.name,
        indexed_samples=len(faces.index),
        indexed_people=faces.index.person_count,
        match_threshold=settings.match_threshold,
        detection_score_threshold=settings.detection_score_threshold,
        min_face_size=settings.min_face_size,
        scan_cooldown_seconds=settings.scan_cooldown_seconds,
        guest_pass_hours=settings.guest_pass_hours,
        require_user_approval=settings.require_user_approval,
        default_admin_password=settings.admin_password == "admin",
        timezone=settings.timezone,
        closing_time=settings.closing_time.strftime("%H:%M"),
        auto_sign_out=settings.auto_sign_out,
        auto_sign_out_time=settings.auto_sign_out_time.strftime("%H:%M"),
        unknown_retention_days=settings.unknown_retention_days,
        season_start=settings.season_start_date().isoformat(),
        require_mentor=settings.require_mentor,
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
        clearances=form.clearances,
    )
    return PersonDetail.model_validate(people.get(person.id))


@router.get("/people/{person_id}")
def get_person(person_id: int, people: PeopleDep) -> PersonDetail:
    return PersonDetail.model_validate(people.get(person_id))


@router.patch("/people/{person_id}")
def update_person(person_id: int, changes: PersonUpdate, people: PeopleDep) -> PersonDetail:
    return PersonDetail.model_validate(people.update(person_id, changes))


@router.delete("/people/{person_id}", status_code=204)
def delete_person(person_id: int, people: PeopleDep) -> Response:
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
    return [UnknownFaceOut.model_validate(u) for u in captures.list()]


@router.get("/captures/{capture_id}/photo")
def capture_photo(capture_id: int, captures: CapturesDep) -> Response:
    photo = captures.photo(captures.get(capture_id))
    return Response(
        photo, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"}
    )


@router.post("/captures/{capture_id}/register", status_code=201)
def register_capture(
    capture_id: int,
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
        clearances=form.clearances,
    )
    return PersonDetail.model_validate(people.get(person.id))


@router.delete("/captures/{capture_id}", status_code=204)
def delete_capture(capture_id: int, captures: CapturesDep) -> Response:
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
    admin: Annotated[str, Depends(require_admin)],
) -> PointAdjustmentOut:
    return Points(db, settings).adjust(body.person_id, body.points, body.reason, admin)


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


# ----------------------------------------------------------------- face samples
@router.post("/people/{person_id}/samples", status_code=201)
def add_samples(
    person_id: int,
    people: PeopleDep,
    settings: SettingsDep,
    images: Annotated[list[UploadFile], File()],
) -> list[FaceSampleOut]:
    samples = people.add_samples(person_id, read_uploads(images, settings.max_upload_bytes))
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
def delete_sample(sample_id: int, people: PeopleDep) -> Response:
    people.delete_sample(sample_id)
    return Response(status_code=204)


# ------------------------------------------------------------------- access log
@router.get("/events")
def list_events(
    access: AccessDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    person_id: int | None = None,
    direction: Direction | None = None,
    granted: bool | None = None,
    q: str | None = None,
) -> Page[AccessEventOut]:
    items, total = access.list_events(limit, offset, person_id, direction, granted, q)
    return Page[AccessEventOut](
        items=[AccessEventOut.model_validate(e) for e in items], total=total
    )


@router.delete("/events")
def clear_events(access: AccessDep) -> Message:
    count = access.clear_events()
    return Message(message=f"Deleted {count} access events.", count=count)


# ------------------------------------------------------------------ maintenance
@router.post("/maintenance/purge-expired-guests")
def purge_expired_guests(people: PeopleDep) -> Message:
    count = people.purge_expired_guests()
    return Message(message=f"Removed {count} expired guest(s).", count=count)


@router.post("/maintenance/sign-out-everyone")
def sign_out_everyone(db: DbDep, settings: SettingsDep) -> Message:
    count = Attendance(db, settings).sign_out_everyone()
    return Message(message=f"Signed out {count} people.", count=count)


@router.post("/maintenance/reload-index")
def reload_index(people: PeopleDep, faces: FacesDep) -> Message:
    people.reload_index()
    return Message(
        message=f"Index rebuilt with {len(faces.index)} face samples.", count=len(faces.index)
    )
