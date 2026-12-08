"""Accounts with roles, temporary passwords, and kiosk devices for public deployments."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.accounts import AccountService, hash_password, verify_password
from tests.conftest import ADMIN, BLUE, RED, FakeEngine, LanClient, make_image, register


def login(client, username, password):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def make_account(admin_client, username, role):
    body = admin_client.post(
        "/api/admin/accounts",
        json={"username": username, "display_name": username.title(), "role": role},
    ).json()
    return body["account"], body["temporary_password"]


def second_client(app_client) -> TestClient:
    """Another browser on the same server (its own cookies)."""
    return LanClient(app_client.app)


def test_passwords_are_hashed_with_scrypt():
    stored = hash_password("correct horse battery")
    assert stored.startswith("scrypt$") and "correct" not in stored
    assert verify_password("correct horse battery", stored)
    assert not verify_password("wrong", stored) and not verify_password("x", "garbage")


def test_first_account_comes_from_the_settings(client):
    with client.app.state.session_factory() as db:
        [account] = AccountService(db, client.app.state.settings).list()
    assert (account.username, account.role, account.must_change_password) == (
        "admin",
        "admin",
        False,
    )


def test_placeholder_password_must_be_changed(tmp_path):
    from app.config import Settings

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'x.db'}",
        admin_password="admin",
        secret_key="s",
        export_dir=tmp_path / "exports",
        backup_dir=tmp_path / "backups",
    )
    with LanClient(create_app(settings, FakeEngine())) as client:
        info = login(client, "admin", "admin").json()
        assert info["must_change_password"] is True
        blocked = client.get("/api/admin/people")
        assert blocked.status_code == 403 and blocked.json()["code"] == "password_change_required"
        short = client.post(
            "/api/auth/password", json={"current_password": "admin", "new_password": "short"}
        )
        assert short.json()["code"] == "weak_password"
        changed = client.post(
            "/api/auth/password",
            json={"current_password": "admin", "new_password": "a much better one"},
        )
        assert changed.json()["must_change_password"] is False
        assert client.get("/api/admin/people").status_code == 200  # this session carries on


def test_admin_creates_accounts_with_temporary_passwords(admin_client):
    account, password = make_account(admin_client, "mei", "mentor")
    assert account["must_change_password"] and len(password) == 14  # xxxx-xxxx-xxxx
    taken = admin_client.post("/api/admin/accounts", json={"username": "MEI", "role": "viewer"})
    assert taken.status_code == 409 and taken.json()["code"] == "username_taken"
    bad = admin_client.post("/api/admin/accounts", json={"username": "no spaces", "role": "viewer"})
    assert bad.json()["code"] == "invalid_username"

    mentor = second_client(admin_client)
    assert login(mentor, "mei", password).json()["must_change_password"] is True
    mentor.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": "mei's own pw 2026"},
    )
    assert mentor.get("/api/admin/people").status_code == 200
    # Mentors manage people and points, not accounts or maintenance.
    assert mentor.get("/api/admin/accounts").json()["code"] == "admin_only"
    assert mentor.delete("/api/admin/events").json()["code"] == "admin_only"


def test_viewer_can_look_but_not_change(admin_client):
    _, password = make_account(admin_client, "parent-rep", "viewer")
    viewer = second_client(admin_client)
    login(viewer, "parent-rep", password)
    viewer.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": "viewing only 123"},
    )
    assert viewer.get("/api/admin/presence").status_code == 200
    assert viewer.get("/api/admin/export").status_code == 200
    denied = viewer.post(
        "/api/admin/points/adjustments", json={"person_id": 1, "points": 5, "reason": "x"}
    )
    assert denied.status_code == 403 and denied.json()["code"] == "view_only"


def test_only_admins_change_people_and_their_photos(admin_client):
    person = register(admin_client, RED, full_name="Ada Chen").json()["person"]
    pid = person["id"]
    _, mentor = _sign_in_new(admin_client, "coach-wu")
    photo = {"images": ("a.jpg", make_image(BLUE), "image/jpeg")}
    refused = [
        mentor.patch(f"/api/admin/people/{pid}", json={"full_name": "Someone Else"}),
        mentor.patch(f"/api/admin/people/{pid}", json={"status": "disabled", "is_inside": False}),
        mentor.delete(f"/api/admin/people/{pid}"),
        mentor.post("/api/admin/people", data={"full_name": "New Kid"}, files=photo),
        mentor.post(f"/api/admin/people/{pid}/samples", files=photo),
        mentor.delete(
            f"/api/admin/samples/{mentor.get(f'/api/admin/people/{pid}').json()['samples'][0]['id']}"
        ),
        mentor.post(f"/api/admin/people/{pid}/link-code"),
        mentor.delete(f"/api/admin/people/{pid}/phones/1"),
        mentor.post("/api/admin/captures/1/register", data={"full_name": "x"}),
        mentor.post("/api/admin/captures/1/assign", json={"person_id": pid}),
        mentor.delete("/api/admin/captures/1"),
    ]
    assert [r.status_code for r in refused] == [403] * len(refused)
    assert {r.json()["code"] for r in refused} == {"admin_only"}
    # Mentors still see people and sign them in and out.
    assert mentor.get(f"/api/admin/people/{pid}").json()["full_name"] == "Ada Chen"
    assert mentor.patch(f"/api/admin/people/{pid}", json={"is_inside": True}).json()["is_inside"]
    assert (
        admin_client.patch(f"/api/admin/people/{pid}", json={"full_name": "Ada C."}).status_code
        == 200
    )


def test_the_admin_panel_session_ends_with_the_browser(admin_client):
    _, password = make_account(admin_client, "coach-tab", "mentor")
    browser = second_client(admin_client)
    signed_in = browser.post(
        "/api/auth/login",
        json={"username": "coach-tab", "password": password, "forget_on_close": True},
    )
    cookie = signed_in.headers["set-cookie"]
    assert cookie.startswith("fc_admin=") and "max-age" not in cookie.lower()
    # A new password keeps it a browser session; it still signs in.
    changed = browser.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": "tab-only-password"},
    )
    assert changed.status_code == 200 and "max-age" not in changed.headers["set-cookie"].lower()
    assert browser.get("/api/auth/session").json()["authenticated"]
    # The apps' sign-in (no forget_on_close) keeps its 8 hours.
    app = second_client(admin_client)
    assert "max-age=" in login(app, "coach-tab", "tab-only-password").headers["set-cookie"].lower()


def test_reset_role_change_and_deactivation_end_sessions(admin_client):
    account, password = make_account(admin_client, "kai", "mentor")
    other = second_client(admin_client)
    login(other, "kai", password)
    other.post(
        "/api/auth/password", json={"current_password": password, "new_password": "kai password 1"}
    )
    assert other.get("/api/admin/people").status_code == 200

    admin_client.patch(f"/api/admin/accounts/{account['id']}", json={"role": "viewer"})
    assert other.get("/api/admin/people").status_code == 401  # signed out by the change

    reset = admin_client.post(f"/api/admin/accounts/{account['id']}/reset-password").json()
    assert login(other, "kai", "kai password 1").status_code == 401
    assert login(other, "kai", reset["temporary_password"]).status_code == 200

    admin_client.patch(f"/api/admin/accounts/{account['id']}", json={"is_active": False})
    assert login(other, "kai", reset["temporary_password"]).status_code == 401


def test_there_is_always_an_admin(admin_client):
    me = admin_client.get("/api/admin/accounts").json()[0]
    assert (
        admin_client.patch(f"/api/admin/accounts/{me['id']}", json={"role": "viewer"}).json()[
            "code"
        ]
        == "own_account"
    )
    assert admin_client.delete(f"/api/admin/accounts/{me['id']}").json()["code"] == "own_account"
    other, _ = make_account(admin_client, "second", "admin")
    assert admin_client.delete(f"/api/admin/accounts/{other['id']}").status_code == 204


def test_points_record_who_awarded_them(admin_client):
    person = register(admin_client, RED, full_name="Ann").json()["person"]
    row = admin_client.post(
        "/api/admin/points/adjustments",
        json={"person_id": person["id"], "points": 5, "reason": "Help"},
    ).json()
    assert row["awarded_by"] == ADMIN["username"]


# --------------------------------------------------------------- kiosk devices
@pytest.fixture
def paired_client(settings):
    settings.kiosk_access = "paired"
    with LanClient(create_app(settings, FakeEngine())) as client:
        yield client


def test_paired_mode_blocks_unknown_browsers(paired_client):
    files = {"image": ("frame.png", make_image(RED), "image/png")}
    # The test client counts as a remote browser (no loopback address).
    assert paired_client.get("/api/kiosk/access").json() == {
        "mode": "paired",
        "allowed": False,
        "device": None,
    }
    denied = paired_client.post("/api/kiosk/scan", files=files)
    assert denied.status_code == 403 and denied.json()["code"] == "kiosk_not_paired"
    assert paired_client.get("/api/kiosk/config").status_code == 200  # still public
    assert paired_client.get("/api/kiosk/status").status_code == 200  # counts only


def test_a_mentor_sets_up_a_kiosk(paired_client):
    login(paired_client, **ADMIN)
    device = paired_client.post(
        "/api/admin/kiosk-devices", json={"name": "Front door tablet"}
    ).json()
    assert device["this_device"] is True and device["created_by"] == ADMIN["username"]
    assert "fc_kiosk" in paired_client.cookies
    paired_client.post("/api/auth/logout")  # the kiosk keeps working without an admin session

    access = paired_client.get("/api/kiosk/access").json()
    assert access == {"mode": "paired", "allowed": True, "device": "Front door tablet"}
    files = {"image": ("frame.png", make_image(RED), "image/png")}
    assert paired_client.post("/api/kiosk/scan", files=files).status_code == 200

    login(paired_client, **ADMIN)
    paired_client.delete(f"/api/admin/kiosk-devices/{device['id']}")
    assert paired_client.get("/api/kiosk/access").json()["allowed"] is False


def test_cookies_are_secure_over_https_only(settings):
    """Through a tunnel (HTTPS) cookies get the Secure flag; on the LAN (HTTP) they still work."""
    settings.kiosk_access = "paired"
    app = create_app(settings, FakeEngine())
    with LanClient(app, base_url="https://workshop.example.org") as https:
        answer = https.post("/api/auth/login", json=ADMIN)
        assert "secure" in answer.headers["set-cookie"].lower()
        paired = https.post("/api/admin/kiosk-devices", json={"name": "Door"})
        assert "secure" in paired.headers["set-cookie"].lower()
    with LanClient(app) as http:
        answer = http.post("/api/auth/login", json=ADMIN)
        assert "secure" not in answer.headers["set-cookie"].lower()
        assert http.get("/api/admin/people").status_code == 200


def test_a_tunnelled_request_is_not_the_local_screen(settings):
    """cloudflared connects from 127.0.0.1 but adds forwarding headers: that is not the server's
    own screen, so it needs pairing."""
    settings.kiosk_access = "paired"
    with LanClient(create_app(settings, FakeEngine()), client=("127.0.0.1", 50000)) as local:
        assert local.get("/api/kiosk/access").json()["allowed"] is True
        tunnelled = local.get("/api/kiosk/access", headers={"cf-connecting-ip": "203.0.113.5"})
        assert tunnelled.json()["allowed"] is False


# What Cloudflare's tunnel adds to every request it passes on; a visitor cannot remove them.
TUNNEL = {"cf-connecting-ip": "203.0.113.5", "cf-ray": "8f1e2d3c4b5a6978-TPE"}


def _kiosk_calls(client, headers=None):
    """Status codes of the kiosk's endpoints that recognise faces or register people."""
    frame = {"image": ("frame.png", make_image(RED), "image/png")}
    photos = [("images", (f"f{i}.png", make_image(RED), "image/png")) for i in range(3)]
    form = {"person_type": "guest", "full_name": "Visitor"}
    return [
        client.post("/api/kiosk/detect", files=frame, headers=headers),
        client.post("/api/kiosk/scan", files=frame, headers=headers),
        client.post("/api/kiosk/register", data=form, files=photos, headers=headers),
        client.get("/api/kiosk/captures/anything/photo", headers=headers),
    ]


def test_open_kiosks_still_need_pairing_through_a_tunnel(settings):
    """FC_KIOSK_ACCESS=open (the default) is never open through a Cloudflare Tunnel: opening a
    quick tunnel before .env says "paired", or without restarting, publishes no open kiosk."""
    assert settings.kiosk_access == "open"
    app = create_app(settings, FakeEngine())
    with LanClient(app, client=("127.0.0.1", 50000)) as cloudflared:
        access = cloudflared.get("/api/kiosk/access", headers=TUNNEL).json()
        assert access == {"mode": "paired", "allowed": False, "device": None}
        for answer in _kiosk_calls(cloudflared, TUNNEL):
            assert answer.status_code == 403 and answer.json()["code"] == "kiosk_not_paired"
        for header, value in TUNNEL.items():  # either header alone is enough
            alone = cloudflared.get("/api/kiosk/access", headers={header: value}).json()
            assert alone["allowed"] is False
        assert cloudflared.get("/api/kiosk/status", headers=TUNNEL).status_code == 200

        # A screen an admin paired works through the tunnel.
        login(cloudflared, **ADMIN)
        cloudflared.post("/api/admin/kiosk-devices", json={"name": "Door"}, headers=TUNNEL)
        cloudflared.post("/api/auth/logout")
        assert cloudflared.get("/api/kiosk/access", headers=TUNNEL).json()["allowed"] is True
        assert all(a.status_code != 403 for a in _kiosk_calls(cloudflared, TUNNEL)[:2])

    with LanClient(app) as workshop:  # the workshop network, reached directly: still open
        assert workshop.get("/api/kiosk/access").json() == {
            "mode": "open",
            "allowed": True,
            "device": None,
        }
        assert all(a.status_code != 403 for a in _kiosk_calls(workshop)[:2])


@pytest.mark.parametrize("proxy", ["x-forwarded-for", "x-real-ip", "forwarded"])
def test_open_kiosks_need_pairing_through_any_proxy(settings, proxy):
    with LanClient(create_app(settings, FakeEngine())) as client:
        access = client.get("/api/kiosk/access", headers={proxy: "203.0.113.5"}).json()
        assert access["mode"] == "paired" and access["allowed"] is False


@pytest.mark.parametrize(
    "address", ["8.8.8.8", "100.64.0.1", "2606:4700:4700::1111", "::ffff:8.8.8.8", "testclient"]
)
def test_open_kiosks_need_pairing_from_the_internet(settings, address):
    """A forwarded port, no proxy: an address outside the local network needs pairing."""
    with LanClient(create_app(settings, FakeEngine()), client=(address, 50000)) as client:
        assert client.get("/api/kiosk/access").json()["allowed"] is False
        assert all(a.status_code == 403 for a in _kiosk_calls(client))


@pytest.mark.parametrize(
    "address", ["10.0.0.7", "172.16.4.2", "192.168.0.9", "::ffff:192.168.0.9", "fd00::7", "fe80::1"]
)
def test_open_kiosks_work_on_the_local_network(settings, address):
    with LanClient(create_app(settings, FakeEngine()), client=(address, 50000)) as client:
        assert client.get("/api/kiosk/access").json()["allowed"] is True


def test_a_public_url_means_paired_kiosks(settings):
    settings.public_url = "https://workshop.example.org"
    with LanClient(create_app(settings, FakeEngine())) as client:
        assert client.get("/api/kiosk/access").json() == {
            "mode": "paired",
            "allowed": False,
            "device": None,
        }
        login(client, **ADMIN)
        assert client.get("/api/admin/system").json()["kiosk_access"] == "paired"


def test_the_system_page_shows_the_mode_that_applies(settings):
    with LanClient(create_app(settings, FakeEngine()), client=("127.0.0.1", 50000)) as client:
        login(client, **ADMIN)
        assert client.get("/api/admin/system").json()["kiosk_access"] == "open"
        tunnelled = client.get("/api/admin/system", headers=TUNNEL).json()
        assert tunnelled["kiosk_access"] == "paired"


# ------------------------------------------------- kiosk profile and closing alerts
def _sign_in_new(admin_client, username, role="mentor"):
    """A second browser signed in as a new account (its temporary password changed)."""
    account, password = make_account(admin_client, username, role)
    browser = second_client(admin_client)
    login(browser, username, password)
    browser.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": f"{username}-long-password"},
    )
    return account, browser


def test_an_account_is_linked_to_its_kiosk_profile(admin_client):
    person = register(admin_client, RED, full_name="Coach Lin", role="mentor").json()["person"]
    account, _ = make_account(admin_client, "lin", "mentor")
    assert account["person_id"] is None

    url = f"/api/admin/accounts/{account['id']}"
    linked = admin_client.patch(url, json={"person_id": person["id"]}).json()
    assert (linked["person_id"], linked["person_name"]) == (person["id"], "Coach Lin")
    # Other edits leave the link alone; null clears it.
    assert admin_client.patch(url, json={"display_name": "Lin"}).json()["person_id"] == person["id"]
    assert admin_client.patch(url, json={"person_id": None}).json()["person_id"] is None
    missing = admin_client.patch(url, json={"person_id": 9999})
    assert missing.status_code == 404 and missing.json()["code"] == "person_not_found"

    created = admin_client.post(
        "/api/admin/accounts", json={"username": "lin2", "person_id": person["id"]}
    ).json()["account"]
    assert created["person_name"] == "Coach Lin"
    # Deleting the person unlinks the account.
    admin_client.delete(f"/api/admin/people/{person['id']}")
    accounts = admin_client.get("/api/admin/accounts").json()
    assert next(a for a in accounts if a["username"] == "lin2")["person_id"] is None


def test_past_closing_only_the_mentors_still_there_are_told(admin_client):
    from datetime import time

    settings = admin_client.app.state.settings
    alerts = "/api/auth/alerts"
    lin = register(admin_client, RED, full_name="Coach Lin", role="mentor").json()["person"]
    student = register(admin_client, (0, 255, 0), full_name="Student").json()["person"]
    lin_account, lin_phone = _sign_in_new(admin_client, "lin")
    _, chen_phone = _sign_in_new(admin_client, "chen")
    _, viewer_phone = _sign_in_new(admin_client, "watcher", "viewer")
    admin_client.patch(f"/api/admin/accounts/{lin_account['id']}", json={"person_id": lin["id"]})

    for pid in (lin["id"], student["id"]):
        admin_client.patch(f"/api/admin/people/{pid}", json={"is_inside": True})
    settings.closing_time = time(6, 0)  # the start of the workshop day: always past closing

    # Coach Lin is in: Lin is told, nobody else is.
    closing = lin_phone.get(alerts).json()["closing"]
    assert closing["you_are_inside"] is True and closing["others"] == ["Student"]
    assert closing["closing_time"] == "06:00" and len(closing["day"]) == 10
    assert chen_phone.get(alerts).json()["closing"] is None
    assert admin_client.get(alerts).json()["closing"] is None

    # Lin leaves: every mentor and admin hears about the student still in (not viewers).
    admin_client.patch(f"/api/admin/people/{lin['id']}", json={"is_inside": False})
    assert chen_phone.get(alerts).json()["closing"]["others"] == ["Student"]
    assert admin_client.get(alerts).json()["closing"]["you_are_inside"] is False
    assert viewer_phone.get(alerts).json()["closing"] is None

    # Everyone gone: nothing to say.
    admin_client.patch(f"/api/admin/people/{student['id']}", json={"is_inside": False})
    assert chen_phone.get(alerts).json()["closing"] is None


def test_no_closing_alert_before_closing_time(admin_client):
    from datetime import time

    settings = admin_client.app.state.settings
    person = register(admin_client, RED, full_name="Early").json()["person"]
    admin_client.patch(f"/api/admin/people/{person['id']}", json={"is_inside": True})
    with admin_client.app.state.session_factory() as db:
        from app.models import Account
        from app.services.alerts import AlertService
        from tests.test_workshop import utc

        admin = db.query(Account).filter_by(username="admin").one()
        settings.closing_time = time(0, 0)
        service = AlertService(db, settings)
        assert service.for_account(admin, utc("2026-12-02 23:30")).closing is None
        late = service.for_account(admin, utc("2026-12-03 00:10")).closing
        assert late.day == "2026-12-02" and late.others == ["Early"]
        assert service.for_account(admin, utc("2026-12-03 06:05")).closing is None
    assert admin_client.get("/api/auth/alerts").status_code == 200
    anonymous = second_client(admin_client).get("/api/auth/alerts")
    assert anonymous.status_code == 401
