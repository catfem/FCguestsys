"""Who is in the workshop right now, who is not, and who stayed past midnight.

A "late night" is anyone still signed in between 00:00 and 06:00 local time (FC_TIMEZONE,
Asia/Taipei = GMT+8). The watcher in main.py notes it once per person per night, so the admin
panel can show the history even after they sign out.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import LateNight, Person, PersonStatus, PersonType, UnknownFace, utcnow
from app.schemas import InsideEntry, LateNightOut, MemberBrief, PresenceReport, UnknownFaceOut
from app.services.attendance import Attendance

NIGHT_STARTS = time(0, 0)
NIGHT_ENDS = time(6, 0)
LATE_NIGHT_HISTORY_DAYS = 30


class Presence:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.attendance = Attendance(db, settings)

    def _local(self, moment: datetime) -> datetime:
        return moment.replace(tzinfo=UTC).astimezone(self.settings.tz)

    def _utc(self, local_day: date, at: time = time(0)) -> datetime:
        aware = datetime.combine(local_day, at, tzinfo=self.settings.tz)
        return aware.astimezone(UTC).replace(tzinfo=None)

    def is_night(self, now: datetime) -> bool:
        return NIGHT_STARTS <= self._local(now).time() < NIGHT_ENDS

    def after_closing(self, now: datetime) -> bool:
        return self.is_night(now) or self._local(now).time() >= self.settings.closing_time

    def night_of(self, now: datetime) -> date:
        """The evening a night belongs to: 00:40 on 3 Dec is the night of 2 Dec."""
        return self._local(now).date() - timedelta(days=1)

    # ------------------------------------------------------------ late nights
    def note_late_nights(self, now: datetime | None = None) -> list[str]:
        """Record everyone signed in after midnight (once per night). Returns new names."""
        now = now or utcnow()
        if not self.is_night(now):
            return []
        night = self.night_of(now)
        inside = list(self.db.scalars(select(Person).where(Person.is_inside.is_(True))))
        if not inside:
            return []
        noted = set(
            self.db.scalars(
                select(LateNight.person_id).where(
                    LateNight.night == night, LateNight.person_id.in_([p.id for p in inside])
                )
            )
        )
        entries = self.attendance.last_entries([p.id for p in inside])
        names = []
        for person in inside:
            if person.id in noted:
                continue
            self.db.add(
                LateNight(
                    person_id=person.id,
                    person_name=person.full_name,
                    night=night,
                    entered_at=entries.get(person.id),
                    noted_at=now,
                )
            )
            names.append(person.full_name)
        if names:
            self.db.commit()
        return names

    def late_nights(self, since: date) -> list[LateNight]:
        return list(
            self.db.scalars(
                select(LateNight)
                .where(LateNight.night >= since)
                .order_by(LateNight.night.desc(), LateNight.noted_at.desc())
            )
        )

    # ----------------------------------------------------------------- report
    def report(self, now: datetime | None = None) -> PresenceReport:
        now = now or utcnow()
        today = self._local(now).date()
        is_night = self.is_night(now)
        after_closing = self.after_closing(now)

        people = list(self.db.scalars(select(Person).order_by(Person.full_name)))
        inside = [p for p in people if p.is_inside]
        entries = self.attendance.last_entries([p.id for p in inside])
        inside_rows = sorted(
            (
                InsideEntry(
                    **MemberBrief.model_validate(p).model_dump(),
                    since=entries.get(p.id),
                    after_closing=after_closing,
                    late_night=is_night,
                )
                for p in inside
            ),
            key=lambda row: row.since or now,
        )
        members_out = sorted(
            (
                MemberBrief.model_validate(p)
                for p in people
                if p.person_type == PersonType.USER
                and p.status == PersonStatus.ACTIVE
                and not p.is_inside
            ),
            key=lambda row: (row.last_seen_at is None, -(row.last_seen_at or now).timestamp()),
        )
        seen_today = self.db.scalars(
            select(UnknownFace)
            .where(UnknownFace.last_seen_at >= self._utc(today))
            .order_by(UnknownFace.last_seen_at.desc())
        )
        history = self.late_nights(today - timedelta(days=LATE_NIGHT_HISTORY_DAYS))
        return PresenceReport(
            now=now,
            timezone=self.settings.timezone,
            closing_time=self.settings.closing_time.strftime("%H:%M"),
            is_night=is_night,
            after_closing=after_closing,
            inside=inside_rows,
            members_out=members_out,
            unregistered_today=[UnknownFaceOut.model_validate(u) for u in seen_today],
            late_nights=[
                LateNightOut(
                    id=row.id,
                    person_id=row.person_id,
                    person_name=row.person_name,
                    night=row.night.isoformat(),
                    entered_at=row.entered_at,
                    noted_at=row.noted_at,
                )
                for row in history
            ],
        )
