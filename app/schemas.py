"""Pydantic request/response schemas."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
    model_validator,
)

from app.models import (
    AccountRole,
    CameraMode,
    Direction,
    PersonStatus,
    PersonType,
    PhysicalCard,
    Role,
    Subteam,
)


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
    # Register with the face the kiosk saved at "guest or team member?" instead of new photos.
    capture_token: Annotated[str | None, Field(default=None, max_length=64)] = None


class AdminCreateForm(PersonFields):
    person_type: PersonType = PersonType.USER
    status: PersonStatus = PersonStatus.ACTIVE
    valid_until: datetime | None = None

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
    # The member card's ID on the team website: m/?u=<card_id> (a-z, 0-9 and -, 2-32).
    card_id: Annotated[str | None, Field(max_length=32, pattern=r"^[a-z0-9-]{2,32}$")] = None

    @model_validator(mode="before")
    @classmethod
    def _drop_clearances(cls, value: object) -> object:
        # Machine clearances were removed; app 2.0 still sends them with every edit.
        if isinstance(value, dict) and "clearances" in value:
            value = {k: v for k, v in value.items() if k != "clearances"}
        return value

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

    @field_validator("card_id", mode="before")
    @classmethod
    def _card_id(cls, value: object) -> object:
        value = _blank_to_none(value)
        return value.lower() if isinstance(value, str) else value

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


class FaceSampleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    detection_score: float
    created_at: UTCDateTime
    # "registered": a photo someone registered; "kiosk": learned from the kiosk camera.
    source: Literal["registered", "kiosk"] = "registered"

    @field_validator("source", mode="before")
    @classmethod
    def _registered_by_default(cls, value: str | None) -> str:
        return value or "registered"


class PersonAdmin(PersonPublic):
    visit_purpose: str | None
    last_seen_at: UTCDateTime | None
    created_at: UTCDateTime
    updated_at: UTCDateTime
    sample_count: int
    photo_sample_id: int | None
    # Their member card on the team website (m/?u=<card_id>), and whether they let it show if
    # they are in the workshop (their choice, on the website).
    card_id: str | None = None
    card_status: bool | None = None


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
    camera: str | None = None
    created_at: UTCDateTime
    # Who came second when the kiosk named someone, and how close.
    runner_up_id: int | None = None
    runner_up_name: str | None = None
    runner_up_similarity: float | None = None
    # An admin marked the name wrong: whom the kiosk had named (reason_code "wrong_person").
    mistaken_id: int | None = None
    mistaken_name: str | None = None
    corrected_by: str | None = None
    corrected_at: UTCDateTime | None = None
    # The face the kiosk saw is kept (GET /api/admin/events/{id}/photo).
    has_photo: bool = False


class AccuracyOut(BaseModel):
    """How often the kiosk named someone in the last `days`, and how often that was wrong."""

    model_config = ConfigDict(from_attributes=True)

    days: int
    named: int
    wrong: int  # marked "not him/her" by an admin
    close: int  # close calls (the next person nearly as alike), marked wrong included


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
    # A scan only names faces at least this wide, in pixels of the frame it scans: the kiosk
    # does not take a smaller face for one it found (it asks the person to come closer).
    min_face_size: int = 0


AccessCode = Literal["ok", "disabled", "pending", "expired", "spoof"]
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
    open: bool  # before closing time, or anyone still in: it closes when the last one leaves
    past_closing: bool  # closing time has passed (or it is 00:00-06:00)
    closes_at: str  # "21:00", local time


class CaptureInfo(BaseModel):
    """An unrecognised face the kiosk saved (or had already saved) at "guest or team member?"."""

    token: str
    new: bool  # False: the same face was saved before, so nothing new was stored
    sightings: int
    samples: int
    first_seen_at: UTCDateTime


class ScanFace(BaseModel):
    """One face in a kiosk frame and what the kiosk did about it.

    "spoof": the face looks like a photo or a screen held up to the camera. Whoever it shows is
    not named, signed in, saved or learned from.

    "unsure": the face matched two people almost equally (FC_MATCH_GAP), or is one of a pair of
    look-alikes and did not match clearly enough. Neither is named or signed in, and it is not a
    stranger either: the kiosk keeps looking.

    "checking": the face matched someone, who is recorded once more scans agree
    (FC_KIOSK_CONFIRM_SCANS). Not named yet, not a stranger: the kiosk scans again at once.
    """

    status: Literal["recognized", "unknown", "spoof", "unsure", "checking"]
    face: FaceBox
    person: PersonPublic | None = None
    similarity: float | None = None
    access: AccessResult | None = None
    hours: HoursSummary | None = None
    points: int | None = None  # season points, team members only
    capture: CaptureInfo | None = None
    # Turned toward the camera and in focus. Not knowing an unclear face (someone walking past
    # with their head turned) says little; the kiosk only counts clear ones as a stranger.
    clear: bool = True
    # How likely it is a real face rather than a photo or a screen (0..1); None when the
    # anti-spoofing check is off.
    liveness: float | None = None


class ScanResult(BaseModel):
    """Every face in the frame (`faces`, largest first). The other fields describe the largest
    face only; they are kept for clients written before the kiosk handled several people."""

    status: Literal["recognized", "unknown", "spoof", "unsure", "checking", "no_face"]
    face: FaceBox | None = None
    person: PersonPublic | None = None
    similarity: float | None = None
    access: AccessResult | None = None
    hours: HoursSummary | None = None
    points: int | None = None  # season points, team members only
    site: SiteStatus | None = None
    capture: CaptureInfo | None = None
    faces: list[ScanFace] = []


class RegistrationResult(BaseModel):
    person: PersonPublic
    samples_saved: int
    message: str
    access: AccessResult | None = None  # set when registering a saved face signs them in


class KioskConfig(BaseModel):
    app_name: str
    team_number: str
    team_name: str
    location_name: str
    location_name_zh: str
    default_language: Language
    timezone: str  # the workshop's: the pages show times in it
    closing_time: str
    registration_samples: int
    guest_pass_hours: int
    require_user_approval: bool
    scan_cooldown_seconds: int
    unknown_retention_days: int


class LoginRequest(BaseModel):
    username: str
    password: str
    # The admin panel in a browser: the session ends when the browser tab is closed (the page
    # signs out a tab that did not sign in itself) or the browser quits (no Max-Age on the cookie).
    forget_on_close: bool = False
    # The apps send the phone's name: a student's own login then links this phone to them
    # (student mode), as a mentor's QR code would. Without it, a student's login is refused.
    device_name: str | None = Field(default=None, max_length=80)


class QrSignInOut(BaseModel):
    """A sign-in request for the admin panel's QR code (services.qr_signin)."""

    id: str
    secret: str  # only the page that asked knows it; it collects the sign-in with it
    payload: str  # what the QR code says: fcguestsys://signin?c=<one-time code>
    expires_in: int


class QrSignInCheck(BaseModel):
    secret: str = Field(max_length=100)


class QrSignInCode(BaseModel):
    code: str = Field(max_length=300)  # the code, or the whole payload the app read


class QrSignInLook(BaseModel):
    """What the app shows before approving: the computer that asked."""

    browser: str | None
    system: str | None
    local: bool  # from the workshop network (else through the internet)
    expires_in: int


class SessionInfo(BaseModel):
    authenticated: bool
    username: str | None = None
    display_name: str | None = None
    role: AccountRole | None = None
    must_change_password: bool = False
    # A student's own login in the app: the phone is now linked to them (student mode).
    student: StudentMe | None = None


class QrSignInStatus(BaseModel):
    status: Literal["waiting", "signed_in", "expired"]
    session: SessionInfo | None = None


class LinkCodeOut(BaseModel):
    """A QR code that links a phone: show `payload` as the QR code."""

    id: int
    payload: str  # fcguestsys://link?s=<server>&p=<certificate pin>&t=<one-time code>
    server: str
    expires_at: UTCDateTime
    expires_in: int  # seconds left, so a countdown does not depend on the viewer's clock
    student: str | None = None  # whose phone, for a student's code


class LinkCodeStatus(BaseModel):
    used: bool
    expired: bool
    device_name: str | None


class LinkRequest(BaseModel):
    code: str = Field(min_length=8, max_length=100)
    device_name: str = Field(default="", max_length=80)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_student: bool
    author_name: str
    body: str
    created_at: UTCDateTime
    read_at: UTCDateTime | None


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=1000)


def _subteam_list(value: str | list | None) -> list:
    """Subteams stored as "engineering,programming" (or given as a list): a list, no repeats."""
    items = value.split(",") if isinstance(value, str) else list(value or [])
    seen: list = []
    for item in items:
        item = item.strip() if isinstance(item, str) else item
        if item and item not in seen:
            seen.append(item)
    return seen


class AnnouncementOut(BaseModel):
    """A note from the mentors to every student, or to some subteams' students."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    body: str
    subteams: list[Subteam]  # empty: every team
    author_name: str
    created_at: UTCDateTime

    _split = field_validator("subteams", mode="before")(_subteam_list)


class Passage(BaseModel):
    """A student's latest sign-in or sign-out, for the phone's notification."""

    id: int
    direction: Direction
    at: UTCDateTime
    camera: str | None
    auto: bool  # signed out by the system at closing time (they never signed out)
    by_mentor: bool  # a mentor signed everyone out


class StudentMe(BaseModel):
    """What a linked student's phone may know: who it belongs to, and their messages' state."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    member_id: str | None
    subteam: Subteam | None
    is_inside: bool
    unread_messages: int = 0  # mentors' answers the student has not opened yet
    latest_reply: MessageOut | None = None  # the newest answer, for the phone's notification
    # For the phone's notifications: the newest announcement for them, and their last passage.
    latest_announcement: AnnouncementOut | None = None
    last_passage: Passage | None = None


class StudentMessages(BaseModel):
    messages: list[MessageOut]  # oldest first


class Conversation(BaseModel):
    """A student's messages with the mentors, as listed in the inbox."""

    person: MemberBrief
    last: MessageOut
    unread: int  # the student's messages no mentor has read yet
    messages: int


class Thread(BaseModel):
    person: MemberBrief
    has_phone: bool  # a linked phone that would see an answer
    messages: list[MessageOut]  # oldest first


class MessageAlert(BaseModel):
    unread: int  # students' messages no mentor has read
    latest_id: int  # the newest unread one: notify again only when it changes
    person_id: int
    full_name: str
    body: str


class LinkResult(BaseModel):
    mode: Literal["account", "student"]
    session: SessionInfo | None = None
    student: StudentMe | None = None


class PhoneLinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_by: str | None
    created_at: UTCDateTime
    last_seen_at: UTCDateTime | None


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)
    device_name: str | None = Field(default=None, max_length=80)  # as in LoginRequest


class UsernameChange(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)  # the current password confirms it


class StudentLogin(BaseModel):
    """A student's own login for the team website and the app (null username: none yet)."""

    username: str | None = None
    must_change_password: bool = False


class StudentLoginCreate(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)


class StudentLoginChange(BaseModel):
    current_password: str = Field(max_length=200)
    username: str | None = Field(default=None, max_length=40)
    new_password: str | None = Field(default=None, max_length=200)


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str
    role: AccountRole
    is_active: bool
    must_change_password: bool
    created_at: UTCDateTime
    last_login_at: UTCDateTime | None
    person_id: int | None = None  # who this account is at the kiosk
    person_name: str | None = None


class AccountCreate(BaseModel):
    username: str = Field(default="", max_length=40)  # a student's login: empty suggests one
    display_name: str = Field(default="", max_length=120)
    role: AccountRole = AccountRole.MENTOR
    person_id: int | None = None


class AccountUpdate(BaseModel):
    """Only the fields sent change; `person_id: null` unlinks the kiosk profile."""

    username: str | None = Field(default=None, max_length=40)
    display_name: str | None = Field(default=None, max_length=120)
    role: AccountRole | None = None
    is_active: bool | None = None
    person_id: int | None = None


class AccountWithPassword(BaseModel):
    """A new or reset account, with the temporary password shown once."""

    account: AccountOut
    temporary_password: str


class StudentLoginAdmin(BaseModel):
    """A student's own login, as their page in the admin panel shows it (all null: none)."""

    account_id: int | None = None
    username: str | None = None
    must_change_password: bool = False
    is_active: bool = True
    last_login_at: UTCDateTime | None = None


class StudentLoginMade(BaseModel):
    """One of the logins made for every student at once, with its temporary password."""

    person_id: int
    full_name: str
    username: str
    temporary_password: str


class KioskCameraOut(BaseModel):
    """A webcam of a paired kiosk screen, and how it is set up."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    key: str = Field(validation_alias="device_key")  # the browser's id for the webcam
    label: str  # what the webcam calls itself
    name: str | None  # its name for the access log ("Front door")
    mode: CameraMode  # what it records: what the kiosk page says ("kiosk"), "in" or "out"
    used: bool
    seen_at: UTCDateTime | None  # last reported by the screen


def _camera_name(value: str | None) -> str | None:
    return (value or "").strip() or None


class KioskWebcam(BaseModel):
    key: str = Field(min_length=1, max_length=255)
    label: str = Field("", max_length=255)


class KioskCameraSetup(KioskWebcam):
    name: str | None = Field(None, max_length=40)
    mode: CameraMode = CameraMode.KIOSK
    used: bool = True

    _clean_name = field_validator("name")(_camera_name)


class KioskCameraReport(BaseModel):
    """The webcams a kiosk screen can see, and the ones it is using."""

    webcams: list[KioskWebcam] = Field(default_factory=list, max_length=16)
    using: list[KioskCameraSetup] = Field(default_factory=list, max_length=4)


class KioskCameraChoice(BaseModel):
    """The webcams chosen at the kiosk, in order (webcams left out are not used)."""

    cameras: list[KioskCameraSetup] = Field(max_length=16)


class KioskScreen(BaseModel):
    """This kiosk screen and its cameras."""

    managed: bool  # a paired screen: its cameras are kept on the server
    device: str | None = None  # its name
    cameras: list[KioskCameraOut] = []


class KioskCameraChange(BaseModel):
    id: int
    used: bool
    name: str | None = Field(None, max_length=40)
    mode: CameraMode = CameraMode.KIOSK

    _clean_name = field_validator("name")(_camera_name)


class KioskDeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_by: str | None
    created_at: UTCDateTime
    last_seen_at: UTCDateTime | None
    this_device: bool = False
    cameras: list[KioskCameraOut] = []


class KioskDeviceIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class KioskDeviceUpdate(BaseModel):
    """Rename a kiosk screen, or change its cameras (either or both)."""

    name: str | None = Field(None, min_length=1, max_length=80)
    cameras: list[KioskCameraChange] | None = Field(None, max_length=16)


class KioskAccess(BaseModel):
    mode: Literal["open", "paired"]
    allowed: bool
    device: str | None = None  # this browser's kiosk name, when it was set up as one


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
    late_night_names: list[str] = Field(default_factory=list)  # signed in after midnight, now
    unregistered_today: int = 0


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
    liveness: str | None = None  # anti-spoofing models and weights; None when off
    liveness_threshold: float = 0.5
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
    auto_sign_out_time: str
    season_start: str
    unknown_retention_days: int
    public_url: str = ""
    kiosk_access: Literal["open", "paired"] = "open"


class Message(BaseModel):
    message: str
    count: int | None = None


# ------------------------------------------------------------ unregistered faces
class CaptureSuggestion(BaseModel):
    """The registered person an unregistered face looks most like (below the match threshold)."""

    person_id: int
    full_name: str
    similarity: float


class UnknownFaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_seen_at: UTCDateTime
    last_seen_at: UTCDateTime
    sightings: int
    sample_count: int
    suggestion: CaptureSuggestion | None = None  # only in the captures list


class CaptureAssign(BaseModel):
    """This unregistered face is someone already registered: add its photos to them."""

    person_id: int
    # The mentor confirmed it is them although the face looks like someone else on file.
    anyway: bool = False


# ------------------------------------------------------------------- presence
class MemberBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    member_id: str | None
    person_type: PersonType
    role: Role | None
    subteam: Subteam | None
    photo_sample_id: int | None
    last_seen_at: UTCDateTime | None


class InsideEntry(MemberBrief):
    since: UTCDateTime | None  # their last entry
    after_closing: bool  # still in after closing time today
    late_night: bool  # still in after midnight


class ClosingAlert(BaseModel):
    """Past closing time with people still in. The workshop stays open; this only lets the
    mentors who are still there know (or every mentor, when none of them is linked as in)."""

    day: str  # the workshop day it is about, YYYY-MM-DD: notify once per day
    closing_time: str  # "00:00", local time
    you_are_inside: bool  # this account's kiosk profile is among those still in
    others: list[str]  # who else is still in, by name


class Alerts(BaseModel):
    """What the app checks every few minutes to notify the person holding the phone."""

    closing: ClosingAlert | None = None
    messages: MessageAlert | None = None  # mentors and admins: students' unread messages


class LateNightOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    person_id: int | None
    person_name: str
    night: str  # local date of the evening, YYYY-MM-DD
    entered_at: UTCDateTime | None
    noted_at: UTCDateTime


class PresenceReport(BaseModel):
    now: UTCDateTime
    timezone: str
    closing_time: str
    is_night: bool  # between midnight and the auto sign-out time
    after_closing: bool
    inside: list[InsideEntry]
    members_out: list[MemberBrief]
    unregistered_today: list[UnknownFaceOut]
    late_nights: list[LateNightOut]


# ------------------------------------------------------------- calendar & points
class CalendarDay(BaseModel):
    date: str
    present: int
    seconds: int
    team_day: str | None
    late_nights: int
    classes: int = 0  # classes that day, cancelled ones left out
    absences: int = 0  # students who said they can't come


class CalendarMonth(BaseModel):
    month: str  # YYYY-MM
    today: str
    members: int
    days: list[CalendarDay]


class DayMember(MemberBrief):
    first_in: UTCDateTime | None
    last_out: UTCDateTime | None  # None while still inside
    seconds: int
    points: int
    late_night: bool
    auto_signed_out: bool


class CalendarDayDetail(BaseModel):
    date: str
    team_day: str | None
    is_future: bool
    present: list[DayMember]
    absent: list[MemberBrief]
    guests: int
    classes: list[ClassSummary] = []
    absences: list[AbsenceOut] = []


class TeamDayIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class PointRules(BaseModel):
    day: int
    hour: int
    team_day: int
    no_sign_out: int
    min_minutes: int


class PointsRow(MemberBrief):
    rank: int
    days: int
    hours: int
    attendance: int  # day points + hour points
    team_days: int  # bonus points for scheduled team days
    penalties: int  # negative: left without signing out
    adjustments: int
    total: int


class PointAdjustmentIn(BaseModel):
    person_id: int
    points: int = Field(ge=-500, le=500)
    reason: str = Field(min_length=1, max_length=160)

    @field_validator("points")
    @classmethod
    def _not_zero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("Points must not be zero.")
        return value


class PointAdjustmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    person_id: int
    person_name: str
    points: int
    reason: str
    awarded_by: str | None
    created_at: UTCDateTime


class PointsReport(BaseModel):
    period: Literal["week", "month", "season"]
    since: str
    rules: PointRules
    items: list[PointsRow]
    adjustments: list[PointAdjustmentOut]


# --------------------------------------------------------------------- export
class ExportArchive(BaseModel):
    name: str
    size: int


class ExportInfo(BaseModel):
    keep_days: int  # automatic daily exports kept; 0 = automatic export off
    folder: str
    archives: list[ExportArchive]


class BackupInfo(BaseModel):
    keep_days: int  # automatic daily backups kept; 0 = automatic backup off
    folder: str
    archives: list[ExportArchive]


class UpdateCommit(BaseModel):
    commit: str
    date: str | None = None  # the commit's date (ISO 8601)
    title: str | None = None  # its first line


class UpdateResult(BaseModel):
    result: Literal["updated", "rolled_back", "failed"]
    from_commit: str | None = None
    to_commit: str | None = None
    at: str | None = None  # when (UTC, ISO 8601)
    by: str | None = None  # the admin who asked; None for an automatic update
    automatic: bool = False
    reason: str | None = None  # failed: why, as a code (unreachable, none, backup, code, ...)
    message: str | None = None  # in English, for the log


class UpdateInfo(BaseModel):
    """Updating the server itself (System page): see services/updates.py."""

    kind: Literal["git", "zip", "docker"]  # how this copy was installed
    supervised: bool  # started by scripts/serve.py, so it can restart after an update
    repo: str
    branch: str
    current: UpdateCommit | None  # None: not known (a ZIP install that never updated)
    latest: UpdateCommit | None  # the newest commit whose CI passed
    state: Literal["up_to_date", "available", "newer", "diverged", "unknown"]
    changes: list[UpdateCommit]  # what an update brings, newest first (at most 30)
    blocked: str | None  # why this copy cannot update itself (local_changes, other_branch, ...)
    checked_at: datetime | None
    check_error: str | None
    auto: bool  # installs updates itself at night
    auto_time: str  # from this time (HH:MM), for two hours, when nobody is in
    pending: bool  # an update was asked for and is starting
    last: UpdateResult | None


class UpdateSettings(BaseModel):
    auto: bool


class UpdateStarted(BaseModel):
    restarting: bool


class RestoreResult(BaseModel):
    made_at: str | None  # when the backup was made (UTC, ISO 8601)
    app_version: str | None  # the version that made it
    tables: dict[str, int]  # rows restored per table
    before: str | None  # the backup of the data as it was, saved first
    signed_in: bool  # False: this account is not in the backup (or changed); sign in again


# ----------------------------------------------------------------- classes
class ClassIn(BaseModel):
    """A class: once on `day`, or every week on that weekday from `day` (until `until`)."""

    title: str = Field(min_length=1, max_length=80)
    subteams: list[Subteam] = Field(default_factory=list, max_length=3)  # empty: every team
    day: date
    weekly: bool = False
    until: date | None = None
    start_time: time
    end_time: time
    place: str | None = Field(None, max_length=80)
    note: str | None = Field(None, max_length=500)

    _blank = field_validator("place", "note", mode="before")(_blank_to_none)
    _split = field_validator("subteams", mode="before")(_subteam_list)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A class needs a name.")
        return value


def _hhmm(value: time) -> str:
    return value.strftime("%H:%M")


HourMinute = Annotated[time, PlainSerializer(_hhmm, return_type=str)]


class ClassOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    subteams: list[Subteam]
    day: date
    weekly: bool
    until: date | None
    start_time: HourMinute
    end_time: HourMinute
    place: str | None
    note: str | None
    created_by: str | None
    skipped: list[date] = []  # days a weekly class does not take place

    _split = field_validator("subteams", mode="before")(_subteam_list)


class ClassSkipIn(BaseModel):
    day: date


class ClassOccurrence(BaseModel):
    """One time a class takes place."""

    class_id: int
    title: str
    subteams: list[Subteam]
    day: date
    start: UTCDateTime
    end: UTCDateTime
    start_time: HourMinute  # local
    end_time: HourMinute
    place: str | None
    note: str | None = None
    weekly: bool
    skipped: bool  # cancelled that day


ClassStatus = Literal["came", "missed", "excused", "pending"]


class Attendee(MemberBrief):
    """One member at one class. `pending`: the class has not ended and they are not in yet."""

    status: ClassStatus
    arrived: UTCDateTime | None
    left: UTCDateTime | None  # None while still in, or if they never came
    seconds: int  # time in the workshop during the class
    late: bool
    left_early: bool
    reason: str | None = None  # why they can't come, when they said so


class TeamCount(BaseModel):
    subteam: Subteam | None
    came: int
    expected: int


class ClassSummary(ClassOccurrence):
    came: int  # of the class's teams
    expected: int
    excused: int
    late: int
    others: int  # students of other teams who were in during the class
    by_team: list[TeamCount]


class ClassAttendance(BaseModel):
    occurrence: ClassSummary
    expected: list[Attendee]  # students of the class's teams
    others: list[Attendee]  # students of other teams who were in during the class


# ------------------------------------------------------------ absences, notes
class AbsenceIn(BaseModel):
    day: date
    reason: str = Field("", max_length=200)

    @field_validator("reason")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class AbsenceOut(BaseModel):
    id: int
    person_id: int
    full_name: str
    subteam: Subteam | None
    day: date
    reason: str
    created_at: UTCDateTime


class AnnouncementIn(BaseModel):
    body: str = Field(min_length=1, max_length=1000)
    subteams: list[Subteam] = Field(default_factory=list, max_length=3)

    _split = field_validator("subteams", mode="before")(_subteam_list)

    @field_validator("body")
    @classmethod
    def _body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Write something first.")
        return value


# ------------------------------------------------------- a student's records
class StudentClass(ClassOccurrence):
    status: ClassStatus
    arrived: UTCDateTime | None
    left: UTCDateTime | None
    late: bool
    left_early: bool


class WeekHours(BaseModel):
    week: date  # its Monday
    seconds: int


class StudentHours(BaseModel):
    today: int  # seconds
    week: int
    season: int
    days: int  # days in the workshop this season
    season_start: date
    weeks: list[WeekHours]  # this season, oldest first


class StudentVisit(BaseModel):
    day: date  # the local day it started
    start: UTCDateTime
    end: UTCDateTime | None  # None while still in
    seconds: int
    camera_in: str | None
    camera_out: str | None
    auto_signed_out: bool  # never signed out: the system signed them out at closing time
    signed_out_by_mentor: bool


class StudentVisits(BaseModel):
    items: list[StudentVisit]  # newest first
    more: bool  # older visits this season: ask again with before=<start of the last one>


class StudentPointsDay(BaseModel):
    day: date
    seconds: int
    attendance: int
    team_day: int
    penalty: int
    total: int


class StudentPoints(BaseModel):
    since: date
    total: int
    attendance: int
    team_days: int
    penalties: int
    adjustments: int
    rules: PointRules
    days: list[StudentPointsDay]  # newest first
    awards: list[PointAdjustmentOut]  # by mentors, newest first


class StudentCalendarDay(BaseModel):
    date: date
    team_day: str | None
    seconds: int  # their time in the workshop
    classes: list[StudentClass]
    absence: AbsenceOut | None


class StudentCalendar(BaseModel):
    month: str
    today: date
    days: list[StudentCalendarDay]


class StudentClasses(BaseModel):
    upcoming: list[StudentClass]  # the next four weeks
    past: list[StudentClass]  # this season, newest first
    came: int  # this season
    missed: int
    excused: int
    late: int


class StudentHoursBrief(BaseModel):
    today: int
    week: int
    season: int


class StudentPhysicalCard(BaseModel):
    """The physical card a student asked for, and how far it has got."""

    name_en: str
    name_zh: str
    fee: int  # New Taiwan dollars
    state: PhysicalCard


class StudentCard(BaseModel):
    """A student's member card on the team website, for the app: where to open it or make it."""

    make_url: str  # the website's sign-in, then its card maker: to make it or edit it
    url: str | None = None  # their card's page; null: they haven't made one
    nickname: str | None = None
    hidden: bool = False  # an admin took it down
    physical: StudentPhysicalCard | None = None


class StudentHome(BaseModel):
    me: StudentMe
    timezone: str  # the workshop's: the phone shows times in it
    workshop: SiteStatus  # how many are in now
    hours: StudentHoursBrief
    points: int  # this season
    next_classes: list[StudentClass]
    announcements: list[AnnouncementOut]  # the newest few
    absences: list[AbsenceOut]  # days ahead they said they can't come
    member_card: StudentCard | None = None  # null: this server isn't linked to the team website


CalendarDayDetail.model_rebuild()  # ClassSummary and AbsenceOut come after it


class WebsiteLinkStatus(BaseModel):
    state: Literal["off", "connecting", "connected", "waiting"]
    since: UTCDateTime | None = None
    error: str | None = None  # why the last try failed (key_refused, unreachable, ...)
    calls: int = 0
    last_call_at: UTCDateTime | None = None


class WebsiteLinkOut(BaseModel):
    """The link to the team website (admins): its address, the key to put in Cloudflare, and
    whether it is connected."""

    url: str
    enabled: bool
    key: str | None = None  # None: never set up
    default_url: str
    status: WebsiteLinkStatus


class WebsiteLinkIn(BaseModel):
    url: str = Field(max_length=255)
    enabled: bool
