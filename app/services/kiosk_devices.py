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
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Literal

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import KioskDevice, utcnow
from app.security import LOOPBACK, came_through_proxy, on_local_network
from app.services.errors import ForbiddenError, NotFoundError

COOKIE = "fc_kiosk"
COOKIE_MAX_AGE = 5 * 365 * 24 * 3600
TOUCH_EVERY = timedelta(minutes=5)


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

    def delete(self, device_id: int) -> None:
        device = self.db.get(KioskDevice, device_id)
        if device is None:
            raise NotFoundError("This kiosk device no longer exists.", "device_not_found")
        self.db.delete(device)
        self.db.commit()

    # ------------------------------------------------------------ access check
    def allows(self, request: Request) -> tuple[bool, KioskDevice | None]:
        device = self.find(request.cookies.get(COOKIE))
        if kiosk_mode(self.settings, request) == "open":
            return True, device
        return (device is not None or is_local_screen(request)), device

    def require(self, request: Request) -> None:
        allowed, _ = self.allows(request)
        if not allowed:
            raise ForbiddenError(
                "This device is not set up as a kiosk. A mentor can set it up in the admin panel.",
                "kiosk_not_paired",
            )
