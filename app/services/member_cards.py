"""Member cards people make for themselves on the team website, and the physical cards they ask for.

A member card is the page an NFC pin or a QR code opens (the website's m/?u=<card id>). People
make theirs in the website's card maker while signed in with their account here; it is saved here
and goes live at once: the link (services.website_link) sends every published card to the website,
which keeps a copy so cards still open while the workshop server is off. Nobody approves a card
first, so an admin can take any card down (and put it back).

A card holds only what its owner typed in the maker, and the photo they chose to upload (cut
square and saved again as a JPEG, which drops the camera's details such as where it was taken).
Their name in the workshop, their face samples and their records never go on it.

People can also ask for a physical card of one of the kinds an admin sets up (each with its fee).
The admin panel lists who wants which and what it costs; nothing here records payments.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any
from urllib.parse import quote

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.models import (
    CardKind,
    MemberCard,
    Person,
    PersonStatus,
    PhysicalCard,
    WebsiteLink,
    utcnow,
)
from app.schemas import StudentCard, StudentPhysicalCard
from app.services.errors import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PayloadTooLargeError,
)

# The card's address, as the website's ID_RE (m/js/render.js): a-z, 0-9 and -, 2-32 long, not
# starting or ending with -. The website's own demo cards start with "demo".
CARD_ID = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])$")
RESERVED = re.compile(r"^(demo|admin|api|make|index|test)(-|$)")

# What the website's card maker (m/make.html) allows; see STYLES and LINKS in m/js/render.js.
STYLES = ("drawing", "y2k", "blueprint", "pit", "card")
AVATARS = ("monogram", "cat", "crest", "photo")
LINK_TYPES = (
    "instagram",
    "threads",
    "line",
    "discord",
    "github",
    "x",
    "facebook",
    "youtube",
    "tiktok",
    "email",
    "phone",
    "web",
)
LIMITS = {"nickname": 24, "name": 48, "role": 48, "pronouns": 20, "bio": 220}
MAX_LINKS = 12
MAX_MORE = 6

PHOTO_BYTES = 1_500_000  # the upload (the maker sends a JPEG of about 100 kB)
PHOTO_SIDE = 512  # the saved photo: square, at most this many pixels a side
PHOTO_MIN_SIDE = 64
PHOTO_MAX_SIDE = 6000  # read from the JPEG's header before decoding it

FEE_MAX = 100_000


def _invalid(message: str) -> InvalidInputError:
    return InvalidInputError(message, "card_invalid")


def _text(value: Any, limit: int) -> str:
    if value is None:
        return ""
    if isinstance(value, int | float) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        raise _invalid("A card's text must be text.")
    value = " ".join(value.split()) if limit <= 60 else value.strip()
    if len(value) > limit:
        raise _invalid(f"A card's text is longer than {limit} characters.")
    return value


def _pair(value: Any, limit: int) -> str | dict[str, str] | None:
    """A string, or {en, zh}: as the website's entries (one language becomes a plain string)."""
    if isinstance(value, dict):
        en = _text(value.get("en"), limit)
        zh = _text(value.get("zh"), limit)
        return {"en": en, "zh": zh} if en and zh else en or zh or None
    return _text(value, limit) or None


def clean_card(data: Any) -> dict[str, Any]:
    """The card as the website shows it, checked: unknown fields are left out, too-long text and
    unknown link types are refused. The website escapes everything and checks each link again."""
    if not isinstance(data, dict):
        raise _invalid("The card is not complete.")
    out: dict[str, Any] = {}
    nickname = _text(data.get("nickname"), LIMITS["nickname"])
    if not nickname:
        raise _invalid("A card needs a nickname.")
    out["nickname"] = nickname
    for key in ("name", "role", "bio"):
        value = _pair(data.get(key), LIMITS[key])
        if value:
            out[key] = value
    pronouns = _text(data.get("pronouns"), LIMITS["pronouns"])
    if pronouns:
        out["pronouns"] = pronouns
    since = data.get("since")
    if since not in (None, ""):
        try:
            since = int(since)
        except (TypeError, ValueError):
            raise _invalid("The year you joined is not a year.") from None
        if not 1990 < since < 2100:
            raise _invalid("The year you joined is not a year.")
        out["since"] = since
    style = data.get("style") or "drawing"
    if style not in STYLES:
        raise _invalid("That card style does not exist.")
    out["style"] = style
    avatar = data.get("avatar") or "monogram"
    if avatar not in AVATARS:
        raise _invalid("That picture does not exist.")
    out["avatar"] = avatar

    links = data.get("links") or []
    if not isinstance(links, list) or len(links) > MAX_LINKS:
        raise _invalid(f"A card has at most {MAX_LINKS} links.")
    clean_links = []
    for link in links:
        if not isinstance(link, dict) or link.get("type") not in LINK_TYPES:
            raise _invalid("That kind of link is not on the list.")
        value = _text(link.get("value"), 200)
        if not value:
            continue
        item = {"type": link["type"], "value": value}
        label = _text(link.get("label"), 40) if link["type"] == "web" else ""
        if label:
            item["label"] = label
        clean_links.append(item)
    if clean_links:
        out["links"] = clean_links

    more = data.get("more") or []
    if not isinstance(more, list) or len(more) > MAX_MORE:
        raise _invalid(f"A card has at most {MAX_MORE} extra lines.")
    clean_more = []
    for row in more:
        if not isinstance(row, dict):
            raise _invalid("The card is not complete.")
        label, value = _pair(row.get("label"), 40), _pair(row.get("value"), 120)
        if label and value:
            clean_more.append({"label": label, "value": value})
    if clean_more:
        out["more"] = clean_more
    return out


def check_card_id(card_id: Any) -> str:
    card_id = str(card_id or "").strip().lower()
    if not CARD_ID.match(card_id):
        raise _invalid(
            "A card's link name uses a-z, 0-9 and -, 2-32 long, not starting or ending with -."
        )
    if RESERVED.match(card_id):
        raise ConflictError(
            f"The member card {card_id} is someone else's.", "card_id_taken", card_id=card_id
        )
    return card_id


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) from a JPEG's frame header, without decoding it, or None."""
    if data[:2] != b"\xff\xd8":
        return None
    at = 2
    while at + 9 <= len(data):
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        if marker == 0xFF:
            at += 1
            continue
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            at += 2
            continue
        length = int.from_bytes(data[at + 2 : at + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height = int.from_bytes(data[at + 5 : at + 7], "big")
            width = int.from_bytes(data[at + 7 : at + 9], "big")
            return width, height
        at += 2 + length
    return None


def card_photo(data: bytes) -> bytes:
    """An uploaded photo cut square from its middle, at most PHOTO_SIDE pixels, saved again as
    a JPEG (so nothing of the original file but its pixels is kept). JPEG only, as the maker
    sends."""
    if len(data) > PHOTO_BYTES:
        raise PayloadTooLargeError("That photo is too large.", "image_too_large")
    size = jpeg_size(data)
    if size is None or min(size) < PHOTO_MIN_SIDE or max(size) > PHOTO_MAX_SIDE:
        raise InvalidInputError("That photo can't be used. Try another one.", "card_photo_invalid")
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise InvalidInputError("That photo can't be used. Try another one.", "card_photo_invalid")
    height, width = image.shape[:2]
    side = min(height, width)
    top, left = (height - side) // 2, (width - side) // 2
    image = image[top : top + side, left : left + side]
    if side > PHOTO_SIDE:
        image = cv2.resize(image, (PHOTO_SIDE, PHOTO_SIDE), interpolation=cv2.INTER_AREA)
    ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:  # pragma: no cover - only fails on invalid arrays
        raise InvalidInputError("That photo can't be used. Try another one.", "card_photo_invalid")
    return buffer.tobytes()


def kind_out(kind: CardKind) -> dict[str, Any]:
    return {
        "id": kind.id,
        "name": {"en": kind.name_en, "zh": kind.name_zh or kind.name_en},
        "fee": kind.fee,
        "note": {"en": kind.note_en, "zh": kind.note_zh or kind.note_en},
        "active": kind.active,
    }


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() + "Z" if moment else None


class MemberCards:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------ one person's
    def of(self, person: Person) -> MemberCard | None:
        return self.db.scalar(select(MemberCard).where(MemberCard.person_id == person.id))

    def _own(self, person: Person) -> MemberCard:
        card = self.of(person)
        if card is None:
            raise NotFoundError("Make your member card first.", "no_member_card")
        return card

    def mine(self, person: Person) -> dict[str, Any]:
        """What the card maker and the account page show the card's owner."""
        card = self.of(person)
        kind = (
            self.db.get(CardKind, card.physical_kind_id) if card and card.physical_kind_id else None
        )
        return {
            "id": person.card_id,
            "show": bool(person.card_status),
            "card": json.loads(card.data) if card else None,
            "photo": card.photo_hash if card else None,
            "hidden": bool(card and card.hidden),
            "physical": (
                {
                    "kind": kind_out(kind),
                    "state": str(card.physical_state),
                    "since": _iso(card.physical_at),
                }
                if card and kind and card.physical_state
                else None
            ),
            "kinds": [kind_out(k) for k in self.kinds(active_only=True)],
        }

    def for_app(self, person: Person) -> StudentCard | None:
        """What the app's home screen shows of their card; None while no website is linked."""
        link = self.db.get(WebsiteLink, 1)
        if link is None or not link.enabled:
            return None
        site = link.url.rstrip("/")
        out = StudentCard(make_url=f"{site}/account/?next=card")
        card = self.of(person)
        if card is None:
            return out
        out.url = f"{site}/m/?u={quote(person.card_id or '')}"
        out.nickname = json.loads(card.data).get("nickname")
        out.hidden = card.hidden
        kind = self.db.get(CardKind, card.physical_kind_id) if card.physical_kind_id else None
        if kind is not None and card.physical_state is not None:
            out.physical = StudentPhysicalCard(
                name_en=kind.name_en,
                name_zh=kind.name_zh or kind.name_en,
                fee=kind.fee,
                state=card.physical_state,
            )
        return out

    def save(self, person: Person, card_id: Any, data: Any) -> MemberCard:
        """Save their card (live at once). The link name is chosen once: an NFC tag may already
        open it, so after that only an admin changes it (the person's page)."""
        clean = clean_card(data)
        if not person.card_id:
            wanted = check_card_id(card_id)
            taken = self.db.scalar(select(Person.id).where(Person.card_id == wanted))
            if taken is not None:
                raise ConflictError(
                    f"The member card {wanted} is someone else's.", "card_id_taken", card_id=wanted
                )
            person.card_id = wanted
        card = self.of(person)
        now = utcnow()
        if card is None:
            card = MemberCard(person_id=person.id, created_at=now)
            self.db.add(card)
        card.data = json.dumps(clean, ensure_ascii=False, separators=(",", ":"))
        card.updated_at = now
        self.db.commit()
        return card

    def set_photo(self, person: Person, data: bytes | None) -> MemberCard:
        card = self._own(person)
        if data is None:
            card.photo, card.photo_hash = None, None
        else:
            photo = card_photo(data)
            card.photo, card.photo_hash = photo, hashlib.sha256(photo).hexdigest()[:32]
        card.updated_at = utcnow()
        self.db.commit()
        return card

    def delete(self, person: Person) -> None:
        """Their card stops showing. Its link name stays theirs: a tag can't open someone else's."""
        card = self._own(person)
        self.db.delete(card)
        self.db.commit()

    def want_physical(self, person: Person, kind_id: int | None) -> MemberCard:
        """Ask for a physical card of a kind (or say they don't need one), until it is made."""
        card = self._own(person)
        current = card.physical_kind_id if card.physical_state else None
        if kind_id == current:
            return card
        if card.physical_state in (PhysicalCard.MADE, PhysicalCard.HANDED_OVER):
            raise ConflictError(
                "Your physical card is already made. Ask a mentor to change it.",
                "card_already_made",
            )
        if kind_id is None:
            card.physical_kind_id, card.physical_state, card.physical_at = None, None, None
        else:
            kind = self.db.get(CardKind, kind_id) if isinstance(kind_id, int) else None
            if kind is None or not kind.active:
                raise NotFoundError("That kind of card is not offered.", "card_kind_unknown")
            card.physical_kind_id = kind.id
            card.physical_state = PhysicalCard.WANTED
            card.physical_at = utcnow()
        self.db.commit()
        return card

    # ------------------------------------------------------------------ admins
    def overview(self) -> dict[str, Any]:
        """Every card, who wants which physical card and what the wanted ones cost."""
        kinds = {k.id: k for k in self.kinds()}
        rows = self.db.execute(
            select(MemberCard, Person).join(Person, Person.id == MemberCard.person_id)
        ).all()
        cards = []
        totals: dict[str, int] = {"cards": 0, "hidden": 0, "wanted": 0, "made": 0, "handed_over": 0}
        owed = 0  # fees of physical cards asked for and not yet handed over
        for card, person in rows:
            kind = kinds.get(card.physical_kind_id) if card.physical_state else None
            totals["cards"] += 1
            totals["hidden"] += int(card.hidden)
            if kind is not None:
                totals[str(card.physical_state)] += 1
                if card.physical_state != PhysicalCard.HANDED_OVER:
                    owed += kind.fee
            data = json.loads(card.data)
            cards.append(
                {
                    "person_id": person.id,
                    "full_name": person.full_name,
                    "role": str(person.role) if person.role else None,
                    "subteam": str(person.subteam) if person.subteam else None,
                    "status": str(person.status),
                    "card_id": person.card_id,
                    "nickname": data.get("nickname", ""),
                    "style": data.get("style", "drawing"),
                    "has_photo": card.photo_hash is not None,
                    "hidden": card.hidden,
                    "physical": (
                        {
                            "kind_id": kind.id,
                            "kind": kind_out(kind)["name"],
                            "fee": kind.fee,
                            "state": str(card.physical_state),
                            "since": _iso(card.physical_at),
                        }
                        if kind is not None
                        else None
                    ),
                    "updated_at": _iso(card.updated_at),
                }
            )
        cards.sort(key=lambda c: (c["physical"] is None, c["full_name"].lower()))
        return {
            "cards": cards,
            "kinds": [kind_out(k) for k in kinds.values()],
            "totals": {**totals, "fees_open": owed},
        }

    def card_of(self, person_id: int) -> MemberCard:
        card = self.db.scalar(select(MemberCard).where(MemberCard.person_id == person_id))
        if card is None:
            raise NotFoundError("This person has no member card.", "no_member_card")
        return card

    def set_hidden(self, person_id: int, hidden: bool) -> MemberCard:
        card = self.card_of(person_id)
        card.hidden = hidden
        card.hidden_at = utcnow() if hidden else None
        self.db.commit()
        return card

    def set_physical(self, person_id: int, state: PhysicalCard | None) -> MemberCard:
        """Mentors mark a physical card made or handed over (or back to wanted, or cancel it)."""
        card = self.card_of(person_id)
        if card.physical_kind_id is None:
            raise NotFoundError("No physical card was asked for.", "card_kind_unknown")
        if state is None:
            card.physical_kind_id, card.physical_state, card.physical_at = None, None, None
        elif state != card.physical_state:
            card.physical_state, card.physical_at = state, utcnow()
        self.db.commit()
        return card

    def photo(self, person_id: int) -> bytes | None:
        card = self.db.scalar(
            select(MemberCard)
            .options(undefer(MemberCard.photo))
            .where(MemberCard.person_id == person_id)
        )
        return card.photo if card else None

    # ------------------------------------------------------------------- kinds
    def kinds(self, active_only: bool = False) -> list[CardKind]:
        query = select(CardKind).order_by(CardKind.position, CardKind.id)
        if active_only:
            query = query.where(CardKind.active.is_(True))
        return list(self.db.scalars(query))

    def save_kind(self, kind_id: int | None, values: dict[str, Any]) -> CardKind:
        if kind_id is None:
            kind = CardKind(position=len(self.kinds()))
            self.db.add(kind)
        else:
            kind = self.db.get(CardKind, kind_id)
            if kind is None:
                raise NotFoundError("That kind of card is not offered.", "card_kind_unknown")
        for key, value in values.items():
            setattr(kind, key, value)
        self.db.commit()
        return kind


# ------------------------------------------------------------ for the website link
def published_signature(db: Session) -> tuple:
    """Changes whenever the published cards might."""
    rows = db.execute(
        select(
            MemberCard.id, MemberCard.updated_at, MemberCard.hidden, Person.card_id, Person.status
        )
        .join(Person, Person.id == MemberCard.person_id)
        .order_by(MemberCard.id)
    ).all()
    return tuple(tuple(r) for r in rows)


def published_cards(db: Session) -> dict[str, dict[str, Any]]:
    """Every card the website shows: {card id: the card, with "photo": its hash or absent}.
    Taken-down cards and turned-off people's cards are left out."""
    rows = db.execute(
        select(MemberCard, Person.card_id)
        .join(Person, Person.id == MemberCard.person_id)
        .where(
            MemberCard.hidden.is_(False),
            Person.card_id.is_not(None),
            Person.status == PersonStatus.ACTIVE,
        )
    ).all()
    cards: dict[str, dict[str, Any]] = {}
    for card, card_id in rows:
        body = json.loads(card.data)
        if card.photo_hash:
            body["photo"] = card.photo_hash
        cards[card_id] = body
    return cards


def photos_by_hash(db: Session, hashes: list[str]) -> dict[str, bytes]:
    """The published photos with these hashes."""
    if not hashes:
        return {}
    rows = db.execute(
        select(MemberCard.photo_hash, MemberCard.photo)
        .join(Person, Person.id == MemberCard.person_id)
        .where(
            MemberCard.photo_hash.in_(hashes),
            MemberCard.hidden.is_(False),
            Person.status == PersonStatus.ACTIVE,
        )
    ).all()
    return {h: photo for h, photo in rows if photo}
