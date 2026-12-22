"""Member cards people make for themselves on the team website (services.member_cards), the
physical cards they ask for, and what the website gets of them through the link."""

from __future__ import annotations

import asyncio
import base64
import csv
import io
import json
import zipfile

import cv2
import numpy as np
import pytest
from websockets.asyncio.server import serve

from app.models import Person, PersonStatus, WebsiteLink
from app.services.member_cards import (
    clean_card,
    jpeg_size,
    photos_by_hash,
    published_cards,
)
from app.services.website_link import PROFILES_PART, profile_messages
from tests.conftest import GREEN
from tests.test_accounts import _sign_in_new, second_client
from tests.test_website_link import NEW_PASSWORD, _link_for, calls, error_code, ready_student

CARD = {
    "nickname": "Bolt",
    "name": {"en": "Amy Lin", "zh": "林艾美"},
    "role": "Driver",
    "since": "2025",
    "bio": {"en": "Hi!", "zh": ""},
    "style": "pit",
    "avatar": "photo",
    "links": [
        {"type": "instagram", "value": "@amy.lin"},
        {"type": "web", "value": "amy.dev", "label": "Portfolio"},
        {"type": "github", "value": ""},
    ],
    "more": [{"label": "Favourite part", "value": "Swerve"}, {"label": "", "value": "x"}],
    "extra": "dropped",
}


def jpeg(width=900, height=600, color=(40, 90, 200)) -> bytes:
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image[:] = color
    return cv2.imencode(".jpg", image)[1].tobytes()


def session_of(account) -> dict:
    return {"account": account["id"], "version": account["version"]}


def test_a_card_is_checked_like_the_websites_maker():
    card = clean_card(CARD)
    assert card == {
        "nickname": "Bolt",
        "name": {"en": "Amy Lin", "zh": "林艾美"},
        "role": "Driver",
        "bio": "Hi!",
        "since": 2025,
        "style": "pit",
        "avatar": "photo",
        "links": [
            {"type": "instagram", "value": "@amy.lin"},
            {"type": "web", "value": "amy.dev", "label": "Portfolio"},
        ],
        "more": [{"label": "Favourite part", "value": "Swerve"}],
    }
    for bad in (
        {},
        {"nickname": "x" * 25},
        {"nickname": "A", "style": "neon"},
        {"nickname": "A", "avatar": "avatars/x.png"},
        {"nickname": "A", "links": [{"type": "javascript", "value": "x"}]},
        {"nickname": "A", "links": [{"type": "web", "value": "x"}] * 13},
        {"nickname": "A", "since": "soon"},
        {"nickname": "A", "bio": ["not", "text"]},
    ):
        with pytest.raises(Exception) as caught:
            clean_card(bad)
        assert caught.value.code == "card_invalid"


def test_students_make_their_card_and_it_goes_live(admin_client):
    _, account = ready_student(admin_client)
    website = calls(admin_client)
    me = session_of(account)
    assert website.run("card_mine", me)["card"] is None
    assert error_code(lambda: website.run("card_photo", {**me, "photo": None})) == "no_member_card"
    # The link name: their own choice, checked, never someone else's or the website's demo cards.
    for taken in ("demo", "demo-y2k", "-bad", "a"):
        assert error_code(
            lambda taken=taken: website.run("card_save", {**me, "card_id": taken, "card": CARD})
        ) in ("card_invalid", "card_id_taken")
    other = ready_student(admin_client, GREEN, name="Bo Chen")[0]
    admin_client.patch(f"/api/admin/people/{other['id']}", json={"card_id": "bo"})
    saved = {**me, "card_id": "bo", "card": CARD}
    assert error_code(lambda: website.run("card_save", saved)) == "card_id_taken"

    out = website.run("card_save", {**me, "card_id": "Bolt", "card": CARD})
    assert out["id"] == "bolt" and out["card"]["nickname"] == "Bolt"
    assert out["published"]["style"] == "pit" and "photo" not in out["published"]
    # Once chosen, the link name stays (an NFC tag may open it); the card itself can change.
    again = website.run("card_save", {**me, "card_id": "else", "card": {**CARD, "nickname": "B"}})
    assert again["id"] == "bolt" and again["card"]["nickname"] == "B"
    db = admin_client.app.state.session_factory()
    assert published_cards(db)["bolt"]["nickname"] == "B"

    page = website.run("me", me)["person"]["card"]
    assert page["made"] and page["nickname"] == "B" and page["physical"] is None


def test_card_photos_are_cut_square_and_saved_again(admin_client):
    _, account = ready_student(admin_client)
    website = calls(admin_client)
    me = session_of(account)
    website.run("card_save", {**me, "card_id": "bolt", "card": CARD})
    out = website.run("card_photo", {**me, "photo": base64.b64encode(jpeg()).decode()})
    db = admin_client.app.state.session_factory()
    photo = photos_by_hash(db, [out["photo"]])[out["photo"]]
    assert jpeg_size(photo) == (512, 512) and b"Exif" not in photo
    assert out["published"]["photo"] == out["photo"]
    assert published_cards(db)["bolt"]["photo"] == out["photo"]
    small = website.run("card_photo", {**me, "photo": base64.b64encode(jpeg(300, 200)).decode()})
    assert jpeg_size(photos_by_hash(db, [small["photo"]])[small["photo"]]) == (200, 200)

    png = cv2.imencode(".png", np.zeros((100, 100, 3), np.uint8))[1].tobytes()
    for bad in (
        "not base64!",
        base64.b64encode(png).decode(),
        base64.b64encode(jpeg(40, 40)).decode(),
    ):
        assert error_code(lambda bad=bad: website.run("card_photo", {**me, "photo": bad})) == (
            "card_photo_invalid"
        )
    huge = base64.b64encode(b"\xff\xd8" + b"0" * 1_600_000).decode()
    assert error_code(lambda: website.run("card_photo", {**me, "photo": huge})) == "image_too_large"
    assert website.run("card_photo", {**me, "photo": None})["photo"] is None


def test_physical_cards_are_listed_with_their_fees(admin_client):
    person, account = ready_student(admin_client)
    website = calls(admin_client)
    me = session_of(account)
    pin = admin_client.post(
        "/api/admin/member-cards/kinds",
        json={"name_en": "NFC pin", "name_zh": "NFC 徽章", "fee": 150},
    ).json()
    printed = admin_client.post(
        "/api/admin/member-cards/kinds", json={"name_en": "Printed card", "fee": 80}
    ).json()
    assert printed["name"] == {"en": "Printed card", "zh": "Printed card"}
    website.run("card_save", {**me, "card_id": "bolt", "card": CARD})
    assert [k["id"] for k in website.run("card_mine", me)["kinds"]] == [pin["id"], printed["id"]]
    assert error_code(lambda: website.run("card_physical", {**me, "kind": 999})) == (
        "card_kind_unknown"
    )
    out = website.run("card_physical", {**me, "kind": pin["id"]})
    assert out["physical"]["kind"]["fee"] == 150 and out["physical"]["state"] == "wanted"

    # A second student has a card and needs no physical one.
    _, other = ready_student(admin_client, GREEN, name="Bo Chen")
    website.run("card_save", {**session_of(other), "card_id": "bo", "card": {"nickname": "Bo"}})

    # The data export lists both.
    exported = zipfile.ZipFile(io.BytesIO(admin_client.get("/api/admin/export").content))
    rows = list(csv.DictReader(io.StringIO(exported.read("member_cards.csv").decode("utf-8-sig"))))
    assert [
        (r["name"], r["card_id"], r["physical_card"], r["fee_ntd"], r["physical_state"])
        for r in rows
    ] == [("Amy Lin", "bolt", "NFC pin", "150", "wanted"), ("Bo Chen", "bo", "", "", "not needed")]

    listed = admin_client.get("/api/admin/member-cards").json()
    assert listed["totals"] == {
        "cards": 2,
        "hidden": 0,
        "wanted": 1,
        "made": 0,
        "handed_over": 0,
        "fees_open": 150,
    }
    wants = [c for c in listed["cards"] if c["physical"]]
    assert [(c["full_name"], c["physical"]["fee"]) for c in wants] == [("Amy Lin", 150)]
    assert [c["full_name"] for c in listed["cards"] if not c["physical"]] == ["Bo Chen"]

    # Mentors mark it made; then the student can't change it any more.
    _, mentor = _sign_in_new(admin_client, "coach")
    url = f"/api/admin/member-cards/{person['id']}/physical"
    assert mentor.put(url, json={"state": "made"}).status_code == 200
    assert error_code(lambda: website.run("card_physical", {**me, "kind": None})) == (
        "card_already_made"
    )
    mentor.put(url, json={"state": "handed_over"})
    totals = admin_client.get("/api/admin/member-cards").json()["totals"]
    assert (totals["handed_over"], totals["fees_open"]) == (1, 0)
    # Kinds are an admin's; a turned-off kind can't be chosen any more.
    assert mentor.post("/api/admin/member-cards/kinds", json={"name_en": "X"}).status_code == 403
    admin_client.put(
        f"/api/admin/member-cards/kinds/{printed['id']}",
        json={"name_en": "Printed card", "fee": 80, "active": False},
    )
    bo = session_of(other)
    assert error_code(lambda: website.run("card_physical", {**bo, "kind": printed["id"]})) == (
        "card_kind_unknown"
    )
    mentor.put(url, json={"state": None})
    website.db.expire_all()  # each call has its own session on the server
    assert website.run("card_physical", {**me, "kind": None})["physical"] is None


def test_the_app_shows_the_students_card(admin_client):
    person, account = ready_student(admin_client)
    phone = second_client(admin_client)
    signed_in = phone.post(
        "/api/auth/login",
        json={"username": account["username"], "password": NEW_PASSWORD, "device_name": "Phone"},
    )
    assert signed_in.status_code == 200, signed_in.text

    def shown() -> dict | None:
        return phone.get("/api/student/home").json()["member_card"]

    assert shown() is None  # no website linked: nothing to open
    with admin_client.app.state.session_factory() as db:
        db.add(WebsiteLink(id=1, url="https://team.example/", key="k", enabled=True))
        db.commit()
    assert shown() == {
        "make_url": "https://team.example/account/?next=card",
        "url": None,
        "nickname": None,
        "hidden": False,
        "physical": None,
    }

    website, me = calls(admin_client), session_of(account)
    pin = admin_client.post(
        "/api/admin/member-cards/kinds", json={"name_en": "NFC pin", "fee": 150}
    ).json()
    website.run("card_save", {**me, "card_id": "bolt", "card": CARD})
    website.run("card_physical", {**me, "kind": pin["id"]})
    admin_client.patch(f"/api/admin/member-cards/{person['id']}", json={"hidden": True})
    card = shown()
    assert (card["url"], card["nickname"]) == ("https://team.example/m/?u=bolt", "Bolt")
    assert card["hidden"] is True
    assert card["physical"] == {
        "name_en": "NFC pin",
        "name_zh": "NFC pin",
        "fee": 150,
        "state": "wanted",
    }


def test_admins_take_a_card_down(admin_client):
    person, account = ready_student(admin_client)
    website = calls(admin_client)
    me = session_of(account)
    website.run("card_save", {**me, "card_id": "bolt", "card": CARD})
    _, viewer = _sign_in_new(admin_client, "watcher", "viewer")
    _, mentor = _sign_in_new(admin_client, "coach")
    assert viewer.get("/api/admin/member-cards").json()["cards"][0]["card_id"] == "bolt"
    url = f"/api/admin/member-cards/{person['id']}"
    assert mentor.patch(url, json={"hidden": True}).status_code == 403
    assert admin_client.patch(url, json={"hidden": True}).status_code == 200
    db = admin_client.app.state.session_factory()
    assert published_cards(db) == {}
    mine = website.run("card_mine", me)
    assert mine["hidden"] and website.run("me", me)["person"]["card"]["hidden"]
    admin_client.patch(url, json={"hidden": False})
    db.expire_all()
    assert list(published_cards(db)) == ["bolt"]
    # A turned-off person's card is not shown either; deleting the card keeps its link name.
    row = db.get(Person, person["id"])
    row.status = PersonStatus.DISABLED
    db.commit()
    assert published_cards(db) == {}
    row.status = PersonStatus.ACTIVE
    db.commit()
    gone = website.run("card_delete", me)
    assert gone["card"] is None and gone["id"] == "bolt" and gone["published"] is None


def test_published_cards_go_out_in_parts():
    cards = {f"m{i:03d}": {"nickname": "N", "bio": "x" * 200} for i in range(3000)}
    messages = profile_messages(cards)
    assert len(messages) > 1 and all("all" not in m for m in messages[:-1])
    ids = len(json.dumps(sorted(cards)))
    assert all(len(json.dumps(m)) < PROFILES_PART + ids + 1000 for m in messages)
    assert messages[-1]["all"] == sorted(cards)
    assert {k for m in messages for k in m["profiles"]} == set(cards)
    assert profile_messages({}) == [{"type": "profiles", "profiles": {}, "all": []}]


def test_the_website_gets_cards_and_asks_for_photos(tmp_path, settings):
    """Over the socket: the published cards when the link opens, and their photos when asked."""
    key = "the-shared-key"
    seen: dict = {}

    async def hub(ws):
        await ws.recv()  # hello
        for _ in range(2):
            message = json.loads(await ws.recv())
            seen[message["type"]] = message
        photo = seen["profiles"]["profiles"]["bolt"]["photo"]
        await ws.send(json.dumps({"type": "need_photos", "hashes": [photo, "nope", 5]}))
        seen["photo"] = json.loads(await ws.recv())
        seen["done"].set()
        await asyncio.sleep(5)

    async def main(link):
        seen["done"] = asyncio.Event()
        async with serve(hub, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            with factory() as db:
                from app.models import WebsiteLink as Row

                db.get(Row, 1).url = f"http://127.0.0.1:{port}"
                db.commit()
            task = asyncio.create_task(link.run())
            await asyncio.wait_for(seen["done"].wait(), 10)
            task.cancel()

    link, factory = _link_for(tmp_path, "http://127.0.0.1:1", key, settings)
    with factory() as db:
        from app.models import MemberCard

        person = Person(person_type="user", full_name="Amy Lin", card_id="bolt")
        db.add(person)
        db.flush()
        photo = jpeg(64, 64)
        db.add(
            MemberCard(
                person_id=person.id, data='{"nickname":"Bolt"}', photo=photo, photo_hash="abc123"
            )
        )
        db.commit()
    asyncio.run(main(link))
    assert seen["profiles"] == {
        "type": "profiles",
        "profiles": {"bolt": {"nickname": "Bolt", "photo": "abc123"}},
        "all": ["bolt"],
    }
    assert seen["photo"]["type"] == "photo" and seen["photo"]["hash"] == "abc123"
    assert base64.b64decode(seen["photo"]["data"]) == photo
