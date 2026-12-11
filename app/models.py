"""ORM models: people, face samples, access events, unregistered faces, team days, points,
classes, absences, announcements and member cards."""

from __future__ import annotations

import enum
from datetime import UTC, date, datetime, time

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    Time,
    UniqueConstraint,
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

    # Their member card on the team website (m/?u=<card_id>), set by an admin, and whether the
    # card may show if they are in the workshop (they choose, on the website; off by default).
    card_id: Mapped[str | None] = mapped_column(String(32))
    card_status: Mapped[bool | None] = mapped_column(Boolean)

    samples: Mapped[list[FaceSample]] = relationship(
        back_populates="person", cascade="all, delete-orphan", order_by="FaceSample.id"
    )

    @property
    def sample_count(self) -> int:
        return len(self.samples)

    @property
    def photo_sample_id(self) -> int | None:
        """The sample used as the person's avatar: their first registered photo, if any."""
        registered = [sample for sample in self.samples if sample.source is None]
        return (registered or self.samples)[0].id if self.samples else None

    @property
    def is_mentor(self) -> bool:
        return self.person_type == PersonType.USER and self.role == Role.MENTOR

    def is_expired(self, now: datetime | None = None) -> bool:
        return self.valid_until is not None and self.valid_until < (now or utcnow())


class FaceSample(Base):
    __tablename__ = "face_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    # The embeddings and the photo load only when read: listing people, counting their photos
    # and choosing a portrait need neither, and the kiosk can learn a hundred photos of everyone.
    # PeopleService.reload_index loads every face's embeddings at once (undefer_group).
    embedding: Mapped[bytes] = mapped_column(LargeBinary, deferred=True, deferred_group="vectors")
    thumbnail: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    detection_score: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # "kiosk": learned from the kiosk camera (see services/learning.py). None: a photo someone
    # registered (taken at the kiosk or in the admin panel, uploaded, or a saved face assigned).
    source: Mapped[str | None] = mapped_column(String(20))
    # `embedding` is SFace's. The other recognition models' (FC_FACE_MODELS) follow here, named
    # in `extra_models` ("mobilefacenet"); see FaceService.columns.
    extra_embeddings: Mapped[bytes | None] = mapped_column(
        LargeBinary, deferred=True, deferred_group="vectors"
    )
    extra_models: Mapped[str | None] = mapped_column(String(80))
    # A learned sample: the sign-in it was learned from (AccessEvent.id), so marking that sign-in
    # as the wrong person also forgets the face learned from it.
    access_event_id: Mapped[int | None] = mapped_column(Integer, index=True)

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
    # The kiosk camera that saw them ("Front door"), when a kiosk names its cameras.
    camera: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    # Who came second when the kiosk named someone, and how close (a close call when near
    # `similarity`). The id is not a foreign key: the log keeps it after a person is deleted.
    runner_up_id: Mapped[int | None] = mapped_column(Integer)
    runner_up_name: Mapped[str | None] = mapped_column(String(120))
    runner_up_similarity: Mapped[float | None] = mapped_column(Float)
    # An admin said the kiosk named the wrong person ("not him/her"): who it named. The event is
    # then refused (reason_code "wrong_person"), so it counts for nobody's hours, and belongs to
    # the unregistered face it became, if its photo was still kept.
    mistaken_id: Mapped[int | None] = mapped_column(Integer)
    mistaken_name: Mapped[str | None] = mapped_column(String(120))
    corrected_by: Mapped[str | None] = mapped_column(String(120))
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime)


class AccessPhoto(Base):
    """The face the kiosk saw for a sign-in or sign-out, so admins can check the name it gave.

    Kept FC_ACCESS_PHOTO_DAYS (30), then deleted; deleted with the event, and when the person
    is deleted. The embedding is kept so a wrong name can be turned into an unregistered face.
    """

    __tablename__ = "access_photos"

    event_id: Mapped[int] = mapped_column(
        ForeignKey("access_events.id", ondelete="CASCADE"), primary_key=True
    )
    thumbnail: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    embedding: Mapped[bytes] = mapped_column(LargeBinary, deferred=True, deferred_group="vectors")
    extra_embeddings: Mapped[bytes | None] = mapped_column(
        LargeBinary, deferred=True, deferred_group="vectors"
    )
    extra_models: Mapped[str | None] = mapped_column(String(80))
    detection_score: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class UnknownFace(Base):
    """A face the kiosk did not recognise, saved when it asked "guest or team member?".

    One row per face: later sightings of the same face update it instead of adding another.
    Registering from it turns its samples into the new person's; unregistered rows are deleted
    after FC_UNKNOWN_RETENTION_DAYS.
    """

    __tablename__ = "unknown_faces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Unguessable handle for the public kiosk; admins use the id.
    token: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    sightings: Mapped[int] = mapped_column(Integer, default=1)

    samples: Mapped[list[UnknownSample]] = relationship(
        back_populates="face", cascade="all, delete-orphan", order_by="UnknownSample.id"
    )

    @property
    def sample_count(self) -> int:
        return len(self.samples)


class UnknownSample(Base):
    __tablename__ = "unknown_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    unknown_face_id: Mapped[int] = mapped_column(
        ForeignKey("unknown_faces.id", ondelete="CASCADE"), index=True
    )
    embedding: Mapped[bytes] = mapped_column(LargeBinary)
    thumbnail: Mapped[bytes] = mapped_column(LargeBinary)
    detection_score: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    extra_embeddings: Mapped[bytes | None] = mapped_column(LargeBinary)  # as in FaceSample
    extra_models: Mapped[str | None] = mapped_column(String(80))

    face: Mapped[UnknownFace] = relationship(back_populates="samples")


class TeamDay(Base):
    """A day the team is expected in the workshop (build day, meeting). Local date."""

    __tablename__ = "team_days"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date, unique=True, index=True)
    title: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PointAdjustment(Base):
    """Points a mentor awards or deducts by hand, on top of the automatic attendance points."""

    __tablename__ = "point_adjustments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    points: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(160))
    awarded_by: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    person: Mapped[Person] = relationship()


class LateNight(Base):
    """Someone was still signed in after midnight. One row per person per night.

    `night` is the local date of the evening (signed in at 00:40 on 3 Dec -> night of 2 Dec).
    """

    __tablename__ = "late_nights"
    __table_args__ = (UniqueConstraint("person_id", "night"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int | None] = mapped_column(
        ForeignKey("people.id", ondelete="SET NULL"), index=True
    )
    person_name: Mapped[str] = mapped_column(String(120))
    night: Mapped[date] = mapped_column(Date, index=True)
    entered_at: Mapped[datetime | None] = mapped_column(DateTime)
    noted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AccountRole(enum.StrEnum):
    ADMIN = "admin"  # everything, including accounts and maintenance
    MENTOR = "mentor"  # people, approvals, points, calendar, sign-outs
    VIEWER = "viewer"  # looks only: presence, calendar, points, hours, log
    # A student's own login (their person_id): the team website and the app's student mode.
    # Never the admin panel or anything under /api/admin.
    STUDENT = "student"


class Account(Base):
    """Someone who signs in: mentors and admins to the admin panel and the app, students to the
    team website and the app's student mode. Passwords are stored as scrypt hashes."""

    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[AccountRole] = mapped_column(Enum(AccountRole, native_enum=False, length=10))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # A temporary password (new account, reset, or the installer default) must be changed first.
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    # Bumped on password, role or status changes: every older session of this account ends.
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Who this account is at the kiosk (a mentor's own profile): past closing time, only the
    # accounts whose person is still in the workshop are notified.
    person_id: Mapped[int | None] = mapped_column(
        ForeignKey("people.id", ondelete="SET NULL"), index=True
    )
    person: Mapped[Person | None] = relationship()

    @property
    def person_name(self) -> str | None:
        return self.person.full_name if self.person else None


class LinkCode(Base):
    """A one-time code, shown as a QR code, that links a phone (see services.phone_links).

    Exactly one of account_id (sign the app in as that account) and person_id (link a student's
    phone) is set. Only the code's SHA-256 is stored.
    """

    __tablename__ = "link_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    person_id: Mapped[int | None] = mapped_column(
        ForeignKey("people.id", ondelete="CASCADE"), index=True
    )
    # The account that showed the code: only it may ask whether the code was used.
    shown_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)
    device_name: Mapped[str | None] = mapped_column(String(80))


class PhoneLink(Base):
    """A student's phone, linked with a QR code. It holds a random token in an HTTP-only cookie;
    only the token's SHA-256 is stored, and deleting the row unlinks the phone."""

    __tablename__ = "phone_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    created_by: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)


class Message(Base):
    """A message between a student, from their linked phone, and the team's mentors.

    One conversation per student: the student writes to the mentors as a group, and any mentor
    or admin can read and answer. `read_at` is when the other side first read it (a mentor, for
    the student's messages; the student, for the mentors' answers).
    """

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    from_student: Mapped[bool] = mapped_column(Boolean)
    # The mentor who answered; the name stays when their account is deleted.
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    author_name: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)


class KioskDevice(Base):
    """A browser a mentor set up as a kiosk (needed when FC_KIOSK_ACCESS=paired)."""

    __tablename__ = "kiosk_devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_by: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)


class CameraMode(enum.StrEnum):
    """What a kiosk camera records."""

    KIOSK = "kiosk"  # what the top of the kiosk page says (entry and exit, entry only, exit only)
    IN = "in"  # always entries
    OUT = "out"  # always exits


class KioskCamera(Base):
    """A webcam of a paired kiosk screen: as the screen reported it, and as it is set up (used or
    not, its name for the access log, what it records). Set at the kiosk or in the admin panel.
    Deleted with its screen."""

    __tablename__ = "kiosk_cameras"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[int] = mapped_column(
        ForeignKey("kiosk_devices.id", ondelete="CASCADE"), index=True
    )
    # The browser's id for the webcam (MediaDeviceInfo.deviceId: kept per site and browser).
    device_key: Mapped[str] = mapped_column(String(255))
    label: Mapped[str] = mapped_column(String(255), default="")  # "USB camera (046d:0825)"
    name: Mapped[str | None] = mapped_column(String(40))  # "Front door"
    mode: Mapped[CameraMode] = mapped_column(
        Enum(CameraMode, native_enum=False), default=CameraMode.KIOSK
    )
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime)  # last reported by the screen
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TeamClass(Base):
    """A class a mentor schedules for one or more subteams: once, or every week on the same day.

    Attendance comes from the workshop's own sign-ins: a member of the class's teams who was in
    the workshop during the class came (see services.classes).
    """

    __tablename__ = "team_classes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(80))
    # Subteam values separated by commas ("engineering,programming"); empty means every team.
    subteams: Mapped[str] = mapped_column(String(80), default="")
    day: Mapped[date] = mapped_column(Date, index=True)  # the first (or only) day
    weekly: Mapped[bool] = mapped_column(Boolean, default=False)
    until: Mapped[date | None] = mapped_column(Date)  # the last day of a weekly class, if any
    start_time: Mapped[time] = mapped_column(Time)  # local time
    end_time: Mapped[time] = mapped_column(Time)
    place: Mapped[str | None] = mapped_column(String(80))
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClassSkip(Base):
    """One day a weekly class does not take place (a holiday, exam week)."""

    __tablename__ = "team_class_skips"
    __table_args__ = (UniqueConstraint("class_id", "day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[int] = mapped_column(
        ForeignKey("team_classes.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Absence(Base):
    """A student said from their phone that they can't come on a day ("I can't come")."""

    __tablename__ = "absences"
    __table_args__ = (UniqueConstraint("person_id", "day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    reason: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Announcement(Base):
    """A note from the mentors to every student, or to the students of some subteams."""

    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    body: Mapped[str] = mapped_column(Text)
    subteams: Mapped[str] = mapped_column(String(80), default="")  # as TeamClass.subteams
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    author_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class WebsiteLink(Base):
    """The link to the team website's hub (services.website_link): one row, id 1.

    The workshop server opens a WebSocket to `url` and signs in with `key`, which an admin also
    puts in Cloudflare as the website's WORKSHOP_KEY secret. Through it the website signs people
    in and shows them their own hours, visits, points and classes.
    """

    __tablename__ = "website_link"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    url: Mapped[str] = mapped_column(String(255))
    key: Mapped[str] = mapped_column(String(100))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class CardKind(Base):
    """A kind of physical member card the team makes (a printed card, an NFC pin, ...) and what it
    costs. Students choose one on the team website; the admin panel lists who wants which. The
    fee is only shown: nothing here records payments."""

    __tablename__ = "card_kinds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_en: Mapped[str] = mapped_column(String(60))
    name_zh: Mapped[str] = mapped_column(String(60), default="")
    fee: Mapped[int] = mapped_column(Integer, default=0)  # New Taiwan dollars
    note_en: Mapped[str] = mapped_column(String(200), default="")
    note_zh: Mapped[str] = mapped_column(String(200), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)  # offered to students
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PhysicalCard(enum.StrEnum):
    WANTED = "wanted"
    MADE = "made"
    HANDED_OVER = "handed_over"


class MemberCard(Base):
    """A member card someone made for themselves on the team website (services.member_cards).

    Its address is the person's `card_id` (m/?u=<card_id>). `data` is the card as the website's
    m/members.js writes an entry (nickname, name, role, bio, style, links, ...), checked here. It
    goes live as soon as it is saved: the link sends it to the website, which keeps a copy so cards
    work while the workshop server is off. An admin can take a card down (`hidden`).
    """

    __tablename__ = "member_cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int] = mapped_column(
        ForeignKey("people.id", ondelete="CASCADE"), unique=True, index=True
    )
    data: Mapped[str] = mapped_column(Text)  # JSON
    photo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)  # JPEG, square
    photo_hash: Mapped[str | None] = mapped_column(String(64))
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime)
    # The physical card they asked for (null: they don't need one) and how far it has got.
    physical_kind_id: Mapped[int | None] = mapped_column(
        ForeignKey("card_kinds.id", ondelete="SET NULL")
    )
    physical_state: Mapped[PhysicalCard | None] = mapped_column(
        Enum(PhysicalCard, native_enum=False, length=20)
    )
    physical_at: Mapped[datetime | None] = mapped_column(DateTime)  # when that state began
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
