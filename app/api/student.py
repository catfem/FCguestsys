"""A linked student's phone (student mode): their own hours, visits, points, classes, the days
they can't come, and the mentors' announcements. Linking, /me and messages are in phones.py."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Response

from app.api.deps import DbDep, SettingsDep, StudentDep
from app.schemas import (
    AbsenceIn,
    AbsenceOut,
    AnnouncementOut,
    StudentCalendar,
    StudentClasses,
    StudentHome,
    StudentHours,
    StudentPoints,
    StudentVisits,
    _normalize_datetime,
)
from app.services.announcements import Announcements
from app.services.classes import Absences
from app.services.student import StudentRecords

router = APIRouter(prefix="/api/student", tags=["student"])


@router.get("/home")
def home(person: StudentDep, db: DbDep, settings: SettingsDep) -> StudentHome:
    """Everything the app's first screen shows, in one answer."""
    return StudentRecords(db, settings, person).home()


@router.get("/hours")
def hours(person: StudentDep, db: DbDep, settings: SettingsDep) -> StudentHours:
    return StudentRecords(db, settings, person).hours()


@router.get("/visits")
def visits(
    person: StudentDep, db: DbDep, settings: SettingsDep, before: datetime | None = None
) -> StudentVisits:
    """This season's visits, newest first; `before` (a visit's start) for the next page."""
    return StudentRecords(db, settings, person).visits(before=_normalize_datetime(before))


@router.get("/points")
def points(person: StudentDep, db: DbDep, settings: SettingsDep) -> StudentPoints:
    return StudentRecords(db, settings, person).points()


@router.get("/calendar")
def calendar(
    person: StudentDep, db: DbDep, settings: SettingsDep, month: str | None = None
) -> StudentCalendar:
    return StudentRecords(db, settings, person).calendar(month)


@router.get("/classes")
def classes(person: StudentDep, db: DbDep, settings: SettingsDep) -> StudentClasses:
    return StudentRecords(db, settings, person).classes()


@router.get("/announcements")
def announcements(person: StudentDep, db: DbDep, settings: SettingsDep) -> list[AnnouncementOut]:
    return Announcements(db, settings).for_student(person)


@router.get("/absences")
def absences(person: StudentDep, db: DbDep, settings: SettingsDep) -> list[AbsenceOut]:
    """The days from today on that the student said they can't come."""
    service = Absences(db, settings)
    return service.for_person(person, first=service.today())


@router.post("/absences", status_code=201)
def add_absence(
    body: AbsenceIn, person: StudentDep, db: DbDep, settings: SettingsDep
) -> AbsenceOut:
    """ "I can't come" on a day (again for the same day changes the reason)."""
    return Absences(db, settings).add(person, body.day, body.reason)


@router.delete("/absences/{absence_id}", status_code=204)
def remove_absence(absence_id: int, person: StudentDep, db: DbDep, settings: SettingsDep):
    Absences(db, settings).remove(person, absence_id)
    return Response(status_code=204)
