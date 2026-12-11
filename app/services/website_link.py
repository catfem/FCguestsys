"""The workshop server's link to the team website (catfem/8806web, a Cloudflare Worker).

The workshop opens one WebSocket to the website (wss://<website>/api/hub/link) and keeps it open:
no open ports and no tunnel are needed, and it works behind the school's network. The website
sends calls through it (sign in, a personal page, a new password: services.website.WebsiteCalls)
and the workshop answers each one. It also sends the member cards' workshop status when it
changes, and the member cards people made for themselves (services.member_cards), which the
website keeps so they still open while the workshop is off. Accounts, passwords and records stay
here; the website keeps only its own sessions (an account number and session version each), the
status of member cards that show it, and the published cards with their photos.

The link signs in with a key both sides know: the workshop keeps it in its database, the website
as its WORKSHOP_KEY secret. Each connection proves it with an HMAC of the current time, so the
key itself never crosses the network.

Messages (JSON text frames):
  website → workshop   {"type": "call", "id": 7, "method": "login", "params": {...}}
  workshop → website   {"type": "result", "id": 7, "ok": true, "data": {...}}
                       {"type": "result", "id": 7, "ok": false, "status": 401,
                        "error": {"detail": "...", "code": "...", "params": {...}}}
                       {"type": "hello", "app": "fcguestsys", "version": "..."}
                       {"type": "cards", "cards": {"<card id>": {"state": "in", ...}}}
                       {"type": "profiles", "profiles": {"<card id>": {...}}, "all": [...]}
                         (in parts under PROFILES_PART bytes; the last part lists every card
                         id in "all", and the website drops the cards not in it)
  website → workshop   {"type": "need_photos", "hashes": ["<hash>", ...]}
  workshop → website   {"type": "photo", "hash": "<hash>", "data": "<base64 JPEG>"}
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus, InvalidURI

from app import __version__
from app.config import Settings
from app.models import utcnow
from app.security import LoginThrottle
from app.services.errors import ServiceError
from app.services.member_cards import photos_by_hash, published_cards, published_signature
from app.services.website import WebsiteCalls, WebsiteSettings, card_signature, card_statuses

logger = logging.getLogger(__name__)

PATH = "/api/hub/link"
RETRY_SECONDS = (5, 10, 30, 60)  # after a failed or dropped connection, longer each time
CARDS_EVERY = 30  # seconds between looks at the member cards' status
CARDS_REFRESH = 600  # the cards (hours this season) are sent again at least this often
PROFILES_PART = 200_000  # bytes of published cards per message (the website takes up to 1 MiB)
PHOTOS_PER_ASK = 50  # photos sent for one need_photos message
CARD_CALLS = frozenset({"card_save", "card_photo", "card_delete", "card_physical"})


def link_url(url: str) -> str:
    """https://site → wss://site/api/hub/link (http → ws, for a local test)."""
    url = url.rstrip("/")
    if url.startswith("https://"):
        return "wss://" + url[len("https://") :] + PATH
    if url.startswith("http://"):
        return "ws://" + url[len("http://") :] + PATH
    raise ValueError(f"Not a web address: {url!r}")


def auth_header(key: str, now: float | None = None) -> str:
    """`Workshop <unix time>.<HMAC-SHA256 of "8806-link:<time>" with the key, hex>`."""
    stamp = int(now if now is not None else time.time())
    signature = hmac.new(key.encode(), f"8806-link:{stamp}".encode(), hashlib.sha256)
    return f"Workshop {stamp}.{signature.hexdigest()}"


@dataclass
class LinkStatus:
    """What the admin panel shows about the link."""

    state: str = "off"  # off | connecting | connected | waiting (to try again)
    since: datetime | None = None
    error: str | None = None  # why the last try failed: key_refused, no_hub, unreachable, ...
    calls: int = 0  # calls answered since the server started
    last_call_at: datetime | None = None


class WebsiteLink:
    """Keeps the WebSocket to the website open while the link is turned on."""

    def __init__(
        self, session_factory: sessionmaker[Session], settings: Settings, throttle: LoginThrottle
    ) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self.throttle = throttle
        self.status = LinkStatus()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._cards_changed: asyncio.Event | None = None
        self._profiles_changed: asyncio.Event | None = None
        self._tasks: set[asyncio.Task] = set()

    # ------------------------------------------------------------ control
    def wake(self) -> None:
        """The settings changed: drop the connection and start again now. Any thread."""
        if self._loop is not None and self._wake is not None:
            self._loop.call_soon_threadsafe(self._wake.set)

    def cards_changed(self) -> None:
        """Someone turned their card's status on or off: send the cards now. Any thread."""
        if self._loop is not None and self._cards_changed is not None:
            self._loop.call_soon_threadsafe(self._cards_changed.set)

    def profiles_changed(self) -> None:
        """A member card was saved, taken down or put back: send the cards now. Any thread."""
        if self._loop is not None and self._profiles_changed is not None:
            self._loop.call_soon_threadsafe(self._profiles_changed.set)

    def _set(self, state: str, error: str | None = None) -> None:
        if state != self.status.state:
            self.status.since = utcnow()
        self.status.state = state
        self.status.error = error

    # ---------------------------------------------------------------- loop
    async def run(self) -> None:
        """Runs for the server's lifetime (cancelled when it stops)."""
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        self._cards_changed = asyncio.Event()
        self._profiles_changed = asyncio.Event()
        failures = 0
        while True:
            self._wake.clear()
            target = await run_in_threadpool(self._target)
            if target is None:
                self._set("off")
                failures = 0
                await self._wake.wait()
                continue
            url, key = target
            self._set("connecting", self.status.error)
            error = await self._connect(url, key)
            if error is None:  # the settings changed while connected
                failures = 0
                continue
            self._set("waiting", error)
            delay = RETRY_SECONDS[min(failures, len(RETRY_SECONDS) - 1)]
            failures += 1
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), delay)

    def _target(self) -> tuple[str, str] | None:
        with self.session_factory() as db:
            row = WebsiteSettings(db).get()
            return (row.url, row.key) if row is not None and row.enabled else None

    async def _connect(self, url: str, key: str) -> str | None:
        """One connection, until it drops (returns why) or the settings change (None)."""
        try:
            async with connect(
                link_url(url),
                additional_headers={"Authorization": auth_header(key)},
                user_agent_header=f"FCguestsys/{__version__}",
                open_timeout=20,
                ping_interval=25,
                ping_timeout=20,
                close_timeout=5,
                max_size=1 << 20,
            ) as ws:
                logger.info("Linked to the team website at %s", url)
                self._set("connected")
                return await self._session(ws)
        except InvalidStatus as exc:
            code = exc.response.status_code
            if code in (401, 403):
                logger.warning("The website at %s refused the workshop's key", url)
                return "key_refused"
            if code == 503:
                return "website_not_set_up"  # no WORKSHOP_KEY on the website yet
            if code in (404, 405, 426):
                return "no_hub"  # not the team website, or an old version of it
            return f"http_{code}"
        except ConnectionClosed:
            return "dropped"
        except (OSError, TimeoutError, InvalidHandshake, InvalidURI, ValueError) as exc:
            logger.info("Cannot reach the website at %s: %s", url, exc)
            return "unreachable"

    async def _session(self, ws: ClientConnection) -> str | None:
        await ws.send(json.dumps({"type": "hello", "app": "fcguestsys", "version": __version__}))
        receiver = asyncio.create_task(self._receive(ws))
        cards = asyncio.create_task(self._send_cards(ws))
        profiles = asyncio.create_task(self._send_profiles(ws))
        woken = asyncio.create_task(self._wake.wait())
        done, pending = await asyncio.wait(
            {receiver, cards, profiles, woken}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        if woken in done:
            await ws.close()
            return None
        for task in done:
            exc = task.exception()
            if exc is not None and not isinstance(exc, ConnectionClosed):
                logger.error("The website link stopped", exc_info=exc)
                return "error"
        return "dropped"

    async def _receive(self, ws: ClientConnection) -> None:
        async for raw in ws:
            try:
                message = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(message, dict):
                continue
            if message.get("type") == "call":
                task = asyncio.create_task(self._answer(ws, message))
            elif message.get("type") == "need_photos" and isinstance(message.get("hashes"), list):
                hashes = [h for h in message["hashes"][:PHOTOS_PER_ASK] if isinstance(h, str)]
                task = asyncio.create_task(self._send_photos(ws, hashes))
            else:
                continue
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _answer(self, ws: ClientConnection, message: dict[str, Any]) -> None:
        call_id = message.get("id")
        method = str(message.get("method") or "")
        params = message.get("params")
        reply: dict[str, Any] = {"type": "result", "id": call_id}
        try:
            if not isinstance(params, dict):
                raise TypeError("params")
            data = await run_in_threadpool(self._call, method, params)
            reply.update(ok=True, data=data)
            if method == "card":
                self.cards_changed()
            elif method in CARD_CALLS:
                self.profiles_changed()
        except ServiceError as exc:
            reply.update(ok=False, status=exc.status_code, error=exc.to_body())
        except (TypeError, ValueError):  # missing or wrong params (pydantic's errors too)
            reply.update(
                ok=False,
                status=422,
                error={"detail": "That request is not complete.", "code": "invalid_input"},
            )
        except Exception:
            logger.exception("The website's %r call failed", method)
            reply.update(
                ok=False,
                status=500,
                error={"detail": "The workshop server could not answer.", "code": "server_error"},
            )
        self.status.calls += 1
        self.status.last_call_at = utcnow()
        with contextlib.suppress(ConnectionClosed):
            await ws.send(json.dumps(reply))

    def _call(self, method: str, params: dict[str, Any]) -> Any:
        with self.session_factory() as db:
            return WebsiteCalls(db, self.settings, self.throttle).run(method, params)

    # ------------------------------------------------------------ member cards
    async def _send_cards(self, ws: ClientConnection) -> None:
        signature: Any = object()
        sent: dict | None = None
        sent_at = 0.0
        while True:
            self._cards_changed.clear()
            now_signature = await run_in_threadpool(self._card_signature)
            stale = time.monotonic() - sent_at > CARDS_REFRESH
            if now_signature != signature or stale:
                cards = await run_in_threadpool(self._card_statuses)
                if cards != sent or stale:
                    await ws.send(json.dumps({"type": "cards", "cards": cards}))
                    sent, sent_at = cards, time.monotonic()
                signature = now_signature
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._cards_changed.wait(), CARDS_EVERY)

    def _card_signature(self) -> Any:
        with self.session_factory() as db:
            return card_signature(db)

    def _card_statuses(self) -> dict:
        with self.session_factory() as db:
            return card_statuses(db, self.settings)

    # ------------------------------------------------------- published member cards
    async def _send_profiles(self, ws: ClientConnection) -> None:
        """Every published card when the link opens, and again whenever one changes."""
        signature: Any = object()
        while True:
            self._profiles_changed.clear()
            now_signature = await run_in_threadpool(self._profile_signature)
            if now_signature != signature:
                cards = await run_in_threadpool(self._published)
                for message in profile_messages(cards):
                    await ws.send(json.dumps(message, ensure_ascii=False))
                signature = now_signature
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._profiles_changed.wait(), CARDS_EVERY)

    async def _send_photos(self, ws: ClientConnection, hashes: list[str]) -> None:
        photos = await run_in_threadpool(self._photos, hashes)
        for photo_hash, data in photos.items():
            message = {"type": "photo", "hash": photo_hash, "data": base64.b64encode(data).decode()}
            with contextlib.suppress(ConnectionClosed):
                await ws.send(json.dumps(message))

    def _profile_signature(self) -> Any:
        with self.session_factory() as db:
            return published_signature(db)

    def _published(self) -> dict:
        with self.session_factory() as db:
            return published_cards(db)

    def _photos(self, hashes: list[str]) -> dict[str, bytes]:
        with self.session_factory() as db:
            return photos_by_hash(db, hashes)


def profile_messages(cards: dict[str, dict]) -> list[dict[str, Any]]:
    """The published cards in parts of about PROFILES_PART bytes; the last one lists them all."""
    messages: list[dict[str, Any]] = []
    part: dict[str, dict] = {}
    size = 0
    for card_id, card in cards.items():
        length = len(json.dumps(card, ensure_ascii=False).encode())
        if part and size + length > PROFILES_PART:
            messages.append({"type": "profiles", "profiles": part})
            part, size = {}, 0
        part[card_id] = card
        size += length
    messages.append({"type": "profiles", "profiles": part, "all": sorted(cards)})
    return messages
