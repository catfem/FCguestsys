"""Classes on the calendar, who came to them, and the days students said they can't come.

A class is for one or more subteams (or every team), once or every week. Its attendance comes from
the workshop's own sign-ins and sign-outs, not from a camera in a room: a student of the class's
teams who was in the workshop during the class came. They were late if they arrived more than
FC_CLASS_GRACE_MINUTES after it started, and left early if they left more than that before it
ended. A student who said they can't come that day ("I can't come", from their phone) and didn't
come is excused. Students of other teams who were in during the class are counted apart.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    Absence,
    AccessEvent,
    ClassSkip,
    Person,
    PersonStatus,
    PersonType,
    Role,
    Subteam,
    TeamClass,
    utcnow,
)
from app.schemas import (
    AbsenceOut,
    Attendee,
    ClassAttendance,
    ClassIn,
    ClassOut,
    ClassSummary,
    MemberBrief,
    StudentClass,
    TeamCount,
)
from app.services.attendance import Visit, visits_from_events
from app.services.errors import InvalidInputError, NotFoundError
from app.services.ledger import LocalTime

# A student can say they can't come on a day from today up to this many days ahead.
ABSENCE_AHEAD = timedelta(days=90)


def subteams_of(row: TeamClass) -> list[Subteam]:
    return [Subteam(value) for value in row.subteams.split(",") if value]


def is_for(row: TeamClass, person: Person) -> bool:
    """Whether a class is for this student: every team, or the student's own."""
    teams = subteams_of(row)
    return not teams or person.subteam in teams


@dataclass(frozen=True)
class Occurrence:
    row: TeamClass
    day: date
    start: datetime  # naive UTC
    end: datetime
    skipped: bool

    def out(self) -> dict:
        return dict(
            class_id=self.row.id,
            title=self.row.title,
            subteams=subteams_of(self.row),
            day=self.day,
            start=self.start,
            end=self.end,
            start_time=self.row.start_time,
            end_time=self.row.end_time,
            place=self.row.place,
            note=self.row.note,
            weekly=self.row.weekly,
            skipped=self.skipped,
        )


@dataclass
class Presence:
    """One student at one class, from their visits."""

    arrived: datetime | None = None
    left: datetime | None = None  # None while still in
    seconds: int = 0
    late: bool = False
    left_early: bool = False

    @property
    def came(self) -> bool:
        return self.arrived is not None


class Classes:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.clock = LocalTime(settings)
        self.grace = timedelta(minutes=settings.class_grace_minutes)

    # ------------------------------------------------------------- schedule
    def get(self, class_id: int) -> TeamClass:
        row = self.db.get(TeamClass, class_id)
        if row is None:
            raise NotFoundError("That class doesn't exist any more.", "class_not_found")
        return row

    def one(self, class_id: int) -> ClassOut:
        return self.out(self.get(class_id))

    def list(self) -> list[ClassOut]:
        rows = self.db.scalars(select(TeamClass).order_by(TeamClass.day, TeamClass.start_time))
        skips = self._skips()
        return [self.out(row, skips) for row in rows]

    def out(self, row: TeamClass, skips: dict[int, set[date]] | None = None) -> ClassOut:
        skips = self._skips([row.id]) if skips is None else skips
        return ClassOut.model_validate(row).model_copy(
            update={"skipped": sorted(skips.get(row.id, set()))}
        )

    def create(self, data: ClassIn, author: str | None) -> ClassOut:
        row = TeamClass(created_by=author)
        self._fill(row, data)
        self.db.add(row)
        self.db.commit()
        return self.out(row)

    def update(self, class_id: int, data: ClassIn) -> ClassOut:
        row = self.get(class_id)
        self._fill(row, data)
        self.db.commit()
        return self.out(row)

    def delete(self, class_id: int) -> None:
        row = self.get(class_id)
        for skip in self.db.scalars(select(ClassSkip).where(ClassSkip.class_id == row.id)):
            self.db.delete(skip)
        self.db.delete(row)
        self.db.commit()

    def skip(self, class_id: int, day: date, skipped: bool = True) -> ClassOut:
        """Cancel (or bring back) one day of a class."""
        row = self.get(class_id)
        if not any(o.day == day for o in self._days_of(row, day, day)):
            raise InvalidInputError("The class doesn't take place that day.", "class_not_that_day")
        existing = self.db.scalar(
            select(ClassSkip).where(ClassSkip.class_id == row.id, ClassSkip.day == day)
        )
        if skipped and existing is None:
            self.db.add(ClassSkip(class_id=row.id, day=day))
        elif not skipped and existing is not None:
            self.db.delete(existing)
        self.db.commit()
        return self.out(row)

    def _fill(self, row: TeamClass, data: ClassIn) -> None:
        if data.end_time <= data.start_time:
            raise InvalidInputError(
                "A class must end after it starts, on the same day.", "class_times"
            )
        if data.weekly and data.until is not None and data.until < data.day:
            raise InvalidInputError(
                "The last week can't be before the first.", "class_until_before_start"
            )
        row.title = data.title
        row.subteams = ",".join(team.value for team in data.subteams)
        row.day = data.day
        row.weekly = data.weekly
        row.until = data.until if data.weekly else None
        row.start_time, row.end_time = data.start_time, data.end_time
        row.place, row.note = data.place, data.note

    def _skips(self, class_ids: Iterable[int] | None = None) -> dict[int, set[date]]:
        stmt = select(ClassSkip)
        if class_ids is not None:
            stmt = stmt.where(ClassSkip.class_id.in_(list(class_ids)))
        skips: dict[int, set[date]] = defaultdict(set)
        for skip in self.db.scalars(stmt):
            skips[skip.class_id].add(skip.day)
        return skips

    # ---------------------------------------------------------- occurrences
    def _days_of(self, row: TeamClass, first: date, last: date) -> list[Occurrence]:
        if not row.weekly:
            days = [row.day] if first <= row.day <= last else []
        else:
            end = min(last, row.until) if row.until else last
            day = max(first, row.day)
            day += timedelta(days=(row.day.weekday() - day.weekday()) % 7)
            days = []
            while day <= end:
                days.append(day)
                day += timedelta(days=7)
        return [
            Occurrence(
                row,
                day,
                self.clock.utc(day, row.start_time),
                self.clock.utc(day, row.end_time),
                False,
            )
            for day in days
        ]

    def occurrences(
        self, first: date, last: date, person: Person | None = None
    ) -> list[Occurrence]:
        """Every time a class takes place between two days (inclusive), cancelled days included
        (marked), in time order. With `person`, only the classes for that student."""
        rows = [
            row
            for row in self.db.scalars(select(TeamClass).where(TeamClass.day <= last))
            if (row.until is None or row.until >= first) and (person is None or is_for(row, person))
        ]
        skips = self._skips(row.id for row in rows)
        found = [
            Occurrence(o.row, o.day, o.start, o.end, o.day in skips.get(o.row.id, set()))
            for row in rows
            for o in self._days_of(row, first, last)
        ]
        found.sort(key=lambda o: (o.start, o.row.title))
        return found

    def occurrence(self, class_id: int, day: date) -> Occurrence:
        row = self.get(class_id)
        found = self._days_of(row, day, day)
        if not found:
            raise InvalidInputError("The class doesn't take place that day.", "class_not_that_day")
        skipped = day in self._skips([row.id]).get(row.id, set())
        o = found[0]
        return Occurrence(o.row, o.day, o.start, o.end, skipped)

    # ----------------------------------------------------------- attendance
    def visits(
        self, people: Iterable[Person], first: datetime, last: datetime, now: datetime
    ) -> dict[int, list[Visit]]:
        """Each person's visits overlapping first..last (naive UTC)."""
        people = list(people)
        events: dict[int, list[AccessEvent]] = defaultdict(list)
        if people:
            # A day either side, so a visit that began before the window or ended after it still
            # pairs up (everyone still in is signed out by the morning).
            for event in self.db.scalars(
                select(AccessEvent).where(
                    AccessEvent.person_id.in_([p.id for p in people]),
                    AccessEvent.granted.is_(True),
                    AccessEvent.created_at >= first - timedelta(days=1),
                    AccessEvent.created_at <= min(last + timedelta(days=1), now),
                )
            ):
                events[event.person_id].append(event)
        return {
            p.id: [
                v
                for v in visits_from_events(events[p.id], open_until=now if p.is_inside else None)
                if v.end > first and v.start < last
            ]
            for p in people
        }

    def presence(self, visits: list[Visit], o: Occurrence, now: datetime) -> Presence:
        inside = [v for v in visits if v.end > o.start and v.start < o.end]
        if not inside:
            return Presence()
        arrived = min(v.start for v in inside)
        still_in = any(v.end >= now for v in inside) and now < o.end
        left = None if still_in else max(v.end for v in inside)
        return Presence(
            arrived=arrived,
            left=left,
            seconds=round(sum(v.overlap(o.start, o.end) for v in inside)),
            late=arrived > o.start + self.grace,
            left_early=left is not None and left < o.end - self.grace,
        )

    def status(self, presence: Presence, o: Occurrence, absent_days: set[date], now: datetime):
        if presence.came:
            return "came"
        if o.day in absent_days:
            return "excused"
        return "pending" if now < o.end else "missed"

    def expected(self, o: Occurrence) -> list[Person]:
        """The students a class is for, who were members by the time it ended."""
        return [
            p
            for p in self.db.scalars(
                select(Person).where(
                    Person.person_type == PersonType.USER,
                    Person.role == Role.STUDENT,
                    Person.status == PersonStatus.ACTIVE,
                    Person.created_at < o.end,
                )
            )
            if is_for(o.row, p)
        ]

    def attendance(self, class_id: int, day: date, now: datetime | None = None) -> ClassAttendance:
        now = now or utcnow()
        o = self.occurrence(class_id, day)
        expected = self.expected(o)
        expected_ids = {p.id for p in expected}
        students = list(
            self.db.scalars(
                select(Person).where(
                    Person.person_type == PersonType.USER, Person.role == Role.STUDENT
                )
            )
        )
        visits = self.visits(students, o.start, o.end, now)
        reasons = {
            a.person_id: a.reason
            for a in self.db.scalars(select(Absence).where(Absence.day == o.day))
        }

        def row(person: Person) -> Attendee:
            seen = self.presence(visits.get(person.id, []), o, now)
            absent_days = {o.day} if person.id in reasons else set()
            return Attendee(
                **MemberBrief.model_validate(person).model_dump(),
                status="pending" if o.skipped else self.status(seen, o, absent_days, now),
                arrived=seen.arrived,
                left=seen.left,
                seconds=seen.seconds,
                late=seen.late,
                left_early=seen.left_early,
                reason=reasons.get(person.id),
            )

        expected_rows = sorted((row(p) for p in expected), key=_attendee_order)
        others = sorted(
            (
                row(p)
                for p in students
                if p.id not in expected_ids and self.presence(visits.get(p.id, []), o, now).came
            ),
            key=_attendee_order,
        )
        return ClassAttendance(
            occurrence=self._summary(o, expected_rows, others),
            expected=expected_rows,
            others=others,
        )

    def summaries(self, occurrences: list[Occurrence], now: datetime) -> list[ClassSummary]:
        """Attendance counts for several occurrences (the calendar's day panel)."""
        return [
            self.attendance(o.row.id, o.day, now).occurrence
            if not o.skipped
            else self._summary(o, [], [])
            for o in occurrences
        ]

    def _summary(self, o: Occurrence, expected: list[Attendee], others: list[Attendee]):
        # A class for some teams lists each of them; one for every team, the teams it had.
        teams = subteams_of(o.row) or [
            team for team in [*Subteam, None] if any(a.subteam == team for a in expected)
        ]
        by_team = [
            TeamCount(
                subteam=team,
                came=sum(a.subteam == team and a.status == "came" for a in expected),
                expected=sum(a.subteam == team for a in expected),
            )
            for team in teams
        ]
        return ClassSummary(
            **o.out(),
            came=sum(a.status == "came" for a in expected),
            expected=len(expected),
            excused=sum(a.status == "excused" for a in expected),
            late=sum(a.late for a in expected),
            others=len(others),
            by_team=by_team,
        )

    def for_student(
        self, person: Person, first: date, last: date, now: datetime | None = None
    ) -> list[StudentClass]:
        """A student's classes between two days, with whether they came."""
        now = now or utcnow()
        found = [o for o in self.occurrences(first, last, person) if o.end > person.created_at]
        if not found:
            return []
        visits = self.visits([person], found[0].start, found[-1].end, now)[person.id]
        absent_days = Absences(self.db, self.settings).days(person, first, last)
        items = []
        for o in found:
            seen = self.presence(visits, o, now)
            items.append(
                StudentClass(
                    **o.out(),
                    status="pending" if o.skipped else self.status(seen, o, absent_days, now),
                    arrived=seen.arrived,
                    left=seen.left,
                    late=seen.late,
                    left_early=seen.left_early,
                )
            )
        return items


def _attendee_order(row: Attendee):
    order = {"came": 0, "pending": 1, "excused": 2, "missed": 3}
    return (order[row.status], row.subteam or "", row.full_name)


# ------------------------------------------------------------------ absences
class Absences:
    """'I can't come': a student says from their phone that they will miss a day."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.clock = LocalTime(settings)

    def today(self, now: datetime | None = None) -> date:
        return self.clock.local(now or utcnow()).date()

    def add(
        self, person: Person, day: date, reason: str, now: datetime | None = None
    ) -> AbsenceOut:
        today = self.today(now)
        if day < today or day > today + ABSENCE_AHEAD:
            raise InvalidInputError(
                "Choose today or a day in the next 90 days.", "absence_day", days=90
            )
        row = self.db.scalar(
            select(Absence).where(Absence.person_id == person.id, Absence.day == day)
        )
        if row is None:
            row = Absence(person_id=person.id, day=day)
            self.db.add(row)
        row.reason = reason
        self.db.commit()
        return self._out(row, person)

    def remove(self, person: Person, absence_id: int, now: datetime | None = None) -> None:
        row = self.db.get(Absence, absence_id)
        if row is None or row.person_id != person.id:
            raise NotFoundError("That day isn't on your list any more.", "absence_not_found")
        if row.day < self.today(now):
            raise InvalidInputError("That day has passed.", "absence_past")
        self.db.delete(row)
        self.db.commit()

    def for_person(
        self, person: Person, first: date | None = None, last: date | None = None
    ) -> list[AbsenceOut]:
        stmt = select(Absence).where(Absence.person_id == person.id).order_by(Absence.day)
        if first is not None:
            stmt = stmt.where(Absence.day >= first)
        if last is not None:
            stmt = stmt.where(Absence.day <= last)
        return [self._out(row, person) for row in self.db.scalars(stmt)]

    def days(self, person: Person, first: date, last: date) -> set[date]:
        return {a.day for a in self.for_person(person, first, last)}

    def between(self, first: date, last: date) -> list[AbsenceOut]:
        rows = self.db.scalars(
            select(Absence).where(Absence.day.between(first, last)).order_by(Absence.day)
        )
        people = {p.id: p for p in self.db.scalars(select(Person))}
        items = [self._out(row, people.get(row.person_id)) for row in rows]
        items.sort(key=lambda a: (a.day, a.full_name))
        return items

    @staticmethod
    def _out(row: Absence, person: Person | None) -> AbsenceOut:
        return AbsenceOut(
            id=row.id,
            person_id=row.person_id,
            full_name=person.full_name if person else "",
            subteam=person.subteam if person else None,
            day=row.day,
            reason=row.reason,
            created_at=row.created_at or utcnow(),
        )
