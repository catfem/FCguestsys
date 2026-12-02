"""Public kiosk endpoints: follow and scan a face, register as user or guest."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from app.api.deps import AccessDep, DbDep, FacesDep, PeopleDep, SettingsDep, read_uploads
from app.models import PersonStatus, PersonType
from app.schemas import (
    FaceDetection,
    FaceSpot,
    KioskConfig,
    PersonPublic,
    RegistrationForm,
    RegistrationResult,
    ScanResult,
    SiteStatus,
)
from app.services.access import DirectionMode
from app.services.team import site_status

router = APIRouter(prefix="/api/kiosk", tags=["kiosk"])


@router.get("/config")
def kiosk_config(settings: SettingsDep) -> KioskConfig:
    return KioskConfig(
        app_name=settings.app_name,
        team_number=settings.team_number,
        team_name=settings.team_name,
        location_name=settings.location_name,
        location_name_zh=settings.location_name_zh,
        default_language=settings.default_language,
        closing_time=settings.closing_time.strftime("%H:%M"),
        require_mentor=settings.require_mentor,
        registration_samples=settings.registration_samples,
        guest_pass_hours=settings.guest_pass_hours,
        require_user_approval=settings.require_user_approval,
        scan_cooldown_seconds=settings.scan_cooldown_seconds,
    )


@router.get("/status")
def status(db: DbDep, settings: SettingsDep) -> SiteStatus:
    """Counts of who is in the workshop. No names: the kiosk is public."""
    return site_status(db, settings)


@router.post("/detect")
def detect(
    faces: FacesDep,
    settings: SettingsDep,
    image: Annotated[UploadFile, File(description="Small camera frame (JPEG/PNG)")],
) -> FaceDetection:
    """Where the faces are, so the kiosk's box can follow a moving face.

    Detection only: no recognition, nothing logged or stored. Called about ten times a second.
    """
    [data] = read_uploads([image], settings.max_upload_bytes)
    found, size = faces.locate(data)
    return FaceDetection(
        image_size=size, faces=[FaceSpot(box=f.box, score=f.score) for f in found[:5]]
    )


@router.post("/scan")
def scan(
    access: AccessDep,
    settings: SettingsDep,
    image: Annotated[UploadFile, File(description="Camera frame (JPEG/PNG)")],
    mode: Annotated[DirectionMode, Form()] = "auto",
) -> ScanResult:
    [data] = read_uploads([image], settings.max_upload_bytes)
    return access.scan(data, mode)


@router.post("/register", status_code=201)
def register(
    people: PeopleDep,
    settings: SettingsDep,
    form: Annotated[RegistrationForm, Form()],
    images: Annotated[list[UploadFile], File(description="Face captures of the same person")],
) -> RegistrationResult:
    needs_approval = form.person_type == PersonType.USER and settings.require_user_approval
    status = PersonStatus.PENDING if needs_approval else PersonStatus.ACTIVE

    person, saved = people.enroll(
        form,
        person_type=form.person_type,
        images=read_uploads(images, settings.max_upload_bytes),
        status=status,
    )

    if needs_approval:
        message = "Registration received. An administrator will approve your access shortly."
    elif person.person_type == PersonType.GUEST:
        message = f"Welcome! Your guest pass is valid for {settings.guest_pass_hours} hours."
    else:
        message = "You're registered. Look at the camera to check in."
    return RegistrationResult(
        person=PersonPublic.model_validate(person), samples_saved=saved, message=message
    )
