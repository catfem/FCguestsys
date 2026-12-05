"""Who was in the workshop on which day (the calendar), and the points that earns.

Visits come from the access log (see attendance.visits_from_events) and are split at local
midnight, so a visit past 00:00 counts toward both days. Points are a prototype:

* 10 for each day in the workshop for at least 30 minutes, plus 2 for each full hour that day;
* 5 extra on a scheduled team day;
* -5 each time someone left without signing out (the system signed them out);
* any number a mentor awards or deducts by hand, with a reason.
"""

from __future__ import annotations

import calendar
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    AccessEvent,
    LateNight,
    Person,
    PersonStatus,
    PersonType,
    PointAdjustment,
    TeamDay,
    utcnow,
)
from app.schemas import (
    CalendarDay,
    CalendarDayDetail,
    CalendarMonth,
    DayMember,
    MemberBrief,
    PointAdjustmentOut,
    PointRules,
    PointsReport,
    PointsRow,
)
from app.services.attendance import visits_from_events
from app.services.errors import InvalidInputError, NotFoundError

RULES = PointRules(day=10, hour=2, team_day=5, no_sign_out=-5, min_minutes=30)


@dataclass
class DayRecord:
    seconds: int = 0
    first_in: datetime | None = None
    last_out: datetime | None = None
    still_inside: bool = False
    auto_signed_out: int = 0

    @property
    def counts(self) -> bool:
        """Long enough to earn attendance points."""
        return self.seconds >= RULES.min_minutes * 60


def day_points(record: DayRecord, team_day: bool) -> tuple[int, int, int]:
    """(attendance, team-day bonus, penalties) for one person on one day."""
    attendance = bonus = 0
    if record.counts:
        attendance = RULES.day + RULES.hour * (record.seconds // 3600)
        bonus = RULES.team_day if team_day else 0
    return attendance, bonus, RULES.no_sign_out * record.auto_signed_out


class LocalTime:
    def __init__(self, settings: Settings) -> None:
        self.tz = settings.tz

    def local(self, moment: datetime) -> datetime:
        return moment.replace(tzinfo=UTC).astimezone(self.tz)

    def utc(self, local_day: date, at: time = time(0)) -> datetime:
        return datetime.combine(local_day, at, tzinfo=self.tz).astimezone(UTC).replace(tzinfo=None)


class TeamLedger:
    """Per-person, per-local-day attendance between `start` and `end` (inclusive)."""

    def __init__(
        self,
        db: Session,
        settings: Settings,
        start: date,
        end: date,
        now: datetime,
        person_ids: list[int] | None = None,
    ) -> None:
        self.clock = LocalTime(settings)
        self.start, self.end, self.now = start, end, now
        window_start = self.clock.utc(start)
        window_end = min(self.clock.utc(end + timedelta(days=1)), now)

        stmt = select(Person)
        if person_ids is not None:
            stmt = stmt.where(Person.id.in_(person_ids))
        self.people = {p.id: p for p in db.scalars(stmt)}

        self.records: dict[int, dict[date, DayRecord]] = defaultdict(dict)
        events = db.scalars(
            select(AccessEvent).where(
                AccessEvent.person_id.in_(list(self.people)),
                AccessEvent.granted.is_(True),
                # A day early so visits that began before the window still pair up.
                AccessEvent.created_at >= window_start - timedelta(days=1),
                AccessEvent.created_at <= min(window_end + timedelta(days=1), now),
            )
        )
        by_person: dict[int, list[AccessEvent]] = defaultdict(list)
        for event in events:
            by_person[event.person_id].append(event)
            if (
                event.source == "auto"
                and event.reason_code == "closing"
                and window_start <= event.created_at < window_end
            ):
                day = self.clock.local(event.created_at).date()
                self._record(event.person_id, day).auto_signed_out += 1

        for person_id, person_events in by_person.items():
            inside = self.people[person_id].is_inside
            for visit in visits_from_events(person_events, open_until=now if inside else None):
                start_at, end_at = max(visit.start, window_start), min(visit.end, window_end)
                if end_at <= start_at:
                    continue
                for day, a, b in self._split(start_at, end_at):
                    record = self._record(person_id, day)
                    record.seconds += round((b - a).total_seconds())
                    record.first_in = a if record.first_in is None else min(record.first_in, a)
                    open_now = inside and visit.end >= now and b >= window_end
                    if open_now:
                        record.still_inside = True
                    else:
                        record.last_out = b if record.last_out is None else max(record.last_out, b)

        self.team_days = {
            row.day: row.title
            for row in db.scalars(select(TeamDay).where(TeamDay.day.between(start, end)))
        }
        self.late = {
            (row.person_id, row.night)
            for row in db.scalars(select(LateNight).where(LateNight.night.between(start, end)))
        }

    def _record(self, person_id: int, day: date) -> DayRecord:
        return self.records[person_id].setdefault(day, DayRecord())

    def _split(self, start: datetime, end: datetime):
        """Yield (local day, start, end) pieces of a UTC interval, cut at local midnight."""
        day = self.clock.local(start).date()
        while True:
            day_start, day_end = self.clock.utc(day), self.clock.utc(day + timedelta(days=1))
            a, b = max(start, day_start), min(end, day_end)
            if b > a:
                yield day, a, b
            if day_end >= end:
                return
            day += timedelta(days=1)

    def members(self) -> list[Person]:
        return [p for p in self.people.values() if p.person_type == PersonType.USER]


def _brief(person: Person) -> dict:
    return MemberBrief.model_validate(person).model_dump()


# ------------------------------------------------------------------ calendar
class TeamCalendar:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.clock = LocalTime(settings)

    def today(self, now: datetime) -> date:
        return self.clock.local(now).date()

    def month(self, month: str | None = None, now: datetime | None = None) -> CalendarMonth:
        now = now or utcnow()
        today = self.today(now)
        year, number = _parse_month(month) if month else (today.year, today.month)
        first = date(year, number, 1)
        last = date(year, number, calendar.monthrange(year, number)[1])
        ledger = TeamLedger(self.db, self.settings, first, last, now)
        members = ledger.members()
        late_counts: dict[date, int] = defaultdict(int)
        for _person_id, night in ledger.late:
            late_counts[night] += 1
        classes, absences = _classes_and_absences(self.db, self.settings, first, last)
        class_counts = Counter(o.day for o in classes if not o.skipped)
        absence_counts = Counter(a.day for a in absences)
        days = []
        for offset in range((last - first).days + 1):
            day = first + timedelta(days=offset)
            present = [ledger.records[m.id][day] for m in members if day in ledger.records[m.id]]
            days.append(
                CalendarDay(
                    date=day.isoformat(),
                    present=sum(1 for r in present if r.seconds > 0),
                    seconds=sum(r.seconds for r in present),
                    team_day=ledger.team_days.get(day),
                    late_nights=late_counts.get(day, 0),
                    classes=class_counts.get(day, 0),
                    absences=absence_counts.get(day, 0),
                )
            )
        active = [m for m in members if m.status == PersonStatus.ACTIVE]
        return CalendarMonth(
            month=f"{year:04d}-{number:02d}",
            today=today.isoformat(),
            members=len(active),
            days=days,
        )

    def day(self, day: date, now: datetime | None = None) -> CalendarDayDetail:
        now = now or utcnow()
        today = self.today(now)
        ledger = TeamLedger(self.db, self.settings, day, day, now)
        team_day = ledger.team_days.get(day)
        present, absent = [], []
        day_end = self.clock.utc(day + timedelta(days=1))
        for person in sorted(ledger.members(), key=lambda p: p.full_name):
            record = ledger.records[person.id].get(day)
            if record and record.seconds > 0:
                attendance, bonus, penalties = day_points(record, team_day is not None)
                present.append(
                    DayMember(
                        **_brief(person),
                        first_in=record.first_in,
                        last_out=None if record.still_inside else record.last_out,
                        seconds=record.seconds,
                        points=attendance + bonus + penalties,
                        late_night=(person.id, day) in ledger.late,
                        auto_signed_out=record.auto_signed_out > 0,
                    )
                )
            elif (
                day <= today
                and person.status == PersonStatus.ACTIVE
                and person.created_at < day_end
            ):
                absent.append(MemberBrief.model_validate(person))
        guests = sum(
            1
            for p in ledger.people.values()
            if p.person_type == PersonType.GUEST and ledger.records[p.id].get(day)
        )
        present.sort(key=lambda row: row.first_in or now)
        from app.services.classes import Classes  # classes.py imports this module

        occurrences, absences = _classes_and_absences(self.db, self.settings, day, day)
        return CalendarDayDetail(
            date=day.isoformat(),
            team_day=team_day,
            is_future=day > today,
            present=present,
            absent=absent,
            guests=guests,
            classes=Classes(self.db, self.settings).summaries(occurrences, now),
            absences=absences,
        )

    def set_team_day(self, day: date, title: str) -> None:
        row = self.db.scalar(select(TeamDay).where(TeamDay.day == day))
        if row is None:
            self.db.add(TeamDay(day=day, title=title.strip()))
        else:
            row.title = title.strip()
        self.db.commit()

    def clear_team_day(self, day: date) -> None:
        row = self.db.scalar(select(TeamDay).where(TeamDay.day == day))
        if row is not None:
            self.db.delete(row)
            self.db.commit()


def _classes_and_absences(db: Session, settings: Settings, first: date, last: date):
    from app.services.classes import Absences, Classes  # classes.py imports this module

    return (
        Classes(db, settings).occurrences(first, last),
        Absences(db, settings).between(first, last),
    )


def _parse_month(value: str) -> tuple[int, int]:
    try:
        year, number = (int(part) for part in value.split("-"))
        date(year, number, 1)
    except ValueError:
        raise InvalidInputError("Use a month like 2026-12.", "invalid_month") from None
    return year, number


# -------------------------------------------------------------------- points
class Points:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.clock = LocalTime(settings)

    def period_start(self, period: str, today: date) -> date:
        if period == "week":
            return today - timedelta(days=today.weekday())
        if period == "month":
            return today.replace(day=1)
        return self.settings.season_start_date(today)

    def report(self, period: str = "season", now: datetime | None = None) -> PointsReport:
        now = now or utcnow()
        today = self.clock.local(now).date()
        since = self.period_start(period, today)
        ledger = TeamLedger(self.db, self.settings, since, today, now)
        adjustments = self._adjustments(since, now)
        manual: dict[int, int] = defaultdict(int)
        for row in adjustments:
            manual[row.person_id] += row.points

        rows = []
        for person in ledger.members():
            days = seconds = attendance = bonus = penalties = 0
            for day, record in ledger.records[person.id].items():
                a, b, p = day_points(record, day in ledger.team_days)
                days += record.counts
                seconds += record.seconds
                attendance, bonus, penalties = attendance + a, bonus + b, penalties + p
            total = attendance + bonus + penalties + manual[person.id]
            if person.status == PersonStatus.DISABLED and not total:
                continue
            rows.append(
                dict(
                    **_brief(person),
                    days=days,
                    hours=seconds // 3600,
                    attendance=attendance,
                    team_days=bonus,
                    penalties=penalties,
                    adjustments=manual[person.id],
                    total=total,
                )
            )
        rows.sort(key=lambda r: (-r["total"], r["full_name"]))
        items, previous, rank = [], None, 0
        for position, row in enumerate(rows, start=1):
            if row["total"] != previous:  # equal totals share a rank: 1, 2, 2, 4
                rank, previous = position, row["total"]
            items.append(PointsRow(rank=rank, **row))
        return PointsReport(
            period=period,
            since=since.isoformat(),
            rules=RULES,
            items=items,
            adjustments=[self._adjustment_out(a) for a in adjustments[:100]],
        )

    def season_total(self, person: Person, now: datetime | None = None) -> int:
        now = now or utcnow()
        today = self.clock.local(now).date()
        since = self.settings.season_start_date(today)
        ledger = TeamLedger(self.db, self.settings, since, today, now, person_ids=[person.id])
        total = sum(
            sum(day_points(record, day in ledger.team_days))
            for day, record in ledger.records[person.id].items()
        )
        return total + sum(a.points for a in self._adjustments(since, now, person.id))

    # ------------------------------------------------------------- adjustments
    def adjust(
        self, person_id: int, points: int, reason: str, awarded_by: str | None
    ) -> PointAdjustmentOut:
        person = self.db.get(Person, person_id)
        if person is None:
            raise NotFoundError("Person not found", "person_not_found")
        row = PointAdjustment(
            person_id=person.id, points=points, reason=reason.strip(), awarded_by=awarded_by
        )
        self.db.add(row)
        self.db.commit()
        return self._adjustment_out(row)

    def delete_adjustment(self, adjustment_id: int) -> None:
        row = self.db.get(PointAdjustment, adjustment_id)
        if row is None:
            raise NotFoundError("Adjustment not found", "adjustment_not_found")
        self.db.delete(row)
        self.db.commit()

    def _adjustments(
        self, since: date, now: datetime, person_id: int | None = None
    ) -> list[PointAdjustment]:
        stmt = (
            select(PointAdjustment)
            .where(PointAdjustment.created_at >= self.clock.utc(since))
            .where(PointAdjustment.created_at <= now)
            .order_by(PointAdjustment.created_at.desc())
        )
        if person_id is not None:
            stmt = stmt.where(PointAdjustment.person_id == person_id)
        return list(self.db.scalars(stmt))

    @staticmethod
    def _adjustment_out(row: PointAdjustment) -> PointAdjustmentOut:
        return PointAdjustmentOut(
            id=row.id,
            person_id=row.person_id,
            person_name=row.person.full_name if row.person else "",
            points=row.points,
            reason=row.reason,
            awarded_by=row.awarded_by,
            created_at=row.created_at,
        )
