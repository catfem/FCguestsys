"""Team rules: who counts as what, and who is in the workshop right now."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    GUEST_ROLES,
    MEMBER_ROLES,
    Person,
    PersonType,
    Role,
    Subteam,
    utcnow,
)
from app.schemas import SiteStatus
from app.services.attendance import past_closing
from app.services.errors import InvalidInputError

DEFAULT_ROLE = {PersonType.USER: Role.STUDENT, PersonType.GUEST: Role.VISITOR}


def resolve_role(person_type: PersonType, role: Role | None) -> Role:
    """The role to store: the given one if it fits the type, else a clear error."""
    if role is None:
        return DEFAULT_ROLE[person_type]
    allowed = MEMBER_ROLES if person_type == PersonType.USER else GUEST_ROLES
    if role not in allowed:
        kind = "team member" if person_type == PersonType.USER else "guest"
        raise InvalidInputError(f"'{role}' is not a {kind} role.", "role_mismatch", role=role)
    return role


def member_only(person_type: PersonType, subteam: Subteam | None) -> Subteam | None:
    """Subteams only apply to team members."""
    return subteam if person_type == PersonType.USER else None


def site_status(db: Session, settings: Settings, now: datetime | None = None) -> SiteStatus:
    rows = db.execute(
        select(Person.person_type, Person.role, func.count(Person.id))
        .where(Person.is_inside.is_(True))
        .group_by(Person.person_type, Person.role)
    ).all()
    students = mentors = guests = 0
    for person_type, role, count in rows:
        if person_type == PersonType.GUEST:
            guests += count
        elif role == Role.MENTOR:
            mentors += count
        else:
            students += count

    # The workshop does not close while anyone is in: past closing time (and through the night,
    # until 06:00) it stays open until the last person signs out.
    local_time = (now or utcnow()).replace(tzinfo=UTC).astimezone(settings.tz).time()
    late = past_closing(local_time, settings.closing_time)
    return SiteStatus(
        students_inside=students,
        mentors_inside=mentors,
        guests_inside=guests,
        open=not late or students + mentors + guests > 0,
        past_closing=late,
        closes_at=settings.closing_time.strftime("%H:%M"),
    )
