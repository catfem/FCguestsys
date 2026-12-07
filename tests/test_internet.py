"""A server published on the internet (a Cloudflare Tunnel): what strangers can and cannot do."""

import io

import pytest

from app.main import create_app
from tests.conftest import ADMIN, FakeEngine, LanClient

# What Cloudflare's tunnel adds to every request it passes on (cloudflared connects from 127.0.0.1).
TUNNEL = {"cf-connecting-ip": "203.0.113.5", "cf-ray": "8f1e2d3c4b5a6978-TPE"}
CLOUDFLARED = ("127.0.0.1", 50000)


def _app(settings, **overrides):
    return create_app(settings.model_copy(update=overrides), FakeEngine())


# ------------------------------------------------------- the first admin's password
@pytest.mark.parametrize("placeholder", ["change-me", "admin"])
def test_the_placeholder_admin_password_only_works_on_the_workshop_network(settings, placeholder):
    """A manual install keeps FC_ADMIN_PASSWORD=change-me (or the "admin" default). Through the
    tunnel, whoever signed in first would choose the new password and own the admin account."""
    app = _app(settings, admin_password=placeholder)
    credentials = {"username": ADMIN["username"], "password": placeholder}
    with LanClient(app, client=CLOUDFLARED) as stranger:
        refused = stranger.post("/api/auth/login", json=credentials, headers=TUNNEL)
        assert refused.status_code == 403
        assert refused.json()["code"] == "placeholder_password_remote"
        assert "fc_admin" not in stranger.cookies
        assert stranger.get("/api/auth/session").json()["authenticated"] is False
    with LanClient(app, client=("8.8.8.8", 50000)) as forwarded_port:
        assert forwarded_port.post("/api/auth/login", json=credentials).status_code == 403

    with LanClient(app) as mentor:  # in the workshop: sign in and choose a real password
        first = mentor.post("/api/auth/login", json=credentials).json()
        assert first["must_change_password"] is True
        changed = mentor.post(
            "/api/auth/password",
            json={"current_password": placeholder, "new_password": "a-real-long-password"},
        )
        assert changed.status_code == 200

    with LanClient(app, client=CLOUDFLARED) as remote:  # now it works from anywhere
        real = {"username": ADMIN["username"], "password": "a-real-long-password"}
        assert remote.post("/api/auth/login", json=real, headers=TUNNEL).status_code == 200


def test_a_temporary_password_works_through_the_tunnel(settings):
    """A reset gives a random temporary password: fine to use from anywhere."""
    app = _app(settings)
    with LanClient(app) as admin:
        admin.post("/api/auth/login", json=ADMIN)
        made = admin.post(
            "/api/admin/accounts",
            json={"username": "coach", "display_name": "Coach", "role": "mentor"},
        ).json()
    with LanClient(app, client=CLOUDFLARED) as coach:
        login = {"username": "coach", "password": made["temporary_password"]}
        answer = coach.post("/api/auth/login", json=login, headers=TUNNEL)
        assert answer.status_code == 200 and answer.json()["must_change_password"] is True


def test_wrong_placeholder_guesses_still_count_as_failures(settings):
    app = _app(settings, admin_password="change-me")
    with LanClient(app, client=CLOUDFLARED) as stranger:
        wrong = {"username": ADMIN["username"], "password": "admin"}
        codes = [
            stranger.post("/api/auth/login", json=wrong, headers=TUNNEL).status_code
            for _ in range(6)
        ]
        assert codes == [401] * 5 + [429]


# ------------------------------------------------------- changes sent from other sites
@pytest.fixture
def admin(settings):
    with LanClient(_app(settings)) as client:
        assert client.post("/api/auth/login", json=ADMIN).status_code == 200
        yield client


def _backup_upload():
    return {"file": ("backup.zip", io.BytesIO(b"PK\x05\x06" + b"\0" * 18), "application/zip")}


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_other_sites_cannot_make_changes_with_the_admin_cookie(admin, site):
    """A page on a sibling subdomain (same site, so the SameSite=strict cookie goes along) posts
    a backup to restore: refused before the server reads it."""
    headers = {"sec-fetch-site": site, "origin": "https://8806web.example.org"}
    restore = admin.post("/api/admin/backups/restore", files=_backup_upload(), headers=headers)
    assert restore.status_code == 403 and restore.json()["code"] == "cross_site"
    paired = admin.post("/api/admin/kiosk-devices", json={"name": "x"}, headers=headers)
    assert paired.status_code == 403
    assert admin.delete("/api/admin/kiosk-devices/1", headers=headers).status_code == 403
    assert admin.get("/api/admin/kiosk-devices", headers=headers).status_code == 200  # reading


def test_the_admin_panel_itself_can_make_changes(admin):
    same_origin = {"sec-fetch-site": "same-origin", "origin": "http://testserver"}
    answer = admin.post("/api/admin/kiosk-devices", json={"name": "Door"}, headers=same_origin)
    assert answer.status_code == 201
    # The Android app and scripts send neither header.
    assert admin.post("/api/admin/kiosk-devices", json={"name": "Tablet"}).status_code == 201


@pytest.mark.parametrize(
    ("origin", "allowed"),
    [
        ("http://testserver", True),
        ("https://evil.example.org", False),
        ("http://testserver.evil.example.org", False),
        ("null", False),
    ],
)
def test_older_browsers_are_checked_by_origin(admin, origin, allowed):
    """No Sec-Fetch-Site (an older browser): the Origin header must be this server."""
    answer = admin.post(
        "/api/admin/kiosk-devices", json={"name": "Door"}, headers={"origin": origin}
    )
    assert (answer.status_code == 201) is allowed


def test_the_public_address_counts_as_this_server(settings):
    """Behind a proxy that rewrites Host, the browser's Origin is still FC_PUBLIC_URL."""
    app = _app(settings, public_url="https://8806.example.org")
    with LanClient(app) as client:
        client.post("/api/auth/login", json=ADMIN)
        origin = {"origin": "https://8806.example.org"}
        answer = client.post("/api/admin/kiosk-devices", json={"name": "Door"}, headers=origin)
        assert answer.status_code == 201


# ----------------------------------------------------------------- API docs, HSTS
@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_api_docs_are_only_for_the_workshop_network(settings, path):
    app = _app(settings)
    with LanClient(app) as workshop:
        assert workshop.get(path).status_code == 200
    with LanClient(app, client=CLOUDFLARED) as tunnel:
        assert tunnel.get(path, headers=TUNNEL).status_code == 404
    with LanClient(app, client=("8.8.8.8", 50000)) as internet:
        assert internet.get(path).status_code == 404


def test_the_public_address_tells_browsers_to_keep_to_https(settings):
    app = _app(settings, public_url="https://8806.example.org")
    with LanClient(app, base_url="https://8806.example.org") as public:
        assert public.get("/api/health").headers["strict-transport-security"] == "max-age=31536000"
    with LanClient(app) as workshop:  # plain HTTP on the workshop network
        assert "strict-transport-security" not in workshop.get("/api/health").headers
    with LanClient(app, base_url="https://192.168.1.5:8443") as self_signed:
        assert "strict-transport-security" not in self_signed.get("/api/health").headers


# ------------------------------------------------------------ quick tunnels
QUICK = {**TUNNEL, "host": "brave-little-robot.trycloudflare.com"}


def test_quick_tunnel_addresses_are_refused_unless_turned_on(settings):
    """A quick tunnel's address changes every start; the server is published with its own."""
    app = _app(settings, public_url="https://8806.example.org")
    with LanClient(app, client=CLOUDFLARED) as visitor:
        health = visitor.get("/api/health", headers=QUICK)
        assert health.status_code == 403 and health.json()["code"] == "quick_tunnel_off"
        login = visitor.post("/api/auth/login", json=ADMIN, headers=QUICK)
        assert login.status_code == 403 and login.json()["code"] == "quick_tunnel_off"
        page = visitor.get("/admin", headers=QUICK)
        assert page.status_code == 403 and page.headers["content-type"].startswith("text/html")
        assert "FC_ALLOW_QUICK_TUNNEL=true" in page.text and "快速通道" in page.text
        assert "script-src 'self'" in page.headers["content-security-policy"]
        forwarded = {**TUNNEL, "x-forwarded-host": "brave-little-robot.trycloudflare.com:443"}
        assert visitor.get("/api/health", headers=forwarded).status_code == 403
        own = {**TUNNEL, "host": "8806.example.org"}
        assert visitor.get("/api/health", headers=own).status_code == 200
    with LanClient(app) as workshop:  # the workshop network is not a tunnel
        assert workshop.get("/api/health").status_code == 200

    allowed = _app(settings, allow_quick_tunnel=True)
    with LanClient(allowed, client=CLOUDFLARED) as visitor:
        assert visitor.get("/api/health", headers=QUICK).status_code == 200
        assert visitor.get("/admin", headers=QUICK).status_code == 200
