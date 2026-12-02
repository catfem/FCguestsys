"""ORM models: people, their face samples, and access events."""

from __future__ import annotations

import enum
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    """Naive UTC timestamp (SQLite does not keep tz info, so we store naive UTC everywhere)."""
    return datetime.now(UTC).replace(tzinfo=None)


class PersonType(enum.StrEnum):
    USER = "user"
    GUEST = "guest"


class Role(enum.StrEnum):
    """What someone is to the team. Members are students or mentors; guests have a visit type."""

    STUDENT = "student"
    MENTOR = "mentor"  # teachers, coaches and industry mentors: the adults on site
    VISITING_TEAM = "visiting_team"
    SPONSOR = "sponsor"
    PARENT = "parent"
    ALUMNI = "alumni"
    VISITOR = "visitor"


MEMBER_ROLES = frozenset({Role.STUDENT, Role.MENTOR})
GUEST_ROLES = frozenset(set(Role) - MEMBER_ROLES)


class Subteam(enum.StrEnum):
    MARKETING = "marketing"  # 行銷組
    ENGINEERING = "engineering"  # 工程組
    PROGRAMMING = "programming"  # 電控組 (programming & electrical)


class Clearance(enum.StrEnum):
    """Machines a member has been trained and signed off on."""

    LASER_CUTTER = "laser_cutter"
    CNC = "cnc"
    LARGE_MACHINES = "large_machines"


class PersonStatus(enum.StrEnum):
    ACTIVE = "active"
    PENDING = "pending"
    DISABLED = "disabled"


class Direction(enum.StrEnum):
    IN = "in"
    OUT = "out"


class Person(Base):
    __tablename__ = "people"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_type: Mapped[PersonType] = mapped_column(Enum(PersonType, native_enum=False), index=True)
    status: Mapped[PersonStatus] = mapped_column(
        Enum(PersonStatus, native_enum=False), default=PersonStatus.ACTIVE, index=True
    )
    full_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[Role | None] = mapped_column(Enum(Role, native_enum=False, length=20), index=True)
    subteam: Mapped[Subteam | None] = mapped_column(Enum(Subteam, native_enum=False, length=20))
    clearances: Mapped[list[str] | None] = mapped_column(JSON)
    member_id: Mapped[str | None] = mapped_column(String(40), unique=True, index=True)
    job_title: Mapped[str | None] = mapped_column(String(120))
    department: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    # Guest-only details
    host_name: Mapped[str | None] = mapped_column(String(120))
    visit_purpose: Mapped[str | None] = mapped_column(String(255))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime)

    is_inside: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    samples: Mapped[list[FaceSample]] = relationship(
        back_populates="person", cascade="all, delete-orphan", order_by="FaceSample.id"
    )

    @property
    def sample_count(self) -> int:
        return len(self.samples)

    @property
    def photo_sample_id(self) -> int | None:
        """The sample used as the person's avatar in the admin panel."""
        return self.samples[0].id if self.samples else None

    @property
    def is_mentor(self) -> bool:
        return self.person_type == PersonType.USER and self.role == Role.MENTOR

    def is_expired(self, now: datetime | None = None) -> bool:
        return self.valid_until is not None and self.valid_until < (now or utcnow())


class FaceSample(Base):
    __tablename__ = "face_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    embedding: Mapped[bytes] = mapped_column(LargeBinary)
    thumbnail: Mapped[bytes] = mapped_column(LargeBinary)
    detection_score: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    person: Mapped[Person] = relationship(back_populates="samples")


class AccessEvent(Base):
    __tablename__ = "access_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int | None] = mapped_column(
        ForeignKey("people.id", ondelete="SET NULL"), index=True
    )
    # Snapshots so the log stays readable after a person is deleted.
    person_name: Mapped[str] = mapped_column(String(120))
    person_type: Mapped[PersonType] = mapped_column(Enum(PersonType, native_enum=False))
    direction: Mapped[Direction] = mapped_column(Enum(Direction, native_enum=False))
    granted: Mapped[bool] = mapped_column(Boolean, index=True)
    reason: Mapped[str | None] = mapped_column(String(255))
    # Machine-readable refusal reason ("disabled", "pending", "expired"); lets the UI translate it.
    reason_code: Mapped[str | None] = mapped_column(String(20))
    similarity: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(20), default="kiosk")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
