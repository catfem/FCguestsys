"""Pydantic request/response schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
    model_validator,
)

from app.models import Clearance, Direction, PersonStatus, PersonType, Role, Subteam


def _to_utc_iso(value: datetime) -> str:
    return value.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z")


# Timestamps are stored as naive UTC; expose them as explicit UTC ISO strings.
UTCDateTime = Annotated[datetime, PlainSerializer(_to_utc_iso, return_type=str)]


def _normalize_datetime(value: datetime | None) -> datetime | None:
    """Convert incoming aware datetimes to naive UTC (naive input is assumed UTC)."""
    if value is not None and value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return value


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


ShortText = Annotated[str | None, Field(default=None, max_length=120)]


class PersonFields(BaseModel):
    """Editable profile fields shared by registration and admin forms."""

    full_name: str = Field(min_length=1, max_length=120)
    member_id: Annotated[str | None, Field(default=None, max_length=40)] = None
    job_title: ShortText = None
    department: ShortText = None
    description: Annotated[str | None, Field(default=None, max_length=1000)] = None
    host_name: ShortText = None
    visit_purpose: Annotated[str | None, Field(default=None, max_length=255)] = None
    role: Role | None = None
    subteam: Subteam | None = None

    @field_validator("role", "subteam", mode="before")
    @classmethod
    def _blank_enum(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator(
        "full_name",
        "member_id",
        "job_title",
        "department",
        "description",
        "host_name",
        "visit_purpose",
        mode="before",
    )
    @classmethod
    def _strip(cls, value: object) -> object:
        return _blank_to_none(value)


class RegistrationForm(PersonFields):
    """Self-service registration from the kiosk."""

    person_type: PersonType = PersonType.GUEST


class AdminCreateForm(PersonFields):
    person_type: PersonType = PersonType.USER
    status: PersonStatus = PersonStatus.ACTIVE
    valid_until: datetime | None = None
    clearances: list[Clearance] = Field(default_factory=list)

    @field_validator("valid_until", mode="before")
    @classmethod
    def _blank_datetime(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("valid_until")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return _normalize_datetime(value)


class PersonUpdate(BaseModel):
    """Partial update from the admin panel; only provided fields change."""

    model_config = ConfigDict(extra="forbid")

    person_type: PersonType | None = None
    status: PersonStatus | None = None
    full_name: Annotated[str | None, Field(min_length=1, max_length=120)] = None
    member_id: Annotated[str | None, Field(max_length=40)] = None
    job_title: ShortText = None
    department: ShortText = None
    description: Annotated[str | None, Field(max_length=1000)] = None
    host_name: ShortText = None
    visit_purpose: Annotated[str | None, Field(max_length=255)] = None
    valid_until: datetime | None = None
    is_inside: bool | None = None
    role: Role | None = None
    subteam: Subteam | None = None
    clearances: list[Clearance] | None = None

    @field_validator(
        "member_id",
        "job_title",
        "department",
        "description",
        "host_name",
        "visit_purpose",
        mode="before",
    )
    @classmethod
    def _strip(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("full_name", mode="before")
    @classmethod
    def _strip_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("valid_until")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return _normalize_datetime(value)

    @model_validator(mode="after")
    def _required_not_null(self) -> PersonUpdate:
        for name in ("person_type", "status", "full_name", "is_inside", "role"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class PersonPublic(BaseModel):
    """What the kiosk is allowed to show about a person."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    person_type: PersonType
    status: PersonStatus
    full_name: str
    member_id: str | None
    job_title: str | None
    department: str | None
    description: str | None
    host_name: str | None
    valid_until: UTCDateTime | None
    is_inside: bool
    role: Role | None
    subteam: Subteam | None
    clearances: list[Clearance] = Field(default_factory=list)

    @field_validator("clearances", mode="before")
    @classmethod
    def _none_to_list(cls, value: object) -> object:
        return value or []


class FaceSampleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    detection_score: float
    created_at: UTCDateTime


class PersonAdmin(PersonPublic):
    visit_purpose: str | None
    last_seen_at: UTCDateTime | None
    created_at: UTCDateTime
    updated_at: UTCDateTime
    sample_count: int
    photo_sample_id: int | None


class PersonDetail(PersonAdmin):
    samples: list[FaceSampleOut]


class AccessEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    person_id: int | None
    person_name: str
    person_type: PersonType
    direction: Direction
    granted: bool
    reason: str | None
    reason_code: str | None
    similarity: float | None
    source: str
    created_at: UTCDateTime


class Page[T](BaseModel):
    items: list[T]
    total: int


class FaceBox(BaseModel):
    box: tuple[int, int, int, int]
    score: float
    image_size: tuple[int, int]


class FaceSpot(BaseModel):
    box: tuple[int, int, int, int]
    score: float


class FaceDetection(BaseModel):
    """Faces in one frame, largest first (the one a scan would use)."""

    image_size: tuple[int, int]
    faces: list[FaceSpot]


AccessCode = Literal["ok", "disabled", "pending", "expired"]
Language = Literal["auto", "en", "zh-Hant"]


class AccessResult(BaseModel):
    granted: bool
    code: AccessCode
    direction: Direction
    reason: str | None
    at: UTCDateTime
    repeat: bool = Field(description="True when this repeats a decision made within the cooldown")


class HoursSummary(BaseModel):
    """Time a member has spent in the workshop, in seconds."""

    today: int
    week: int
    season: int


class SiteStatus(BaseModel):
    """Who is in the workshop right now (counts only; safe to show on the public kiosk)."""

    students_inside: int
    mentors_inside: int
    guests_inside: int
    mentor_needed: bool = Field(description="Students are in and no mentor is signed in")
    open: bool
    closes_at: str  # "21:00", local time


class ScanResult(BaseModel):
    status: Literal["recognized", "unknown", "no_face"]
    face: FaceBox | None = None
    person: PersonPublic | None = None
    similarity: float | None = None
    access: AccessResult | None = None
    hours: HoursSummary | None = None
    site: SiteStatus | None = None


class RegistrationResult(BaseModel):
    person: PersonPublic
    samples_saved: int
    message: str


class KioskConfig(BaseModel):
    app_name: str
    team_number: str
    team_name: str
    location_name: str
    location_name_zh: str
    default_language: Language
    closing_time: str
    require_mentor: bool
    registration_samples: int
    guest_pass_hours: int
    require_user_approval: bool
    scan_cooldown_seconds: int


class LoginRequest(BaseModel):
    username: str
    password: str


class SessionInfo(BaseModel):
    authenticated: bool
    username: str | None = None


class Stats(BaseModel):
    users: int
    students: int
    mentors: int
    guests: int
    pending: int
    inside: int
    expired_guests: int
    events_24h: int
    granted_24h: int
    denied_24h: int
    site: SiteStatus
    team_hours_week: int  # seconds, all members together


class MemberHours(BaseModel):
    """One row of the attendance report."""

    id: int
    full_name: str
    member_id: str | None
    role: Role | None
    subteam: Subteam | None
    photo_sample_id: int | None
    is_inside: bool
    last_seen_at: UTCDateTime | None
    today: int
    week: int
    season: int
    days: int  # days with any attendance this season


class HoursReport(BaseModel):
    season_start: str  # ISO date, local
    week_start: str
    timezone: str
    items: list[MemberHours]


class SystemInfo(BaseModel):
    app_name: str
    version: str
    engine: str
    indexed_samples: int
    indexed_people: int
    match_threshold: float
    detection_score_threshold: float
    min_face_size: int
    scan_cooldown_seconds: int
    guest_pass_hours: int
    require_user_approval: bool
    default_admin_password: bool
    timezone: str
    closing_time: str
    auto_sign_out: bool
    season_start: str
    require_mentor: bool


class Message(BaseModel):
    message: str
    count: int | None = None
