"""Browsers set up as kiosks.

When the server is reachable from the internet (FC_KIOSK_ACCESS=paired), the kiosk's endpoints
answer only browsers a mentor set up as a kiosk, and the server's own screen. Without this,
anyone who found the address could upload a photo and get a student's name and hours.

Setting up stores a random token in a long-lived, HTTP-only cookie on that browser; the
database keeps only its SHA-256, so a copy of the database cannot be used as a kiosk key.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import KioskDevice, utcnow
from app.services.errors import ForbiddenError, NotFoundError

COOKIE = "fc_kiosk"
COOKIE_MAX_AGE = 5 * 365 * 24 * 3600
TOUCH_EVERY = timedelta(minutes=5)
LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_local_screen(request: Request) -> bool:
    """A browser on the server itself (not a tunnel or proxy, which add forwarding headers)."""
    host = request.client.host if request.client else ""
    forwarded = any(
        h in request.headers for h in ("cf-connecting-ip", "x-forwarded-for", "forwarded")
    )
    return host in LOOPBACK and not forwarded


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

    def delete(self, device_id: int) -> None:
        device = self.db.get(KioskDevice, device_id)
        if device is None:
            raise NotFoundError("This kiosk device no longer exists.", "device_not_found")
        self.db.delete(device)
        self.db.commit()

    # ------------------------------------------------------------ access check
    def allows(self, request: Request) -> tuple[bool, KioskDevice | None]:
        device = self.find(request.cookies.get(COOKIE))
        if self.settings.kiosk_access == "open":
            return True, device
        return (device is not None or is_local_screen(request)), device

    def require(self, request: Request) -> None:
        allowed, _ = self.allows(request)
        if not allowed:
            raise ForbiddenError(
                "This device is not set up as a kiosk. A mentor can set it up in the admin panel.",
                "kiosk_not_paired",
            )
