"""Linking phones to the workshop with a QR code.

- Your own phone: a signed-in account shows a QR code (admin panel, "Link my phone"). The app
  scans it and is signed in as that account, without typing the server address or a password.
- A student's phone: a mentor shows the student's QR code (the student's page, "Link a phone").
  The app scans it and opens in student mode, linked to that student, with no account at all.

The QR code holds the server's address, the SHA-256 of its own HTTPS certificate when it has one
(so the app trusts it without asking), and a one-time code: valid for 10 minutes, used once,
stored only as its SHA-256.

A student's phone keeps a random token in a long-lived, HTTP-only cookie; the database keeps its
SHA-256. A mentor can unlink the phone at any time, and disabling the student locks it out.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import socket
import ssl
from datetime import datetime, timedelta
from urllib.parse import quote

from fastapi import Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    Account,
    LinkCode,
    Person,
    PersonStatus,
    PersonType,
    PhoneLink,
    Role,
    utcnow,
)
from app.security import LOOPBACK, came_through_proxy
from app.services.errors import (
    AuthenticationError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
)

CODE_LIFETIME = timedelta(minutes=10)
STUDENT_COOKIE = "fc_student"
STUDENT_COOKIE_MAX_AGE = 2 * 365 * 24 * 3600
TOUCH_EVERY = timedelta(minutes=5)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _lan_ip() -> str:
    """This machine's address on the local network (no packet is sent)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 9))
        return sock.getsockname()[0]
    except OSError:
        return ""
    finally:
        sock.close()


def certificate_pin(settings: Settings) -> str | None:
    """SHA-256 of the server's own HTTPS certificate, base64url without padding."""
    try:
        pem = settings.tls_cert.read_text(encoding="ascii")
        der = ssl.PEM_cert_to_DER_cert(pem)
    except (OSError, ValueError):
        return None
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).rstrip(b"=").decode()


def server_address(request: Request, settings: Settings) -> tuple[str, str | None]:
    """The address a phone should use, and the certificate pin to trust, if any.

    FC_PUBLIC_URL when set (its certificate is a real one). Otherwise the address this page was
    opened at, with the workshop PC's network address instead of "localhost", which a phone
    cannot reach.
    """
    if settings.public_url:
        return settings.public_url.rstrip("/"), None
    url = request.url
    host = url.hostname or "localhost"
    if host in LOOPBACK:
        host = _lan_ip() or host
    if ":" in host:  # IPv6
        host = f"[{host}]"
    port = f":{url.port}" if url.port else ""
    base = f"{url.scheme}://{host}{port}"
    pin = (
        certificate_pin(settings)
        if url.scheme == "https" and not came_through_proxy(request)
        else None
    )
    return base, pin


def link_payload(base: str, pin: str | None, code: str) -> str:
    """What the QR code says. The app reads it (and phones' camera apps can open it)."""
    payload = f"fcguestsys://link?s={quote(base, safe='')}&t={code}"
    return payload + (f"&p={pin}" if pin else "")


class PhoneLinks:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    # ---------------------------------------------------------------- codes
    def _new_code(self, *, account_id=None, person_id=None, shown_by: int) -> tuple[LinkCode, str]:
        now = utcnow()
        # Old codes are no use to anyone; keep the table small.
        self.db.execute(delete(LinkCode).where(LinkCode.expires_at < now - timedelta(days=1)))
        code = secrets.token_urlsafe(24)
        row = LinkCode(
            code_hash=_hash(code),
            account_id=account_id,
            person_id=person_id,
            shown_by=shown_by,
            created_at=now,
            expires_at=now + CODE_LIFETIME,
        )
        self.db.add(row)
        self.db.commit()
        return row, code

    def code_for_account(self, account: Account) -> tuple[LinkCode, str]:
        if account.must_change_password:
            raise ForbiddenError(
                "Change your temporary password first.", "password_change_required"
            )
        return self._new_code(account_id=account.id, shown_by=account.id)

    def code_for_student(self, person: Person, shown_by: Account) -> tuple[LinkCode, str]:
        if person.person_type != PersonType.USER or person.role != Role.STUDENT:
            raise InvalidInputError(
                "Only a student's phone can be linked; mentors link their own account.",
                "not_a_student",
            )
        if person.status != PersonStatus.ACTIVE:
            raise InvalidInputError(
                "Approve or turn on this student before linking a phone.", "student_not_active"
            )
        return self._new_code(person_id=person.id, shown_by=shown_by.id)

    def code_status(self, code_id: int, account: Account) -> LinkCode:
        row = self.db.get(LinkCode, code_id)
        if row is None or row.shown_by != account.id:
            raise NotFoundError("This QR code no longer exists.", "link_code_not_found")
        return row

    def redeem(
        self, code: str, device_name: str, now: datetime | None = None
    ) -> tuple[Account | None, tuple[PhoneLink, str, Person] | None]:
        """Use a code: the account to sign in as, or the student's new phone link and token."""
        now = now or utcnow()
        row = self.db.scalar(select(LinkCode).where(LinkCode.code_hash == _hash(code.strip())))
        if row is None or row.used_at is not None or row.expires_at < now:
            raise AuthenticationError(
                "This QR code was already used or has expired. Show a new one.",
                "link_code_invalid",
            )
        name = device_name.strip()[:80] or "Phone"
        row.used_at = now
        row.device_name = name
        shown_by = self.db.get(Account, row.shown_by) if row.shown_by else None

        if row.account_id is not None:
            account = self.db.get(Account, row.account_id)
            if account is None or not account.is_active:
                self.db.commit()
                raise AuthenticationError("This account is turned off.", "account_disabled")
            account.last_login_at = now
            self.db.commit()
            return account, None

        person = self.db.get(Person, row.person_id) if row.person_id else None
        if person is None or person.status != PersonStatus.ACTIVE:
            self.db.commit()
            raise AuthenticationError("This student cannot be linked now.", "student_not_active")
        token = secrets.token_urlsafe(32)
        link = PhoneLink(
            person_id=person.id,
            token_hash=_hash(token),
            name=name,
            created_by=shown_by.display_name if shown_by else None,
            created_at=now,
            last_seen_at=now,
        )
        self.db.add(link)
        self.db.commit()
        return None, (link, token, person)

    def sign_in(
        self, person: Person, device_name: str, now: datetime | None = None
    ) -> tuple[PhoneLink, str]:
        """Link a phone to a student who signed in with their own login (no QR code)."""
        if person.status != PersonStatus.ACTIVE:
            raise ForbiddenError("This student is turned off.", "student_not_active")
        now = now or utcnow()
        token = secrets.token_urlsafe(32)
        link = PhoneLink(
            person_id=person.id,
            token_hash=_hash(token),
            name=device_name.strip()[:80] or "Phone",
            created_by=None,  # their own login, not a mentor's QR code
            created_at=now,
            last_seen_at=now,
        )
        self.db.add(link)
        self.db.commit()
        return link, token

    # --------------------------------------------------------------- phones
    def student_for(
        self, token: str | None, now: datetime | None = None
    ) -> tuple[PhoneLink, Person]:
        """The student a phone is linked to, from its cookie."""
        link = (
            self.db.scalar(select(PhoneLink).where(PhoneLink.token_hash == _hash(token)))
            if token
            else None
        )
        if link is None:
            raise AuthenticationError("This phone is not linked to a student.", "phone_not_linked")
        person = self.db.get(Person, link.person_id)
        if person is None or person.status != PersonStatus.ACTIVE:
            raise ForbiddenError("This student is turned off.", "student_not_active")
        now = now or utcnow()
        if link.last_seen_at is None or now - link.last_seen_at > TOUCH_EVERY:
            link.last_seen_at = now
            self.db.commit()
        return link, person

    def phones(self, person_id: int) -> list[PhoneLink]:
        return list(
            self.db.scalars(
                select(PhoneLink)
                .where(PhoneLink.person_id == person_id)
                .order_by(PhoneLink.created_at)
            )
        )

    def unlink(self, person_id: int, link_id: int) -> None:
        link = self.db.get(PhoneLink, link_id)
        if link is None or link.person_id != person_id:
            raise NotFoundError("This phone is no longer linked.", "phone_not_found")
        self.db.delete(link)
        self.db.commit()
