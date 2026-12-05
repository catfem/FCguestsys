"""Classes, their attendance, the days students can't come, and announcements (admin panel).

Everyone signed in can read them; changes need a mentor or an admin (the router's
`require_account` refuses viewers' changes).
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Response

from app.api.deps import AccountDep, DbDep, SettingsDep, require_account
from app.schemas import (
    AbsenceOut,
    AnnouncementIn,
    AnnouncementOut,
    ClassAttendance,
    ClassIn,
    ClassOut,
    ClassSkipIn,
)
from app.services.announcements import Announcements
from app.services.classes import Absences, Classes

router = APIRouter(prefix="/api/admin", tags=["schedule"], dependencies=[Depends(require_account)])


# --------------------------------------------------------------------- classes
@router.get("/classes")
def list_classes(db: DbDep, settings: SettingsDep) -> list[ClassOut]:
    return Classes(db, settings).list()


@router.post("/classes", status_code=201)
def create_class(body: ClassIn, account: AccountDep, db: DbDep, settings: SettingsDep) -> ClassOut:
    return Classes(db, settings).create(body, account.display_name or account.username)


@router.get("/classes/{class_id}")
def get_class(class_id: int, db: DbDep, settings: SettingsDep) -> ClassOut:
    return Classes(db, settings).one(class_id)


@router.put("/classes/{class_id}")
def update_class(class_id: int, body: ClassIn, db: DbDep, settings: SettingsDep) -> ClassOut:
    return Classes(db, settings).update(class_id, body)


@router.delete("/classes/{class_id}", status_code=204)
def delete_class(class_id: int, db: DbDep, settings: SettingsDep) -> Response:
    Classes(db, settings).delete(class_id)
    return Response(status_code=204)


@router.post("/classes/{class_id}/skips")
def skip_class(class_id: int, body: ClassSkipIn, db: DbDep, settings: SettingsDep) -> ClassOut:
    """Cancel one day of a class (a holiday, exam week)."""
    return Classes(db, settings).skip(class_id, body.day)


@router.delete("/classes/{class_id}/skips/{day}")
def unskip_class(class_id: int, day: date, db: DbDep, settings: SettingsDep) -> ClassOut:
    return Classes(db, settings).skip(class_id, day, skipped=False)


@router.get("/classes/{class_id}/attendance")
def class_attendance(class_id: int, day: date, db: DbDep, settings: SettingsDep) -> ClassAttendance:
    """Who came to one class on one day, by team; students of other teams apart."""
    return Classes(db, settings).attendance(class_id, day)


# -------------------------------------------------------------------- absences
@router.get("/absences")
def list_absences(
    db: DbDep, settings: SettingsDep, start: date | None = None, end: date | None = None
) -> list[AbsenceOut]:
    """The days students said they can't come (from today, unless `start` is given)."""
    service = Absences(db, settings)
    first = start or service.today()
    return service.between(first, end or date(first.year + 1, first.month, 1))


# --------------------------------------------------------------- announcements
@router.get("/announcements")
def list_announcements(db: DbDep, settings: SettingsDep) -> list[AnnouncementOut]:
    return Announcements(db, settings).latest()


@router.post("/announcements", status_code=201)
def create_announcement(
    body: AnnouncementIn, account: AccountDep, db: DbDep, settings: SettingsDep
) -> AnnouncementOut:
    return Announcements(db, settings).create(body, account)


@router.delete("/announcements/{announcement_id}", status_code=204)
def delete_announcement(announcement_id: int, db: DbDep, settings: SettingsDep) -> Response:
    Announcements(db, settings).delete(announcement_id)
    return Response(status_code=204)
