"""What the team website asks the workshop server, through the link (services.website_link).

The website (catfem/8806web, a Cloudflare Worker) has no accounts of its own: people sign in there
with their account on this server, and their personal page shows what the app's student mode
shows (their hours, visits, points, classes, the mentors' announcements and their messages).
Every call after signing in names the account and the session version the website holds, so a
changed password, a turned-off account or a turned-off student ends the website's session too.

Faces never go to the website. Nor does anything about anyone but the person signed in, apart
from how many people are in, the member-card status of people who turned it on, and the member
cards people made for themselves (services.member_cards), which are public pages.
"""

from __future__ import annotations

import base64
import binascii
import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    AccessEvent,
    Account,
    Direction,
    Person,
    PersonStatus,
    Role,
    WebsiteLink,
    utcnow,
)
from app.schemas import AbsenceIn, MessageOut
from app.security import LoginThrottle
from app.services.accounts import AccountService, is_placeholder
from app.services.announcements import Announcements
from app.services.classes import Absences
from app.services.errors import (
    AuthenticationError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
    RateLimitedError,
)
from app.services.member_cards import MemberCards
from app.services.messages import MessageService
from app.services.student import StudentRecords
from app.services.team import site_status

DEFAULT_URL = "https://8806web.ctze.workers.dev"
CARD_ID = r"^[a-z0-9-]{2,32}$"  # a member card's ID, as in the website's m/?u=<id>


def _iso(moment: datetime | None) -> str | None:
    return moment.replace(tzinfo=UTC).isoformat() if moment else None


def account_out(account: Account) -> dict[str, Any]:
    return {
        "id": account.id,
        "version": account.session_version,
        "username": account.username,
        "display_name": account.display_name,
        "role": str(account.role),
        "must_change_password": account.must_change_password,
    }


def _dump(model) -> Any:
    if isinstance(model, list):
        return [item.model_dump(mode="json") for item in model]
    return model.model_dump(mode="json")


class WebsiteCalls:
    """One call from the website: `run(method, params)` returns JSON or raises a ServiceError."""

    METHODS = frozenset(
        {
            "login",
            "me",
            "calendar",
            "visits",
            "password",
            "username",
            "absence",
            "absence_remove",
            "card",
            "card_mine",
            "card_save",
            "card_photo",
            "card_delete",
            "card_physical",
            "messages",
            "message",
        }
    )

    def __init__(self, db: Session, settings: Settings, throttle: LoginThrottle) -> None:
        self.db = db
        self.settings = settings
        self.throttle = throttle
        self.accounts = AccountService(db, settings)

    def run(self, method: str, params: dict[str, Any]) -> Any:
        if method not in self.METHODS:
            raise NotFoundError(f"Unknown call {method!r}.", "unknown_call")
        return getattr(self, method)(**params)

    # ------------------------------------------------------------- sessions
    def _account(self, account: int, version: int, *, password_first: bool = True) -> Account:
        """The account the website's session belongs to, if that session still counts."""
        row = self.db.get(Account, account) if isinstance(account, int) else None
        if row is None or not row.is_active or row.session_version != version:
            raise AuthenticationError("Sign in again.", "session_ended")
        self.accounts.can_sign_in(row)
        if password_first and row.must_change_password:
            raise ForbiddenError(
                "Change your temporary password first.", "password_change_required"
            )
        return row

    def _person(self, account: Account) -> Person:
        person = self.db.get(Person, account.person_id) if account.person_id else None
        if person is None:
            raise NotFoundError("This login has no workshop record.", "no_workshop_record")
        return person

    # ---------------------------------------------------------------- calls
    def login(self, username: str, password: str, client: str = "") -> dict[str, Any]:
        """Check a username and password typed on the website. Wrong passwords are throttled per
        visitor address and username: a whole school can share one address (the website also
        limits wrong passwords per address, across usernames)."""
        username = str(username)[:80].strip()
        key = f"web:{client or 'unknown'}:{username.lower()}"
        if self.throttle.is_blocked(key):
            raise RateLimitedError("Too many attempts. Try again later.")
        account = self.accounts.authenticate(username, str(password)[:200])
        if account is None:
            self.throttle.record_failure(key)
            raise AuthenticationError("Invalid username or password", "invalid_credentials")
        # The first admin's password from .env only ever works on the workshop network.
        if account.must_change_password and is_placeholder(str(password)):
            raise ForbiddenError(
                "This account still has its first password from the server's settings. Sign in "
                "on the workshop network and choose a new password there first.",
                "placeholder_password_remote",
            )
        self.accounts.can_sign_in(account)
        self.throttle.reset(key)
        return {"account": account_out(account)}

    def me(self, account: int, version: int) -> dict[str, Any]:
        """Everything the personal page shows, in one answer (the website keeps no copy)."""
        row = self._account(account, version)
        now = utcnow()
        out: dict[str, Any] = {
            "account": account_out(row),
            "team": _dump(site_status(self.db, self.settings, now)),
            "timezone": self.settings.timezone,
            "updated_at": _iso(now),
            "person": None,
        }
        person = self.db.get(Person, row.person_id) if row.person_id else None
        if person is None:
            return out
        records = StudentRecords(self.db, self.settings, person)
        student = person.role == Role.STUDENT
        out["person"] = {
            "id": person.id,
            "full_name": person.full_name,
            "member_id": person.member_id,
            "subteam": str(person.subteam) if person.subteam else None,
            "role": str(person.role) if person.role else None,
            "is_inside": person.is_inside,
            "card": self._card_summary(person),
        }
        out["home"] = _dump(records.home(now))
        out["hours"] = _dump(records.hours(now))
        out["visits"] = _dump(records.visits(now=now))
        out["points"] = _dump(records.points(now))
        out["calendar"] = _dump(records.calendar(now=now))
        if student:
            out["classes"] = _dump(records.classes(now))
            out["announcements"] = _dump(Announcements(self.db, self.settings).for_student(person))
        return out

    def calendar(self, account: int, version: int, month: str) -> dict[str, Any]:
        person = self._person(self._account(account, version))
        return _dump(StudentRecords(self.db, self.settings, person).calendar(str(month)))

    def visits(self, account: int, version: int, before: str) -> dict[str, Any]:
        person = self._person(self._account(account, version))
        try:
            moment = datetime.fromisoformat(str(before))
        except ValueError:
            raise InvalidInputError("That is not a time.", "invalid_input") from None
        if moment.tzinfo is not None:
            moment = moment.astimezone(UTC).replace(tzinfo=None)
        return _dump(StudentRecords(self.db, self.settings, person).visits(before=moment))

    def password(self, account: int, version: int, current: str, new: str) -> dict[str, Any]:
        """Change your password. Every other session ends; the website keeps this one."""
        row = self._account(account, version, password_first=False)
        row = self.accounts.change_password(row, str(current), str(new))
        return {"account": account_out(row)}

    def username(self, account: int, version: int, username: str, password: str):
        row = self._account(account, version)
        row = self.accounts.change_username(row, str(username), str(password))
        return {"account": account_out(row)}

    def absence(self, account: int, version: int, day: str, reason: str = "") -> dict[str, Any]:
        """ "I can't come" on a day, as in the app."""
        person = self._person(self._account(account, version))
        body = AbsenceIn.model_validate({"day": day, "reason": reason})
        return _dump(Absences(self.db, self.settings).add(person, body.day, body.reason))

    def absence_remove(self, account: int, version: int, absence: int) -> dict[str, Any]:
        person = self._person(self._account(account, version))
        Absences(self.db, self.settings).remove(person, int(absence))
        return {"removed": int(absence)}

    def messages(self, account: int, version: int) -> dict[str, Any]:
        """Their conversation with the mentors, oldest first, as in the app (the mentors' answers
        count as read once shown)."""
        person = self._person(self._account(account, version))
        items = MessageService(self.db, self.settings).for_student(person)
        return {"messages": [_dump(MessageOut.model_validate(m)) for m in items]}

    def message(self, account: int, version: int, body: str) -> dict[str, Any]:
        """A message to the mentors, as from the app."""
        person = self._person(self._account(account, version))
        sent = MessageService(self.db, self.settings).student_sends(person, str(body)[:4000])
        return _dump(MessageOut.model_validate(sent))

    def card(self, account: int, version: int, show: bool) -> dict[str, Any]:
        """Whether their member card may show if they are in the workshop (their choice)."""
        person = self._person(self._account(account, version))
        if not person.card_id:
            raise NotFoundError("No member card is set up for you yet.", "no_member_card")
        person.card_status = bool(show)
        self.db.commit()
        return {"card": self._card_summary(person)}

    def _card_summary(self, person: Person) -> dict[str, Any] | None:
        """The account page's "Your member card": its link, whether it shows the workshop status,
        whether they made it here (and an admin took it down), and the physical card they want."""
        mine = MemberCards(self.db).mine(person)
        if not mine["id"] and mine["card"] is None:
            return {"id": None, "made": False, "kinds": mine["kinds"]}
        return {
            "id": mine["id"],
            "show": mine["show"],
            "made": mine["card"] is not None,
            "nickname": (mine["card"] or {}).get("nickname"),
            "hidden": mine["hidden"],
            "physical": mine["physical"],
            "kinds": mine["kinds"],
        }

    # Member cards they make themselves (services.member_cards). Each answer is what card_mine
    # gives, so the page shows what was saved; the website also takes "published" to show the
    # card at once.
    def card_mine(self, account: int, version: int) -> dict[str, Any]:
        person = self._person(self._account(account, version))
        return MemberCards(self.db).mine(person)

    def _mine(self, person: Person) -> dict[str, Any]:
        out = MemberCards(self.db).mine(person)
        visible = (
            out["card"] is not None and not out["hidden"] and person.status == PersonStatus.ACTIVE
        )
        out["published"] = (
            {**out["card"], **({"photo": out["photo"]} if out["photo"] else {})}
            if visible
            else None
        )
        return out

    def card_save(self, account: int, version: int, card: dict, card_id: str = "") -> dict:
        person = self._person(self._account(account, version))
        MemberCards(self.db).save(person, card_id, card)
        return self._mine(person)

    def card_photo(self, account: int, version: int, photo: str | None) -> dict[str, Any]:
        """A new photo (a base64 JPEG, cut square and saved again here), or none (null)."""
        person = self._person(self._account(account, version))
        data = None
        if photo is not None:
            try:
                data = base64.b64decode(str(photo), validate=True)
            except (binascii.Error, ValueError):
                raise InvalidInputError(
                    "That photo can't be used. Try another one.", "card_photo_invalid"
                ) from None
        MemberCards(self.db).set_photo(person, data)
        return self._mine(person)

    def card_delete(self, account: int, version: int) -> dict[str, Any]:
        person = self._person(self._account(account, version))
        MemberCards(self.db).delete(person)
        return self._mine(person)

    def card_physical(self, account: int, version: int, kind: int | None) -> dict[str, Any]:
        """The physical card they want (a kind's number), or None: they don't need one."""
        person = self._person(self._account(account, version))
        MemberCards(self.db).want_physical(person, kind if isinstance(kind, int) else None)
        return self._mine(person)


# ------------------------------------------------------------------ member cards
def card_signature(db: Session) -> tuple:
    """Changes whenever a card's status might: who opted in, who is in, the newest event."""
    rows = db.execute(
        select(Person.id, Person.card_id, Person.is_inside, Person.status)
        .where(Person.card_id.is_not(None), Person.card_status.is_(True))
        .order_by(Person.id)
    ).all()
    latest = db.scalar(select(func.max(AccessEvent.id))) if rows else None
    return tuple(tuple(r) for r in rows), latest


def card_statuses(db: Session, settings: Settings, now: datetime | None = None) -> dict:
    """What each opted-in member's card may show: in or out, since when, hours this season.

    The website's member card (m/js/status.js) reads it as
    {"state": "in" | "out", "since": ISO, "lastIn"?: ISO, "hours"?: number}.
    """
    now = now or utcnow()
    people = db.scalars(
        select(Person).where(
            Person.card_id.is_not(None),
            Person.card_status.is_(True),
            Person.status == PersonStatus.ACTIVE,
        )
    ).all()
    cards: dict[str, dict[str, Any]] = {}
    for person in people:
        records = StudentRecords(db, settings, person)
        last = records.last_passage()
        if last is None:
            continue
        status: dict[str, Any] = {
            "state": "in" if person.is_inside else "out",
            "since": _iso(last.at),
            "hours": round(records.hours(now).season / 3600),
        }
        if not person.is_inside:
            entry = db.scalar(
                select(func.max(AccessEvent.created_at)).where(
                    AccessEvent.person_id == person.id,
                    AccessEvent.granted.is_(True),
                    AccessEvent.direction == Direction.IN,
                )
            )
            if entry is not None:
                status["lastIn"] = _iso(entry)
        cards[person.card_id] = status
    return cards


# ---------------------------------------------------------------- the link's row
class WebsiteSettings:
    """The link's address, key and on/off switch (one row, see models.WebsiteLink)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self) -> WebsiteLink | None:
        return self.db.get(WebsiteLink, 1)

    def save(self, url: str, enabled: bool) -> WebsiteLink:
        url = url.strip().rstrip("/")
        if not url.startswith(("https://", "http://")) or len(url) > 255 or " " in url:
            raise InvalidInputError(
                "Give the website's address, starting with https://.", "website_url"
            )
        row = self.get()
        if row is None:
            row = WebsiteLink(id=1, url=url, key=new_key(), enabled=enabled)
            self.db.add(row)
        else:
            row.url = url
            row.enabled = enabled
        self.db.commit()
        return row

    def new_key(self) -> WebsiteLink:
        row = self.get()
        if row is None:
            raise NotFoundError("Set up the website link first.", "website_not_set_up")
        row.key = new_key()
        self.db.commit()
        return row


def new_key() -> str:
    """The key the workshop signs in to the website with (WORKSHOP_KEY there)."""
    return secrets.token_urlsafe(32)
