"""Public kiosk endpoints: follow and scan a face, register as user or guest."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile

from app.api.deps import (
    AccessDep,
    CapturesDep,
    DbDep,
    FacesDep,
    KioskScreenDep,
    PeopleDep,
    SettingsDep,
    kiosk_guard,
    read_uploads,
)
from app.models import KioskCamera, KioskDevice, PersonStatus, PersonType
from app.schemas import (
    FaceDetection,
    FaceSpot,
    KioskAccess,
    KioskCameraChoice,
    KioskCameraOut,
    KioskCameraReport,
    KioskConfig,
    KioskScreen,
    PersonPublic,
    RegistrationForm,
    RegistrationResult,
    ScanResult,
    SiteStatus,
)
from app.services.access import CAMERA_NAME_MAX, DirectionMode
from app.services.errors import ForbiddenError, InvalidInputError
from app.services.kiosk_devices import CameraSetup, KioskDevices, kiosk_mode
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
        timezone=settings.timezone,
        closing_time=settings.closing_time.strftime("%H:%M"),
        registration_samples=settings.registration_samples,
        guest_pass_hours=settings.guest_pass_hours,
        require_user_approval=settings.require_user_approval,
        scan_cooldown_seconds=settings.scan_cooldown_seconds,
        unknown_retention_days=settings.unknown_retention_days,
    )


@router.get("/access")
def kiosk_access(request: Request, db: DbDep, settings: SettingsDep) -> KioskAccess:
    """Whether this browser may be a kiosk: paired through a tunnel or from the internet, and
    with FC_KIOSK_ACCESS=paired (see services/kiosk_devices.py)."""
    allowed, device = KioskDevices(db, settings).allows(request)
    return KioskAccess(
        mode=kiosk_mode(settings, request),
        allowed=allowed,
        device=device.name if device else None,
    )


def _screen(device: KioskDevice | None, cameras: list[KioskCamera]) -> KioskScreen:
    return KioskScreen(
        managed=device is not None,
        device=device.name if device else None,
        cameras=[KioskCameraOut.model_validate(camera) for camera in cameras],
    )


def _paired(device: KioskDevice | None) -> KioskDevice:
    if device is None:
        raise ForbiddenError(
            "Only a paired kiosk screen keeps its cameras on the server.", "kiosk_not_paired"
        )
    return device


@router.get("/cameras")
def screen_cameras(db: DbDep, settings: SettingsDep, screen: KioskScreenDep) -> KioskScreen:
    """This screen's cameras. A screen that isn't paired keeps its own in its browser."""
    return _screen(screen, KioskDevices(db, settings).cameras(screen) if screen else [])


@router.post("/cameras/report")
def report_cameras(
    body: KioskCameraReport, db: DbDep, settings: SettingsDep, screen: KioskScreenDep
) -> KioskScreen:
    """The webcams this screen can see and the ones it is using, so they can be set up in the
    admin panel. Nothing is kept for a screen that isn't paired."""
    if screen is None:
        return _screen(None, [])
    cameras = KioskDevices(db, settings).report(
        screen,
        [(webcam.key, webcam.label) for webcam in body.webcams],
        [CameraSetup(s.key, s.label, s.name, s.mode) for s in body.using],
    )
    return _screen(screen, cameras)


@router.put("/cameras")
def choose_cameras(
    body: KioskCameraChoice, db: DbDep, settings: SettingsDep, screen: KioskScreenDep
) -> KioskScreen:
    """The cameras chosen at this kiosk ("Cameras"), kept for this paired screen."""
    screen = _paired(screen)
    setups = [CameraSetup(c.key, c.label, c.name, c.mode, c.used) for c in body.cameras]
    return _screen(screen, KioskDevices(db, settings).choose(screen, setups))


@router.get("/status")
def status(db: DbDep, settings: SettingsDep) -> SiteStatus:
    """Counts of who is in the workshop. No names: the kiosk is public."""
    return site_status(db, settings)


@router.post("/detect", dependencies=[Depends(kiosk_guard)])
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
        image_size=size,
        faces=[FaceSpot(box=f.box, score=f.score) for f in found[: settings.kiosk_max_faces]],
        min_face_size=settings.min_face_size,
    )


@router.post("/scan")
def scan(
    access: AccessDep,
    settings: SettingsDep,
    screen: KioskScreenDep,
    image: Annotated[UploadFile, File(description="Camera frame (JPEG/PNG)")],
    mode: Annotated[DirectionMode, Form()] = "auto",
    capture: Annotated[bool, Form(description="Save every face that is not recognised")] = False,
    camera: Annotated[
        str | None, Form(max_length=CAMERA_NAME_MAX, description="Which of the kiosk's cameras")
    ] = None,
) -> ScanResult:
    """Recognise everyone in the frame and sign each of them in or out.

    A camera without a name on a paired screen is logged with the screen's name ("Back door"),
    so the access log shows which kiosk saw each person.
    """
    [data] = read_uploads([image], settings.max_upload_bytes)
    camera = (camera or "").strip() or (screen.name[:CAMERA_NAME_MAX] if screen else None)
    return access.scan(data, mode, capture=capture, camera=camera)


@router.get("/captures/{token}/photo", dependencies=[Depends(kiosk_guard)])
def capture_photo(token: str, captures: CapturesDep) -> Response:
    """The face the kiosk just saved, so the person can see which photo will be used.

    Only for a face seen in the last 30 minutes; after that only admins can see it.
    """
    photo = captures.photo(captures.get_for_kiosk(token))
    return Response(photo, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/register", status_code=201, dependencies=[Depends(kiosk_guard)])
def register(
    people: PeopleDep,
    captures: CapturesDep,
    access: AccessDep,
    faces: FacesDep,
    settings: SettingsDep,
    form: Annotated[RegistrationForm, Form()],
    images: Annotated[
        list[UploadFile] | None,
        File(description="Face photos; not needed when registering a saved face"),
    ] = None,
) -> RegistrationResult:
    needs_approval = form.person_type == PersonType.USER and settings.require_user_approval
    status = PersonStatus.PENDING if needs_approval else PersonStatus.ACTIVE

    signed_in = None
    if form.capture_token:
        # Registered from the face saved at the door: they may never face the camera again in
        # a crowd, so sign them in now. (With new photos they are at the camera and the next
        # scan signs them in.)
        unknown = captures.get_for_kiosk(form.capture_token)
        person, saved = captures.register(unknown, form, form.person_type, status=status)
        signed_in = access.sign_in_new(person)
    else:
        photos = read_uploads(images or [], settings.max_upload_bytes)
        # The kiosk camera's own photos: a face on a phone or on paper cannot register.
        if not faces.is_live(faces.liveness_of_images(photos)):
            raise InvalidInputError(
                "That looks like a photo or a screen, not a face. Put it away and look at the "
                "camera yourself.",
                "spoof",
            )
        person, saved = people.enroll(
            form, person_type=form.person_type, images=photos, status=status
        )

    if needs_approval:
        message = "Registration received. An administrator will approve your access shortly."
    elif person.person_type == PersonType.GUEST:
        message = f"Welcome! Your guest pass is valid for {settings.guest_pass_hours} hours."
    elif signed_in and signed_in.granted:
        message = "You're registered and signed in."
    else:
        message = "You're registered. Look at the camera to check in."
    return RegistrationResult(
        person=PersonPublic.model_validate(person),
        samples_saved=saved,
        message=message,
        access=signed_in,
    )
