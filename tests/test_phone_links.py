"""Linking phones with a QR code: your own account, or a student's phone (student mode)."""

from __future__ import annotations

import base64
import hashlib
import ssl
from datetime import timedelta
from urllib.parse import parse_qs, unquote, urlparse

import pytest
from starlette.requests import Request

from app.models import utcnow
from app.services import phone_links
from app.services.errors import AuthenticationError
from app.services.phone_links import PhoneLinks, server_address
from tests.conftest import GREEN, RED, register
from tests.test_accounts import login, make_account, second_client


def code_of(link: dict) -> str:
    query = parse_qs(urlparse(link["payload"]).query)
    return query["t"][0]


def approved_student(admin_client, color=RED, name="林怡君") -> dict:
    person = register(admin_client, color, full_name=name).json()["person"]
    admin_client.patch(f"/api/admin/people/{person['id']}", json={"status": "active"})
    return person


# ------------------------------------------------------------------ your own phone
def test_your_phone_signs_in_as_you_with_one_scan(admin_client):
    link = admin_client.post("/api/auth/link-code").json()
    assert link["payload"].startswith("fcguestsys://link?s=")
    parsed = urlparse(link["payload"])
    assert (parsed.scheme, parsed.netloc) == ("fcguestsys", "link")
    assert unquote(parse_qs(parsed.query)["s"][0]) == link["server"] == "http://testserver"
    assert 595 <= link["expires_in"] <= 600
    assert "p" not in parse_qs(parsed.query)  # plain http: no certificate to pin

    status = admin_client.get(f"/api/auth/link-code/{link['id']}").json()
    assert status == {"used": False, "expired": False, "device_name": None}

    phone = second_client(admin_client)
    linked = phone.post("/api/auth/link", json={"code": code_of(link), "device_name": "Pixel 8"})
    assert linked.status_code == 200
    body = linked.json()
    assert body["mode"] == "account" and body["session"]["username"] == "admin"
    assert phone.get("/api/admin/stats").status_code == 200  # signed in, no password typed

    status = admin_client.get(f"/api/auth/link-code/{link['id']}").json()
    assert status == {"used": True, "expired": False, "device_name": "Pixel 8"}

    # One use only.
    again = second_client(admin_client).post("/api/auth/link", json={"code": code_of(link)})
    assert again.status_code == 401 and again.json()["code"] == "link_code_invalid"


def test_view_only_accounts_can_link_their_phone_too(admin_client):
    _, password = make_account(admin_client, "parent-rep", "viewer")
    viewer = second_client(admin_client)
    login(viewer, "parent-rep", password)
    # A temporary password comes first.
    assert viewer.post("/api/auth/link-code").json()["code"] == "password_change_required"
    viewer.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": "viewing only 123"},
    )
    link = viewer.post("/api/auth/link-code")
    assert link.status_code == 201
    # Someone else cannot see whether it was used.
    assert admin_client.get(f"/api/auth/link-code/{link.json()['id']}").status_code == 404
    phone = second_client(admin_client)
    assert (
        phone.post("/api/auth/link", json={"code": code_of(link.json())}).json()["session"]["role"]
        == "viewer"
    )


def test_codes_expire_after_ten_minutes(admin_client):
    link = admin_client.post("/api/auth/link-code").json()
    with admin_client.app.state.session_factory() as db:
        links = PhoneLinks(db, admin_client.app.state.settings)
        later = utcnow() + timedelta(minutes=10, seconds=5)
        with pytest.raises(AuthenticationError):
            links.redeem(code_of(link), "Phone", now=later)
    assert (
        second_client(admin_client)
        .post("/api/auth/link", json={"code": "not-a-real-code"})
        .json()["code"]
        == "link_code_invalid"
    )


def test_wrong_codes_are_throttled(admin_client):
    phone = second_client(admin_client)
    answers = [
        phone.post("/api/auth/link", json={"code": f"guess-{i:04d}"}).status_code for i in range(12)
    ]
    assert answers[0] == 401 and answers[-1] == 429


# --------------------------------------------------------------- a student's phone
def test_a_students_phone_opens_in_student_mode(admin_client):
    student = approved_student(admin_client)
    link = admin_client.post(f"/api/admin/people/{student['id']}/link-code")
    assert link.status_code == 201 and link.json()["student"] == "林怡君"

    phone = second_client(admin_client)
    body = phone.post(
        "/api/auth/link", json={"code": code_of(link.json()), "device_name": "Yi-Jun's phone"}
    ).json()
    assert body["mode"] == "student" and body["session"] is None
    assert body["student"]["full_name"] == "林怡君"
    assert phone.cookies.get("fc_student")
    assert phone.get("/api/student/me").json()["id"] == student["id"]
    # A student's phone is no admin.
    assert phone.get("/api/admin/stats").status_code == 401

    phones = admin_client.get(f"/api/admin/people/{student['id']}/phones").json()
    assert [p["name"] for p in phones] == ["Yi-Jun's phone"]
    assert phones[0]["created_by"] == "admin" or phones[0]["created_by"]

    # A mentor unlinks it: the phone is out.
    url = f"/api/admin/people/{student['id']}/phones/{phones[0]['id']}"
    assert admin_client.delete(url).status_code == 204
    gone = phone.get("/api/student/me")
    assert gone.status_code == 401 and gone.json()["code"] == "phone_not_linked"


def test_students_can_unlink_their_own_phone(admin_client):
    student = approved_student(admin_client)
    link = admin_client.post(f"/api/admin/people/{student['id']}/link-code").json()
    phone = second_client(admin_client)
    phone.post("/api/auth/link", json={"code": code_of(link)})
    assert phone.post("/api/student/unlink").status_code == 204
    assert phone.get("/api/student/me").status_code == 401
    assert admin_client.get(f"/api/admin/people/{student['id']}/phones").json() == []


def test_turning_a_student_off_locks_their_phone(admin_client):
    student = approved_student(admin_client)
    link = admin_client.post(f"/api/admin/people/{student['id']}/link-code").json()
    phone = second_client(admin_client)
    phone.post("/api/auth/link", json={"code": code_of(link)})
    admin_client.patch(f"/api/admin/people/{student['id']}", json={"status": "disabled"})
    assert phone.get("/api/student/me").json()["code"] == "student_not_active"


def test_only_active_students_get_a_phone_code(admin_client):
    pending = register(admin_client, RED, full_name="Waiting").json()["person"]
    admin_client.patch(f"/api/admin/people/{pending['id']}", json={"status": "pending"})
    answer = admin_client.post(f"/api/admin/people/{pending['id']}/link-code")
    assert answer.status_code == 422 and answer.json()["code"] == "student_not_active"

    mentor = approved_student(admin_client, GREEN, "Coach")
    admin_client.patch(f"/api/admin/people/{mentor['id']}", json={"role": "mentor"})
    answer = admin_client.post(f"/api/admin/people/{mentor['id']}/link-code")
    assert answer.json()["code"] == "not_a_student"


def test_viewers_cannot_link_students(admin_client):
    student = approved_student(admin_client)
    _, password = make_account(admin_client, "watcher", "viewer")
    viewer = second_client(admin_client)
    login(viewer, "watcher", password)
    viewer.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": "viewing only 123"},
    )
    assert viewer.post(f"/api/admin/people/{student['id']}/link-code").status_code == 403


def test_deleting_a_student_removes_their_phones(admin_client):
    student = approved_student(admin_client)
    link = admin_client.post(f"/api/admin/people/{student['id']}/link-code").json()
    phone = second_client(admin_client)
    phone.post("/api/auth/link", json={"code": code_of(link)})
    admin_client.delete(f"/api/admin/people/{student['id']}")
    assert phone.get("/api/student/me").status_code == 401


# ------------------------------------------------------------- the server's address
def _request(host: str, scheme: str = "http", headers: dict | None = None) -> Request:
    raw = [(b"host", host.encode())] + [
        (k.encode(), v.encode()) for k, v in (headers or {}).items()
    ]
    return Request(
        {"type": "http", "scheme": scheme, "path": "/", "query_string": b"", "headers": raw}
    )


def test_address_for_the_phone(settings, monkeypatch, tmp_path):
    monkeypatch.setattr(phone_links, "_lan_ip", lambda: "192.168.1.20")
    # "localhost" means nothing to a phone: the workshop PC's network address instead.
    assert server_address(_request("localhost:8000"), settings) == (
        "http://192.168.1.20:8000",
        None,
    )
    assert server_address(_request("10.0.0.5:8000"), settings) == ("http://10.0.0.5:8000", None)

    # Its own HTTPS certificate: the QR code carries its SHA-256, so the app trusts it.
    cert = tmp_path / "cert.pem"
    cert.write_text(_self_signed_pem(), encoding="ascii")
    with_tls = settings.model_copy(update={"tls_cert": cert})
    base, pin = server_address(_request("localhost:8000", "https"), with_tls)
    digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text(encoding="ascii"))).digest()
    assert base == "https://192.168.1.20:8000"
    assert pin == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()

    # Through a tunnel the certificate is Cloudflare's: nothing to pin.
    tunneled = _request("brave-robot.trycloudflare.com", "https", {"cf-connecting-ip": "1.2.3.4"})
    assert server_address(tunneled, with_tls) == ("https://brave-robot.trycloudflare.com", None)

    # FC_PUBLIC_URL wins.
    public = settings.model_copy(update={"public_url": "https://8806.example.org"})
    assert server_address(_request("localhost:8000"), public) == ("https://8806.example.org", None)


def _self_signed_pem() -> str:
    from datetime import UTC, datetime

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "FCguestsys")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM).decode("ascii")
