"""Accounts with roles, temporary passwords, and kiosk devices for public deployments."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.accounts import AccountService, hash_password, verify_password
from tests.conftest import ADMIN, RED, FakeEngine, make_image, register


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
    return TestClient(app_client.app)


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
    )
    with TestClient(create_app(settings, FakeEngine())) as client:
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
    with TestClient(create_app(settings, FakeEngine())) as client:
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
    with TestClient(app, base_url="https://workshop.example.org") as https:
        answer = https.post("/api/auth/login", json=ADMIN)
        assert "secure" in answer.headers["set-cookie"].lower()
        paired = https.post("/api/admin/kiosk-devices", json={"name": "Door"})
        assert "secure" in paired.headers["set-cookie"].lower()
    with TestClient(app) as http:
        answer = http.post("/api/auth/login", json=ADMIN)
        assert "secure" not in answer.headers["set-cookie"].lower()
        assert http.get("/api/admin/people").status_code == 200


def test_a_tunnelled_request_is_not_the_local_screen(settings):
    """cloudflared connects from 127.0.0.1 but adds forwarding headers: that is not the server's
    own screen, so it needs pairing."""
    settings.kiosk_access = "paired"
    with TestClient(create_app(settings, FakeEngine()), client=("127.0.0.1", 50000)) as local:
        assert local.get("/api/kiosk/access").json()["allowed"] is True
        tunnelled = local.get("/api/kiosk/access", headers={"cf-connecting-ip": "203.0.113.5"})
        assert tunnelled.json()["allowed"] is False
