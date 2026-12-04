"""What the app on a mentor's phone tells them about, checked every few minutes: closing time,
and students' messages no mentor has read yet (mentors and admins).

Past closing time (FC_CLOSING_TIME, midnight by default) the workshop does not close: it stays
open until the last person signs out. The mentors who are still there get a notification
instead. "Still there" means an account whose kiosk profile (Account.person_id) is signed in;
when no such account is in, every mentor and admin is told, so someone knows who is left.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Account, AccountRole, Person, utcnow
from app.schemas import Alerts, ClosingAlert
from app.services.attendance import workshop_day
from app.services.messages import MessageService
from app.services.presence import Presence


class AlertService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def for_account(self, account: Account, now: datetime | None = None) -> Alerts:
        mentor = account.role != AccountRole.VIEWER
        return Alerts(
            closing=self.closing(account, now or utcnow()),
            messages=MessageService(self.db, self.settings).alert() if mentor else None,
        )

    def closing(self, account: Account, now: datetime) -> ClosingAlert | None:
        if not Presence(self.db, self.settings).after_closing(now):
            return None
        inside = list(
            self.db.scalars(
                select(Person).where(Person.is_inside.is_(True)).order_by(Person.full_name)
            )
        )
        if not inside:
            return None
        there = set(
            self.db.scalars(
                select(Account.id).where(
                    Account.is_active.is_(True),
                    Account.person_id.in_([p.id for p in inside]),
                )
            )
        )
        if there and account.id not in there:
            return None  # the mentors still there are told; this one went home
        if not there and account.role == AccountRole.VIEWER:
            return None
        local = now.replace(tzinfo=UTC).astimezone(self.settings.tz)
        return ClosingAlert(
            day=workshop_day(local).isoformat(),
            closing_time=self.settings.closing_time.strftime("%H:%M"),
            you_are_inside=account.id in there,
            others=[p.full_name for p in inside if p.id != account.person_id],
        )
