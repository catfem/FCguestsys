"""The link to the team website: what the website may ask (services.website) and the WebSocket
the workshop keeps open to it (services.website_link)."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time

import pytest
from websockets.asyncio.server import serve

from app.database import create_db_engine, create_session_factory, upgrade_schema
from app.models import Person
from app.security import LoginThrottle
from app.services.errors import ServiceError
from app.services.website import WebsiteCalls, WebsiteSettings, card_statuses
from app.services.website_link import WebsiteLink, auth_header, link_url
from tests.conftest import ADMIN, GREEN, RED, scan
from tests.test_phone_links import approved_student
from tests.test_student_logins import NEW_PASSWORD, give_login


def calls(client) -> WebsiteCalls:
    app = client.app
    db = app.state.session_factory()
    return WebsiteCalls(db, app.state.settings, LoginThrottle())


def ready_student(admin_client, color=RED, name="Amy Lin") -> tuple[dict, dict]:
    """A student with a login whose password they chose."""
    person = approved_student(admin_client, color, name=name)
    account, temporary = give_login(admin_client, person)
    website = calls(admin_client)
    signed = website.run("login", {"username": account["username"], "password": temporary})
    website.run(
        "password",
        {
            "account": account["id"],
            "version": signed["account"]["version"],
            "current": temporary,
            "new": NEW_PASSWORD,
        },
    )
    signed = website.run(
        "login", {"username": account["username"], "password": NEW_PASSWORD, "client": "1.2.3.4"}
    )
    return person, signed["account"]


def error_code(call) -> str:
    with pytest.raises(ServiceError) as caught:
        call()
    return caught.value.code


# ---------------------------------------------------------------------------- the calls
def test_signing_in_on_the_website_checks_the_password_here(admin_client):
    person = approved_student(admin_client, RED, name="Amy Lin")
    account, temporary = give_login(admin_client, person)
    website = calls(admin_client)
    signed = website.run("login", {"username": "amy.lin", "password": temporary, "client": "a"})
    assert signed["account"]["must_change_password"] and signed["account"]["role"] == "student"
    me = {"account": account["id"], "version": signed["account"]["version"]}
    # A temporary password first: only a new password is allowed.
    assert error_code(lambda: website.run("me", me)) == "password_change_required"
    changed = website.run("password", {**me, "current": temporary, "new": NEW_PASSWORD})
    assert changed["account"]["version"] == me["version"] + 1
    # The old session ended with the old password.
    assert error_code(lambda: website.run("me", me)) == "session_ended"

    # Wrong passwords are throttled per visitor address and username (a school shares one address).
    for _ in range(5):
        assert error_code(
            lambda: website.run("login", {"username": "amy.lin", "password": "x", "client": "b"})
        ) == ("invalid_credentials")
    blocked = {"username": "Amy.Lin ", "password": NEW_PASSWORD, "client": "b"}
    assert error_code(lambda: website.run("login", blocked)) == "too_many_attempts"
    elsewhere = {"username": "amy.lin", "password": NEW_PASSWORD, "client": "c"}
    assert website.run("login", elsewhere)["account"]["username"] == "amy.lin"
    classmate = {"username": "ben.chen", "password": "x", "client": "b"}
    assert error_code(lambda: website.run("login", classmate)) == "invalid_credentials"

    assert error_code(lambda: website.run("drop_tables", {})) == "unknown_call"


def test_the_first_admins_placeholder_password_never_works_on_the_website(client):
    from app.config import Settings
    from app.main import create_app
    from tests.conftest import FakeEngine, LanClient

    settings: Settings = client.app.state.settings
    fresh = settings.model_copy(
        update={"database_url": settings.database_url.replace("test.db", "first.db")}
    )
    fresh = fresh.model_copy(update={"admin_password": "change-me"})
    with LanClient(create_app(fresh, FakeEngine())) as other:
        website = calls(other)
        code = error_code(
            lambda: website.run("login", {"username": "admin", "password": "change-me"})
        )
        assert code == "placeholder_password_remote"


def test_the_personal_page_has_what_the_app_shows(admin_client):
    person, account = ready_student(admin_client)
    scan(admin_client, RED)  # signs in at the kiosk
    website = calls(admin_client)
    me = website.run("me", {"account": account["id"], "version": account["version"]})
    assert me["account"]["username"] == "amy.lin"
    assert me["person"]["full_name"] == "Amy Lin" and me["person"]["is_inside"]
    assert me["home"]["me"]["is_inside"] and me["home"]["workshop"]["students_inside"] == 1
    assert {"hours", "visits", "points", "calendar", "classes", "announcements"} <= set(me)
    assert me["visits"]["items"][0]["end"] is None  # in now
    assert me["team"]["students_inside"] == 1
    assert me["person"]["card"] == {"id": None, "made": False, "kinds": []}
    json.dumps(me)  # all of it is JSON

    # "I can't come", as in the app.
    day = me["calendar"]["today"]
    added = website.run(
        "absence",
        {"account": account["id"], "version": account["version"], "day": day, "reason": "Exam"},
    )
    assert added["reason"] == "Exam"
    removed = website.run(
        "absence_remove",
        {"account": account["id"], "version": account["version"], "absence": added["id"]},
    )
    assert removed == {"removed": added["id"]}

    # A turned-off student's website session ends.
    admin_client.patch(f"/api/admin/people/{person['id']}", json={"status": "disabled"})
    me_call = {"account": account["id"], "version": account["version"]}
    assert error_code(lambda: calls(admin_client).run("me", me_call)) == "student_not_active"


def test_mentors_see_the_team_and_their_own_hours(admin_client):
    website = calls(admin_client)
    signed = website.run("login", ADMIN)
    me = website.run(
        "me", {"account": signed["account"]["id"], "version": signed["account"]["version"]}
    )
    assert me["person"] is None and me["account"]["role"] == "admin"
    assert set(me["team"]) >= {"students_inside", "mentors_inside", "open"}


def test_usernames_can_change_on_the_website(admin_client):
    _, account = ready_student(admin_client)
    website = calls(admin_client)
    session = {"account": account["id"], "version": account["version"]}
    wrong = {**session, "username": "amy", "password": "nope"}
    assert error_code(lambda: website.run("username", wrong)) == "wrong_password"
    done = website.run("username", {**session, "username": "Amy", "password": NEW_PASSWORD})
    assert done["account"]["username"] == "amy"
    assert website.run("me", session)["account"]["username"] == "amy"  # the session stays


def test_messages_to_the_mentors_from_the_website(admin_client):
    person, account = ready_student(admin_client)
    website = calls(admin_client)
    session = {"account": account["id"], "version": account["version"]}
    sent = website.run("message", {**session, "body": "  Can I come on Sunday?  "})
    assert sent["from_student"] and sent["body"] == "Can I come on Sunday?"
    assert error_code(lambda: website.run("message", {**session, "body": "   "})) == "message_empty"
    answer = admin_client.post(f"/api/admin/people/{person['id']}/messages", json={"body": "Yes"})
    assert answer.status_code == 201
    assert website.run("me", session)["home"]["me"]["unread_messages"] == 1
    thread = website.run("messages", session)["messages"]
    assert [m["body"] for m in thread] == ["Can I come on Sunday?", "Yes"]
    # Shown on the website, the answer counts as read, as in the app.
    assert website.run("me", session)["home"]["me"]["unread_messages"] == 0


def test_member_cards_show_status_only_when_the_student_says_so(admin_client):
    person, account = ready_student(admin_client)
    website = calls(admin_client)
    session = {"account": account["id"], "version": account["version"]}
    assert error_code(lambda: website.run("card", {**session, "show": True})) == "no_member_card"

    bad = admin_client.patch(f"/api/admin/people/{person['id']}", json={"card_id": "Amy Lin"})
    assert bad.status_code == 422
    set_up = admin_client.patch(f"/api/admin/people/{person['id']}", json={"card_id": "Bolt"})
    assert set_up.json()["card_id"] == "bolt" and set_up.json()["card_status"] is None
    other = approved_student(admin_client, GREEN, name="Bo Chen")
    taken = admin_client.patch(f"/api/admin/people/{other['id']}", json={"card_id": "bolt"})
    assert taken.status_code == 409 and taken.json()["code"] == "card_id_taken"

    scan(admin_client, RED)
    db = admin_client.app.state.session_factory()
    assert card_statuses(db, admin_client.app.state.settings) == {}  # not turned on yet
    card = website.run("card", {**session, "show": True})["card"]
    assert (card["id"], card["show"], card["made"]) == ("bolt", True, False)
    db.expire_all()
    cards = card_statuses(db, admin_client.app.state.settings)
    assert cards["bolt"]["state"] == "in" and cards["bolt"]["hours"] == 0
    assert cards["bolt"]["since"].endswith("+00:00") and "lastIn" not in cards["bolt"]

    admin_client.patch(f"/api/admin/people/{person['id']}", json={"is_inside": False})
    db.expire_all()
    out = card_statuses(db, admin_client.app.state.settings)["bolt"]
    assert out["state"] == "out" and "lastIn" in out
    website.run("card", {**session, "show": False})
    db.expire_all()
    assert card_statuses(db, admin_client.app.state.settings) == {}


# ---------------------------------------------------------------------- admin settings
def test_admins_set_up_the_link(admin_client):
    first = admin_client.get("/api/admin/website").json()
    assert first["key"] is None and not first["enabled"]
    assert first["url"] == first["default_url"] == "https://8806web.ctze.workers.dev"
    assert first["status"]["state"] == "off"

    bad = admin_client.put("/api/admin/website", json={"url": "8806web", "enabled": True})
    assert bad.status_code == 422 and bad.json()["code"] == "website_url"
    saved = admin_client.put(
        "/api/admin/website", json={"url": "https://example.org/", "enabled": False}
    ).json()
    assert saved["url"] == "https://example.org" and len(saved["key"]) >= 40
    renewed = admin_client.post("/api/admin/website/key").json()
    assert renewed["key"] != saved["key"]


def test_only_admins_see_the_links_key(admin_client):
    from tests.test_accounts import login, make_account, second_client

    _, password = make_account(admin_client, "coach", "mentor")
    mentor = second_client(admin_client)
    login(mentor, "coach", password)
    mentor.post(
        "/api/auth/password", json={"current_password": password, "new_password": NEW_PASSWORD}
    )
    assert mentor.get("/api/admin/website").status_code == 403


# ------------------------------------------------------------------------ the WebSocket
def test_link_addresses_and_signature():
    assert link_url("https://a.example/") == "wss://a.example/api/hub/link"
    assert link_url("http://localhost:8787") == "ws://localhost:8787/api/hub/link"
    header = auth_header("k", now=1700000000)
    stamp, signature = header.removeprefix("Workshop ").split(".")
    expected = hmac.new(b"k", b"8806-link:1700000000", hashlib.sha256).hexdigest()
    assert stamp == "1700000000" and signature == expected


def _link_for(tmp_path, url: str, key: str, settings) -> tuple[WebsiteLink, object]:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'link.db'}")
    upgrade_schema(engine)
    factory = create_session_factory(engine)
    with factory() as db:
        WebsiteSettings(db).save(url, True)
        row = WebsiteSettings(db).get()
        row.key = key
        db.commit()
    return WebsiteLink(factory, settings, LoginThrottle()), factory


def test_the_workshop_answers_the_websites_calls_over_the_socket(tmp_path, settings):
    key = "the-shared-key"
    seen: dict = {}

    async def hub(ws):
        header = ws.request.headers["Authorization"]
        stamp, signature = header.removeprefix("Workshop ").split(".")
        good = hmac.new(key.encode(), f"8806-link:{stamp}".encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, signature) or abs(time.time() - int(stamp)) > 300:
            await ws.close(4001)
            return
        seen["hello"] = json.loads(await ws.recv())
        for _ in range(2):  # the cards' status and the published cards, in either order
            message = json.loads(await ws.recv())
            seen[message["type"]] = message
        await ws.send(
            json.dumps(
                {
                    "type": "call",
                    "id": 1,
                    "method": "login",
                    "params": {"username": "admin", "password": "wrong", "client": "x"},
                }
            )
        )
        seen["refused"] = json.loads(await ws.recv())
        await ws.send(json.dumps({"type": "call", "id": 2, "method": "login", "params": "x"}))
        seen["broken"] = json.loads(await ws.recv())
        seen["done"].set()
        await asyncio.sleep(5)

    async def main():
        seen["done"] = asyncio.Event()
        async with serve(hub, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            link, _ = _link_for(tmp_path, f"http://127.0.0.1:{port}", key, settings)
            task = asyncio.create_task(link.run())
            await asyncio.wait_for(seen["done"].wait(), 10)
            assert link.status.state == "connected" and link.status.calls == 2
            task.cancel()

    asyncio.run(main())
    assert seen["hello"]["type"] == "hello" and seen["hello"]["app"] == "fcguestsys"
    assert seen["cards"] == {"type": "cards", "cards": {}}
    assert seen["profiles"] == {"type": "profiles", "profiles": {}, "all": []}
    assert seen["refused"]["id"] == 1 and not seen["refused"]["ok"]
    assert seen["refused"]["status"] == 401
    assert seen["refused"]["error"]["code"] == "invalid_credentials"
    assert seen["broken"]["status"] == 422 and seen["broken"]["error"]["code"] == "invalid_input"


def test_a_refused_key_is_reported_and_retried(tmp_path, settings):
    from websockets.datastructures import Headers
    from websockets.http11 import Response

    def refuse(connection, request):
        return Response(401, "Unauthorized", Headers(), b"")

    async def main():
        async with serve(lambda ws: None, "127.0.0.1", 0, process_request=refuse) as server:
            port = server.sockets[0].getsockname()[1]
            link, _ = _link_for(tmp_path, f"http://127.0.0.1:{port}", "wrong", settings)
            task = asyncio.create_task(link.run())
            for _ in range(100):
                await asyncio.sleep(0.05)
                if link.status.state == "waiting":
                    break
            assert (link.status.state, link.status.error) == ("waiting", "key_refused")
            task.cancel()

    asyncio.run(main())


def test_card_status_hours_round(admin_client):
    person, _ = ready_student(admin_client)
    admin_client.patch(f"/api/admin/people/{person['id']}", json={"card_id": "amy"})
    db = admin_client.app.state.session_factory()
    row = db.get(Person, person["id"])
    row.card_status = True
    db.commit()
    assert card_statuses(db, admin_client.app.state.settings) == {}  # never in: nothing to say
    scan(admin_client, RED)
    db.expire_all()
    status = card_statuses(db, admin_client.app.state.settings)["amy"]
    assert status["state"] == "in" and isinstance(status["hours"], int)
