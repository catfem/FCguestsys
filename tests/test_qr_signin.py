"""Signing the admin panel in by scanning its QR code with the app (services.qr_signin)."""

from __future__ import annotations

import pytest

from app.services.qr_signin import PAYLOAD_PREFIX, QrSignIns, describe_browser
from tests.test_accounts import login, make_account, second_client

CHROME_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def _signed_in_as(admin_client, username, role):
    """The app on a phone, signed in as a new account (its temporary password changed)."""
    _, password = make_account(admin_client, username, role)
    phone = second_client(admin_client)
    login(phone, username, password)
    phone.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": f"{username}-long-password"},
    )
    return phone


def _ask(browser):
    response = browser.post("/api/auth/qr-signin", headers={"User-Agent": CHROME_WINDOWS})
    assert response.status_code == 201
    return response.json()


def test_a_mentor_signs_the_admin_panel_in_with_the_app(admin_client):
    phone = _signed_in_as(admin_client, "coach-qr", "mentor")
    browser = second_client(admin_client)
    request = _ask(browser)
    assert request["payload"].startswith(PAYLOAD_PREFIX)
    check = f"/api/auth/qr-signin/{request['id']}"
    assert browser.post(check, json={"secret": request["secret"]}).json()["status"] == "waiting"

    seen = phone.post("/api/auth/qr-signin/look", json={"code": request["payload"]}).json()
    assert seen["browser"] == "Chrome" and seen["system"] == "Windows" and seen["local"]
    assert phone.post("/api/auth/qr-signin/approve", json={"code": request["payload"]}).is_success

    done = browser.post(check, json={"secret": request["secret"]})
    assert done.json()["status"] == "signed_in"
    assert done.json()["session"]["username"] == "coach-qr"
    assert "max-age" not in done.headers["set-cookie"].lower()  # ends with the browser
    assert browser.get("/api/auth/session").json()["username"] == "coach-qr"
    # Used up: neither the page nor anyone else can use it again.
    assert browser.post(check, json={"secret": request["secret"]}).json()["status"] == "expired"
    again = phone.post("/api/auth/qr-signin/approve", json={"code": request["payload"]})
    assert again.status_code == 404 and again.json()["code"] == "signin_expired"


def test_only_the_page_that_asked_collects_the_sign_in(admin_client):
    request = _ask(second_client(admin_client))
    admin_client.post("/api/auth/qr-signin/approve", json={"code": request["payload"]})
    other = second_client(admin_client)
    wrong = other.post(f"/api/auth/qr-signin/{request['id']}", json={"secret": "guess"})
    assert wrong.json()["status"] == "expired"
    assert not other.get("/api/auth/session").json()["authenticated"]


def test_viewers_and_strangers_cannot_approve(admin_client):
    request = _ask(second_client(admin_client))
    viewer = _signed_in_as(admin_client, "parent-qr", "viewer")
    refused = viewer.post("/api/auth/qr-signin/approve", json={"code": request["payload"]})
    assert refused.status_code == 403 and refused.json()["code"] == "view_only"
    stranger = second_client(admin_client)
    assert stranger.post("/api/auth/qr-signin/approve", json={"code": "x"}).status_code == 401
    assert stranger.post("/api/auth/qr-signin/look", json={"code": "x"}).status_code == 401


def test_a_password_change_after_approving_cancels_it(admin_client):
    phone = _signed_in_as(admin_client, "coach-pw", "mentor")
    browser = second_client(admin_client)
    request = _ask(browser)
    phone.post("/api/auth/qr-signin/approve", json={"code": request["payload"]})
    phone.post(
        "/api/auth/password",
        json={"current_password": "coach-pw-long-password", "new_password": "another-password-1"},
    )
    status = browser.post(
        f"/api/auth/qr-signin/{request['id']}", json={"secret": request["secret"]}
    )
    assert status.json()["status"] == "expired"


def test_codes_last_two_minutes():
    now = [1000.0]
    signins = QrSignIns(clock=lambda: now[0])
    new = signins.create()
    assert signins.collect(new.id, new.secret) is None
    now[0] += 121
    assert signins.collect(new.id, new.secret) is False
    with pytest.raises(Exception, match="expired"):
        signins.look(new.code)


def test_one_address_keeps_only_a_few_codes():
    signins = QrSignIns()
    mine = [signins.create(client="203.0.113.9") for _ in range(8)]
    other = signins.create(client="198.51.100.4")
    assert [signins.collect(n.id, n.secret) for n in mine] == [False] * 3 + [None] * 5
    assert signins.collect(other.id, other.secret) is None


@pytest.mark.parametrize(
    "agent, expected",
    [
        (CHROME_WINDOWS, ("Chrome", "Windows")),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari/604.1",
            ("Safari", "iPhone"),
        ),
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) Gecko/20100101 Firefox/133.0",
            ("Firefox", "macOS"),
        ),
        (
            "Mozilla/5.0 (Linux; Android 15) Chrome/131.0 Mobile Safari/537.36 Edg/131.0",
            ("Edge", "Android"),
        ),
        ("curl/8.0", (None, None)),
    ],
)
def test_describes_the_browser_that_asked(agent, expected):
    assert describe_browser(agent) == expected
