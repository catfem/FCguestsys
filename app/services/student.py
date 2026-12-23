"""A student's own records, for the app on their phone: hours, visits, points, their calendar
with classes, and the home screen. Only ever their own, never anyone else's."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import AccessEvent, Person, utcnow
from app.schemas import (
    MessageOut,
    Passage,
    StudentCalendar,
    StudentCalendarDay,
    StudentClasses,
    StudentHome,
    StudentHours,
    StudentHoursBrief,
    StudentMe,
    StudentPoints,
    StudentPointsDay,
    StudentVisit,
    StudentVisits,
    WeekHours,
)
from app.services.announcements import Announcements
from app.services.attendance import paired_events
from app.services.classes import Absences, Classes
from app.services.ledger import RULES, LocalTime, Points, TeamLedger, _parse_month, day_points
from app.services.member_cards import MemberCards
from app.services.messages import MessageService
from app.services.team import site_status

VISITS_PAGE = 30
UPCOMING = timedelta(days=28)


class StudentRecords:
    def __init__(self, db: Session, settings: Settings, person: Person) -> None:
        self.db = db
        self.settings = settings
        self.person = person
        self.clock = LocalTime(settings)

    def _today(self, now: datetime) -> date:
        return self.clock.local(now).date()

    def _season(self, now: datetime) -> tuple[date, date]:
        today = self._today(now)
        return self.settings.season_start_date(today), today

    def _ledger(self, first: date, last: date, now: datetime) -> TeamLedger:
        return TeamLedger(self.db, self.settings, first, last, now, person_ids=[self.person.id])

    # --------------------------------------------------------------- me
    def me(self) -> StudentMe:
        unread, latest = MessageService(self.db, self.settings).student_state(self.person)
        news = Announcements(self.db, self.settings).for_student(self.person, limit=1)
        return StudentMe.model_validate(self.person).model_copy(
            update={
                "unread_messages": unread,
                "latest_reply": MessageOut.model_validate(latest) if latest else None,
                "latest_announcement": news[0] if news else None,
                "last_passage": self.last_passage(),
            }
        )

    def last_passage(self) -> Passage | None:
        event = self.db.scalar(
            select(AccessEvent)
            .where(AccessEvent.person_id == self.person.id, AccessEvent.granted.is_(True))
            .order_by(AccessEvent.created_at.desc(), AccessEvent.id.desc())
            .limit(1)
        )
        if event is None:
            return None
        return Passage(
            id=event.id,
            direction=event.direction,
            at=event.created_at,
            camera=event.camera,
            auto=event.source == "auto",
            by_mentor=event.source == "admin",
        )

    # ------------------------------------------------------------- hours
    def hours(self, now: datetime | None = None) -> StudentHours:
        now = now or utcnow()
        first, today = self._season(now)
        records = self._ledger(first, today, now).records[self.person.id]
        monday = today - timedelta(days=today.weekday())
        weeks: dict[date, int] = defaultdict(int)
        week = first - timedelta(days=first.weekday())
        while week <= monday:  # every week of the season, empty ones too
            weeks[week] = 0
            week += timedelta(days=7)
        for day, record in records.items():
            weeks[day - timedelta(days=day.weekday())] += record.seconds
        return StudentHours(
            today=records[today].seconds if today in records else 0,
            week=sum(r.seconds for d, r in records.items() if d >= monday),
            season=sum(r.seconds for r in records.values()),
            days=sum(1 for r in records.values() if r.seconds > 0),
            season_start=first,
            weeks=[WeekHours(week=w, seconds=s) for w, s in sorted(weeks.items())],
        )

    # ------------------------------------------------------------ visits
    def visits(self, before: datetime | None = None, now: datetime | None = None) -> StudentVisits:
        """This season's visits, newest first, a page at a time."""
        now = now or utcnow()
        first, _ = self._season(now)
        since = self.clock.utc(first)
        events = self.db.scalars(
            select(AccessEvent).where(
                AccessEvent.person_id == self.person.id,
                AccessEvent.granted.is_(True),
                AccessEvent.created_at >= since,
            )
        )
        items = []
        for entry, leaving in reversed(paired_events(events)):
            if before is not None and entry.created_at >= before:
                continue
            open_now = leaving is None
            if open_now and not self.person.is_inside:
                continue  # a stray entry: no visit to show
            end = now if open_now else leaving.created_at
            items.append(
                StudentVisit(
                    day=self.clock.local(entry.created_at).date(),
                    start=entry.created_at,
                    end=None if open_now else leaving.created_at,
                    seconds=max(0, round((end - entry.created_at).total_seconds())),
                    camera_in=entry.camera,
                    camera_out=None if open_now else leaving.camera,
                    auto_signed_out=not open_now and leaving.source == "auto",
                    signed_out_by_mentor=not open_now and leaving.source == "admin",
                )
            )
            if len(items) > VISITS_PAGE:
                break
        return StudentVisits(items=items[:VISITS_PAGE], more=len(items) > VISITS_PAGE)

    # ------------------------------------------------------------ points
    def points(self, now: datetime | None = None) -> StudentPoints:
        now = now or utcnow()
        first, today = self._season(now)
        ledger = self._ledger(first, today, now)
        days = []
        for day, record in sorted(ledger.records[self.person.id].items(), reverse=True):
            attendance, bonus, penalty = day_points(record, day in ledger.team_days)
            if record.seconds or penalty:
                days.append(
                    StudentPointsDay(
                        day=day,
                        seconds=record.seconds,
                        attendance=attendance,
                        team_day=bonus,
                        penalty=penalty,
                        total=attendance + bonus + penalty,
                    )
                )
        service = Points(self.db, self.settings)
        awards = [
            service._adjustment_out(row) for row in service._adjustments(first, now, self.person.id)
        ]
        attendance = sum(d.attendance for d in days)
        bonus = sum(d.team_day for d in days)
        penalties = sum(d.penalty for d in days)
        adjustments = sum(a.points for a in awards)
        return StudentPoints(
            since=first,
            total=attendance + bonus + penalties + adjustments,
            attendance=attendance,
            team_days=bonus,
            penalties=penalties,
            adjustments=adjustments,
            rules=RULES,
            days=days,
            awards=awards,
        )

    # ---------------------------------------------------------- calendar
    def calendar(self, month: str | None = None, now: datetime | None = None) -> StudentCalendar:
        now = now or utcnow()
        today = self._today(now)
        year, number = _parse_month(month) if month else (today.year, today.month)
        first = date(year, number, 1)
        last = date(year, number, calendar.monthrange(year, number)[1])
        ledger = self._ledger(first, last, now)
        records = ledger.records[self.person.id]
        classes = defaultdict(list)
        for item in Classes(self.db, self.settings).for_student(self.person, first, last, now):
            classes[item.day].append(item)
        absences = {
            a.day: a for a in Absences(self.db, self.settings).for_person(self.person, first, last)
        }
        days = []
        for offset in range((last - first).days + 1):
            day = first + timedelta(days=offset)
            days.append(
                StudentCalendarDay(
                    date=day,
                    team_day=ledger.team_days.get(day),
                    seconds=records[day].seconds if day in records else 0,
                    classes=classes.get(day, []),
                    absence=absences.get(day),
                )
            )
        return StudentCalendar(month=f"{year:04d}-{number:02d}", today=today, days=days)

    def classes(self, now: datetime | None = None) -> StudentClasses:
        now = now or utcnow()
        first, today = self._season(now)
        items = Classes(self.db, self.settings).for_student(
            self.person, first, today + UPCOMING, now
        )
        past = [c for c in items if c.end <= now and not c.skipped]
        upcoming = [c for c in items if c.end > now]
        return StudentClasses(
            upcoming=upcoming,
            past=list(reversed(past)),
            came=sum(c.status == "came" for c in past),
            missed=sum(c.status == "missed" for c in past),
            excused=sum(c.status == "excused" for c in past),
            late=sum(c.late for c in past),
        )

    # -------------------------------------------------------------- home
    def home(self, now: datetime | None = None) -> StudentHome:
        now = now or utcnow()
        today = self._today(now)
        hours = self.hours(now)
        upcoming = Classes(self.db, self.settings).for_student(
            self.person, today, today + UPCOMING, now
        )
        return StudentHome(
            me=self.me(),
            timezone=self.settings.timezone,
            workshop=site_status(self.db, self.settings, now),
            hours=StudentHoursBrief(today=hours.today, week=hours.week, season=hours.season),
            points=Points(self.db, self.settings).season_total(self.person, now),
            next_classes=[c for c in upcoming if c.end > now][:3],
            announcements=Announcements(self.db, self.settings).for_student(self.person, 3),
            absences=Absences(self.db, self.settings).for_person(self.person, first=today),
            member_card=MemberCards(self.db).for_app(self.person),
        )
