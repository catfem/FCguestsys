"""Signing the admin panel in by scanning a QR code with the app (mentors and admins).

The sign-in page asks for a request: a one-time code for the QR code, and a secret that only
that page knows. A mentor's or admin's app, already signed in, scans the code, shows where the
request came from, and approves it. The page, asking every two seconds with its secret, is then
signed in as that account. Requests live in this process's memory for two minutes: nothing is
written to the database, and a restart just means showing a new code.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.models import Account
from app.services.errors import NotFoundError

REQUEST_SECONDS = 120
MAX_REQUESTS = 200  # pending at once; the oldest go first (anyone can ask for one)
PER_CLIENT = 5  # pending per address, so one visitor cannot push everyone else's out
PAYLOAD_PREFIX = "fcguestsys://signin?c="

# Enough to recognise the computer on the phone ("Chrome on Windows"); nothing more is kept.
_BROWSERS = [
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
]
_SYSTEMS = [
    ("Windows", "Windows"),
    ("Android", "Android"),
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Mac OS X", "macOS"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
]


def _hash(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def describe_browser(user_agent: str) -> tuple[str | None, str | None]:
    """The browser and system named in a User-Agent, e.g. ("Chrome", "Windows")."""
    browser = next((name for mark, name in _BROWSERS if mark in user_agent), None)
    system = next((name for mark, name in _SYSTEMS if mark in user_agent), None)
    return browser, system


@dataclass
class _Request:
    code_hash: bytes
    secret_hash: bytes
    expires: float
    browser: str | None
    system: str | None
    local: bool  # asked from the workshop network, not through the internet
    client: str = ""
    account_id: int | None = None
    session_version: int | None = None


@dataclass(frozen=True)
class NewRequest:
    id: str
    code: str
    secret: str
    expires_in: int

    @property
    def payload(self) -> str:
        return PAYLOAD_PREFIX + self.code


@dataclass(frozen=True)
class Approval:
    account_id: int
    session_version: int


class QrSignIns:
    """The pending requests (kept on app.state: the server is one process)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.requests: dict[str, _Request] = {}

    def _purge(self) -> None:
        now = self.clock()
        for key in [k for k, r in self.requests.items() if r.expires <= now]:
            del self.requests[key]

    def create(self, user_agent: str = "", local: bool = False, client: str = "") -> NewRequest:
        self._purge()
        theirs = [k for k, r in self.requests.items() if r.client == client]
        for key in theirs[: max(0, len(theirs) - PER_CLIENT + 1)]:
            del self.requests[key]
        while len(self.requests) >= MAX_REQUESTS:
            del self.requests[next(iter(self.requests))]
        request_id = secrets.token_urlsafe(12)
        code = secrets.token_urlsafe(16)  # 128 bits: not guessable
        secret = secrets.token_urlsafe(16)
        browser, system = describe_browser(user_agent)
        self.requests[request_id] = _Request(
            code_hash=_hash(code),
            secret_hash=_hash(secret),
            expires=self.clock() + REQUEST_SECONDS,
            browser=browser,
            system=system,
            local=local,
            client=client,
        )
        return NewRequest(request_id, code, secret, REQUEST_SECONDS)

    def _by_code(self, code: str) -> _Request:
        self._purge()
        wanted = _hash(code.strip().removeprefix(PAYLOAD_PREFIX))
        for request in self.requests.values():
            if hmac.compare_digest(request.code_hash, wanted) and request.account_id is None:
                return request
        raise NotFoundError(
            "This sign-in code has expired or is for another server. Show a new one.",
            "signin_expired",
        )

    def look(self, code: str) -> dict:
        """What the app shows before approving: which browser asked, and from where."""
        request = self._by_code(code)
        return {
            "browser": request.browser,
            "system": request.system,
            "local": request.local,
            "expires_in": max(0, round(request.expires - self.clock())),
        }

    def approve(self, code: str, account: Account) -> None:
        request = self._by_code(code)
        request.account_id = account.id
        request.session_version = account.session_version

    def collect(self, request_id: str, secret: str) -> Approval | bool | None:
        """The page's question: an Approval (and the request is used up), None while waiting,
        or False when it expired or the secret is wrong (the page shows a new code)."""
        self._purge()
        request = self.requests.get(request_id)
        if request is None or not hmac.compare_digest(request.secret_hash, _hash(secret)):
            return False
        if request.account_id is None:
            return None
        del self.requests[request_id]
        return Approval(request.account_id, request.session_version or 0)
