"""Workshop attendance: hours from entry/exit events, and signing out late leavers.

Times in the database are naive UTC. "Today", "this week" (from Monday) and "this season"
are measured in the workshop's local time zone (FC_TIMEZONE).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import AccessEvent, Direction, Person, PersonType, utcnow
from app.schemas import HoursReport, HoursSummary, MemberHours

# Signed in between these local times is a late night (see services.presence).
NIGHT_STARTS = time(0, 0)
NIGHT_ENDS = time(6, 0)


def _minutes_into_day(at: time) -> int:
    """Minutes since 06:00: a workshop day runs from 06:00 to 06:00 the next morning."""
    return (at.hour * 60 + at.minute - NIGHT_ENDS.hour * 60) % (24 * 60)


def workshop_day(local: datetime) -> date:
    """The day a local moment belongs to: 01:30 on 3 Dec is still the workshop day of 2 Dec."""
    return (local - timedelta(hours=NIGHT_ENDS.hour, minutes=NIGHT_ENDS.minute)).date()


def past_closing(local: time, closing: time) -> bool:
    """Whether `local` is past closing time, in a day that runs from 06:00 to 06:00: a closing
    time of 00:00 (or 01:00) is in the small hours after the day it closes."""
    return _minutes_into_day(local) >= _minutes_into_day(closing)


@dataclass(frozen=True)
class Visit:
    start: datetime  # naive UTC
    end: datetime  # naive UTC

    def overlap(self, start: datetime, end: datetime) -> float:
        """Seconds of this visit that fall between start and end."""
        return max(0.0, (min(self.end, end) - max(self.start, start)).total_seconds())


def paired_events(
    events: Iterable[AccessEvent],
) -> list[tuple[AccessEvent, AccessEvent | None]]:
    """Each entry with the exit that ended it, oldest first; the last entry may have none.

    A second entry while already inside is ignored (someone scanned twice); an exit without an
    entry is ignored too (the entry happened before the events we were given).
    """
    pairs: list[tuple[AccessEvent, AccessEvent | None]] = []
    entry: AccessEvent | None = None
    for event in sorted(events, key=lambda e: (e.created_at, e.id or 0)):
        if not event.granted:
            continue
        if event.direction == Direction.IN and entry is None:
            entry = event
        elif event.direction == Direction.OUT and entry is not None:
            pairs.append((entry, event))
            entry = None
    if entry is not None:
        pairs.append((entry, None))
    return pairs


def visits_from_events(events: Iterable[AccessEvent], open_until: datetime | None) -> list[Visit]:
    """Pair entries with exits (see paired_events). A final entry without an exit lasts until
    `open_until` (pass ``None`` when the person is not inside, so a stray entry adds nothing).
    """
    visits: list[Visit] = []
    for entry, leaving in paired_events(events):
        if leaving is not None:
            visits.append(Visit(entry.created_at, leaving.created_at))
        elif open_until is not None and open_until > entry.created_at:
            visits.append(Visit(entry.created_at, open_until))
    return visits


class Attendance:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    # ------------------------------------------------------------- windows
    def _local(self, moment: datetime) -> datetime:
        return moment.replace(tzinfo=UTC).astimezone(self.settings.tz)

    def _to_utc(self, local_day: date, at: time = time(0)) -> datetime:
        aware = datetime.combine(local_day, at, tzinfo=self.settings.tz)
        return aware.astimezone(UTC).replace(tzinfo=None)

    def windows(self, now: datetime) -> dict[str, tuple[datetime, datetime]]:
        today = self._local(now).date()
        week_start = today - timedelta(days=today.weekday())
        season_start = self.settings.season_start_date(today)
        return {
            "today": (self._to_utc(today), now),
            "week": (self._to_utc(week_start), now),
            "season": (self._to_utc(season_start), now),
        }

    # ------------------------------------------------------------- queries
    def _events_since(self, since: datetime, person_ids: list[int] | None = None):
        # Start a day early so a visit that began before the window still pairs up.
        stmt = select(AccessEvent).where(
            AccessEvent.created_at >= since - timedelta(days=1),
            AccessEvent.person_id.is_not(None),
            AccessEvent.granted.is_(True),
        )
        if person_ids is not None:
            stmt = stmt.where(AccessEvent.person_id.in_(person_ids))
        grouped: dict[int, list[AccessEvent]] = defaultdict(list)
        for event in self.db.scalars(stmt):
            grouped[event.person_id].append(event)
        return grouped

    def _totals(self, visits: list[Visit], windows) -> dict[str, int]:
        return {
            name: round(sum(v.overlap(a, b) for v in visits)) for name, (a, b) in windows.items()
        }

    def summary(self, person: Person, now: datetime | None = None) -> HoursSummary:
        now = now or utcnow()
        windows = self.windows(now)
        events = self._events_since(windows["season"][0], [person.id]).get(person.id, [])
        visits = visits_from_events(events, open_until=now if person.is_inside else None)
        return HoursSummary(**self._totals(visits, windows))

    def report(self, now: datetime | None = None) -> HoursReport:
        now = now or utcnow()
        windows = self.windows(now)
        season_from = windows["season"][0]
        members = self.db.scalars(
            select(Person).where(Person.person_type == PersonType.USER).order_by(Person.full_name)
        ).all()
        events = self._events_since(season_from, [m.id for m in members])
        items = []
        for member in members:
            visits = visits_from_events(
                events.get(member.id, []), open_until=now if member.is_inside else None
            )
            totals = self._totals(visits, windows)
            days = {
                self._local(day).date()
                for visit in visits
                if visit.end > season_from
                for day in (max(visit.start, season_from), visit.end)
            }
            items.append(
                MemberHours(
                    id=member.id,
                    full_name=member.full_name,
                    member_id=member.member_id,
                    role=member.role,
                    subteam=member.subteam,
                    photo_sample_id=member.photo_sample_id,
                    is_inside=member.is_inside,
                    last_seen_at=member.last_seen_at,
                    days=len(days),
                    **totals,
                )
            )
        items.sort(key=lambda row: (-row.season, row.full_name))
        today = self._local(now).date()
        return HoursReport(
            season_start=self.settings.season_start_date(today).isoformat(),
            week_start=(today - timedelta(days=today.weekday())).isoformat(),
            timezone=self.settings.timezone,
            items=items,
        )

    def team_week_total(self, now: datetime | None = None) -> int:
        return sum(row.week for row in self.report(now).items)

    # ------------------------------------------------------------ closing
    def sign_out_deadline(self, entered: datetime) -> datetime:
        """When someone who entered at `entered` (UTC) and never signed out is taken to have
        left: closing time that day, or midnight if they came in after closing. Coming in
        after midnight (00:00-06:00) is part of that late night: nothing after the entry is
        counted."""
        local = self._local(entered)
        if NIGHT_STARTS <= local.time() < NIGHT_ENDS:
            return entered
        closing = self.closing_on(local.date())
        if local >= closing:  # came in after closing (e.g. a late build night): end of that day
            closing = datetime.combine(
                local.date() + timedelta(days=1), time(0), tzinfo=self.settings.tz
            )
        return closing.astimezone(UTC).replace(tzinfo=None)

    def closing_on(self, day: date) -> datetime:
        """Closing time (local, aware) of the workshop day `day`. A closing time before 06:00,
        such as 00:00, falls in the small hours after it: midnight closes the day that began."""
        at = self.settings.closing_time
        if at < NIGHT_ENDS:
            day += timedelta(days=1)
        return datetime.combine(day, at, tzinfo=self.settings.tz)

    def auto_sign_out_at(self, entered: datetime) -> datetime:
        """When that sign-out actually happens: the first FC_AUTO_SIGN_OUT_TIME after the
        deadline (06:00 the next morning by default), so a late stay is visible first."""
        deadline = self._local(self.sign_out_deadline(entered))
        due = datetime.combine(
            deadline.date(), self.settings.auto_sign_out_time, tzinfo=self.settings.tz
        )
        if due <= deadline:
            due += timedelta(days=1)
        return due.astimezone(UTC).replace(tzinfo=None)

    def last_entries(self, person_ids: list[int]) -> dict[int, datetime]:
        """Each person's latest granted entry (UTC)."""
        if not person_ids:
            return {}
        rows = self.db.execute(
            select(AccessEvent.person_id, func.max(AccessEvent.created_at))
            .where(
                AccessEvent.person_id.in_(person_ids),
                AccessEvent.direction == Direction.IN,
                AccessEvent.granted.is_(True),
            )
            .group_by(AccessEvent.person_id)
        )
        return {person_id: entered for person_id, entered in rows}

    def sign_out_everyone(self, now: datetime | None = None) -> int:
        """Record an exit now for everyone inside (an admin closing the workshop early)."""
        now = now or utcnow()
        people = self.db.scalars(select(Person).where(Person.is_inside.is_(True))).all()
        for person in people:
            self.db.add(
                AccessEvent(
                    person_id=person.id,
                    person_name=person.full_name,
                    person_type=person.person_type,
                    direction=Direction.OUT,
                    granted=True,
                    reason="Signed out by an administrator.",
                    reason_code="admin_sign_out",
                    source="admin",
                    created_at=now,
                )
            )
            person.is_inside = False
        self.db.commit()
        return len(people)

    def auto_sign_out(self, now: datetime | None = None) -> list[str]:
        """Sign out everyone who never signed out, once their auto sign-out time has come.

        The exit is recorded at the deadline (closing time), not now, so a forgotten sign-out
        does not add a night of hours. Returns their names.
        """
        if not self.settings.auto_sign_out:
            return []
        now = now or utcnow()
        signed_out = []
        inside = list(self.db.scalars(select(Person).where(Person.is_inside.is_(True))))
        entries = self.last_entries([p.id for p in inside])
        for person in inside:
            entered = entries.get(person.id) or person.last_seen_at or now
            if now < self.auto_sign_out_at(entered):
                continue
            deadline = self.sign_out_deadline(entered)
            closing = self.settings.closing_time.strftime("%H:%M")
            self.db.add(
                AccessEvent(
                    person_id=person.id,
                    person_name=person.full_name,
                    person_type=person.person_type,
                    direction=Direction.OUT,
                    granted=True,
                    reason=f"Never signed out; counted until closing time ({closing}).",
                    reason_code="closing",
                    source="auto",
                    created_at=deadline,
                )
            )
            person.is_inside = False
            signed_out.append(person.full_name)
        if signed_out:
            self.db.commit()
        return signed_out
