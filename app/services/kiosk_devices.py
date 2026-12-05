"""Browsers set up as kiosks.

A paired kiosk's endpoints answer only browsers a mentor set up as a kiosk, and the server's own
screen. Without this, anyone who found the address could upload a photo and get a student's name
and hours. Pairing is required with FC_KIOSK_ACCESS=paired, and always, whatever that says, for:

- every request that came through a Cloudflare Tunnel or another proxy (it adds headers such as
  CF-Connecting-IP that a visitor cannot remove), so opening a tunnel can never publish an open
  kiosk, even before .env is changed and the server restarted;
- every browser outside the local network (a forwarded port), and when FC_PUBLIC_URL is set.

FC_KIOSK_ACCESS=open therefore only ever means "open to the workshop network".

Setting up stores a random token in a long-lived, HTTP-only cookie on that browser; the
database keeps only its SHA-256, so a copy of the database cannot be used as a kiosk key.

A paired screen also keeps its webcams here (`KioskCamera`): which it uses, their names for the
access log and what each records. The screen reports the webcams it can see, and they are set up
at the kiosk ("Cameras") or in the admin panel. A screen that isn't paired keeps its choice in its
own browser.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from fastapi import Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import CameraMode, KioskCamera, KioskDevice, utcnow
from app.security import LOOPBACK, came_through_proxy, on_local_network
from app.services.errors import ForbiddenError, InvalidInputError, NotFoundError

COOKIE = "fc_kiosk"
COOKIE_MAX_AGE = 5 * 365 * 24 * 3600
TOUCH_EVERY = timedelta(minutes=5)

MAX_CAMERAS = 4  # webcams one screen uses at once: each adds work for the server
MAX_WEBCAMS = 16  # webcams a screen may report
FORGET_AFTER = timedelta(days=30)  # an unused webcam not seen for this long is forgotten


@dataclass(frozen=True)
class CameraSetup:
    """One webcam as a kiosk reports or chooses it. `key` is the browser's id for it."""

    key: str
    label: str = ""
    name: str | None = None
    mode: CameraMode = CameraMode.KIOSK
    used: bool = True


@dataclass(frozen=True)
class CameraChange:
    """An admin's change to one of a screen's webcams."""

    id: int
    used: bool
    name: str | None
    mode: CameraMode


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_local_screen(request: Request) -> bool:
    """A browser on the server itself (not a tunnel or proxy, which add forwarding headers)."""
    host = request.client.host if request.client else ""
    return host in LOOPBACK and not came_through_proxy(request)


def kiosk_mode(settings: Settings, request: Request) -> Literal["open", "paired"]:
    """ "paired" unless FC_KIOSK_ACCESS=open, the server is not published (FC_PUBLIC_URL) and
    this browser is on the local network, reached directly (not through a tunnel or proxy)."""
    if settings.kiosk_access == "open" and not settings.public_url and on_local_network(request):
        return "open"
    return "paired"


class KioskDevices:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def list(self) -> list[KioskDevice]:
        return list(self.db.scalars(select(KioskDevice).order_by(KioskDevice.created_at)))

    def pair(self, name: str, created_by: str | None) -> tuple[KioskDevice, str]:
        token = secrets.token_urlsafe(32)
        device = KioskDevice(
            name=name.strip() or "Kiosk", token_hash=_hash(token), created_by=created_by
        )
        self.db.add(device)
        self.db.commit()
        return device, token

    def find(self, token: str | None, now: datetime | None = None) -> KioskDevice | None:
        if not token:
            return None
        device = self.db.scalar(select(KioskDevice).where(KioskDevice.token_hash == _hash(token)))
        if device is not None:
            now = now or utcnow()
            if device.last_seen_at is None or now - device.last_seen_at > TOUCH_EVERY:
                device.last_seen_at = now
                self.db.commit()
        return device

    def get(self, device_id: int) -> KioskDevice:
        device = self.db.get(KioskDevice, device_id)
        if device is None:
            raise NotFoundError("This kiosk device no longer exists.", "device_not_found")
        return device

    def rename(self, device_id: int, name: str) -> KioskDevice:
        device = self.get(device_id)
        device.name = name.strip() or device.name
        self.db.commit()
        return device

    def delete(self, device_id: int) -> None:
        device = self.get(device_id)
        self.db.execute(delete(KioskCamera).where(KioskCamera.device_id == device.id))
        self.db.delete(device)
        self.db.commit()

    # ----------------------------------------------------------------- cameras
    def cameras(self, device: KioskDevice) -> list[KioskCamera]:
        """Every webcam the screen reported, in order."""
        return list(
            self.db.scalars(
                select(KioskCamera)
                .where(KioskCamera.device_id == device.id)
                .order_by(KioskCamera.position, KioskCamera.id)
            )
        )

    def all_cameras(self) -> dict[int, list[KioskCamera]]:
        """Every screen's webcams, by screen id."""
        found: dict[int, list[KioskCamera]] = {}
        query = select(KioskCamera).order_by(KioskCamera.position, KioskCamera.id)
        for camera in self.db.scalars(query):
            found.setdefault(camera.device_id, []).append(camera)
        return found

    def report(
        self,
        device: KioskDevice,
        webcams: Sequence[tuple[str, str]],
        using: Sequence[CameraSetup] = (),
        now: datetime | None = None,
    ) -> list[KioskCamera]:
        """The webcams (id, label) the screen can see now, and the ones it is using.

        New webcams are added, not used. While none of the screen's webcams is used (a screen
        just paired), the ones it is using become its choice, with their names and directions:
        the choice it made in its own browser. Unused webcams not seen for 30 days are forgotten.
        """
        now = now or utcnow()
        cameras = self.cameras(device)
        for key, label in webcams[:MAX_WEBCAMS]:
            camera = self._match(cameras, key, label, {k for k, _ in webcams})
            if camera is None:
                camera = KioskCamera(
                    device_id=device.id, device_key=key, label=label, position=len(cameras)
                )
                self.db.add(camera)
                cameras.append(camera)
            camera.label = label or camera.label
            camera.seen_at = now
        if not any(camera.used for camera in cameras):
            for setup in using[:MAX_CAMERAS]:
                camera = next((c for c in cameras if c.device_key == setup.key), None)
                if camera is not None:
                    camera.used, camera.name, camera.mode = True, setup.name, setup.mode
        for camera in cameras:
            if not camera.used and camera.seen_at and now - camera.seen_at > FORGET_AFTER:
                self.db.delete(camera)
        self.db.commit()
        return self.cameras(device)

    def choose(self, device: KioskDevice, setups: Sequence[CameraSetup]) -> list[KioskCamera]:
        """The webcams chosen at the kiosk ("Cameras"), in order. Webcams left out are not used."""
        _check_count(sum(setup.used for setup in setups))
        cameras = self.cameras(device)
        keys = {setup.key for setup in setups}
        for position, setup in enumerate(setups):
            camera = self._match(cameras, setup.key, setup.label, keys)
            if camera is None:
                camera = KioskCamera(device_id=device.id, device_key=setup.key, label=setup.label)
                self.db.add(camera)
                cameras.append(camera)
            camera.label = setup.label or camera.label
            camera.name, camera.mode, camera.used = setup.name, setup.mode, setup.used
            camera.position = position
            camera.seen_at = utcnow()
        for camera in cameras:
            if camera.device_key not in keys:
                camera.used = False
        self.db.commit()
        return self.cameras(device)

    def change(self, device_id: int, changes: Sequence[CameraChange]) -> list[KioskCamera]:
        """An admin's changes to a screen's webcams. The screen picks them up within a minute."""
        device = self.get(device_id)
        cameras = {camera.id: camera for camera in self.cameras(device)}
        for change in changes:
            camera = cameras.get(change.id)
            if camera is None:
                raise NotFoundError("This camera is no longer on that screen.", "camera_not_found")
            camera.used, camera.name, camera.mode = change.used, change.name, change.mode
        if cameras:
            _check_count(sum(camera.used for camera in cameras.values()))
        self.db.commit()
        return self.cameras(device)

    @staticmethod
    def _match(
        cameras: list[KioskCamera], key: str, label: str, keys: set[str]
    ) -> KioskCamera | None:
        """The known webcam with this id; or, as browsers give webcams new ids when their site
        data is cleared, one with the same name whose old id is no longer reported."""
        for camera in cameras:
            if camera.device_key == key:
                return camera
        for camera in cameras:
            if label and camera.label == label and camera.device_key not in keys:
                camera.device_key = key
                return camera
        return None

    # ------------------------------------------------------------ access check
    def allows(self, request: Request) -> tuple[bool, KioskDevice | None]:
        device = self.find(request.cookies.get(COOKIE))
        if kiosk_mode(self.settings, request) == "open":
            return True, device
        return (device is not None or is_local_screen(request)), device

    def require(self, request: Request) -> KioskDevice | None:
        """Refuse a browser that may not be a kiosk. Returns its paired screen, if it has one."""
        allowed, device = self.allows(request)
        if not allowed:
            raise ForbiddenError(
                "This device is not set up as a kiosk. A mentor can set it up in the admin panel.",
                "kiosk_not_paired",
            )
        return device


def _check_count(used: int) -> None:
    if used < 1:
        raise InvalidInputError("Choose at least one camera.", "camera_needed")
    if used > MAX_CAMERAS:
        raise InvalidInputError(
            f"A kiosk uses at most {MAX_CAMERAS} cameras.", "too_many_cameras", max=MAX_CAMERAS
        )
