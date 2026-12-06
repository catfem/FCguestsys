"""scripts/tunnel.py: publishing through a Cloudflare Tunnel, and FC_CORS_ORIGINS."""

from __future__ import annotations

import argparse
import importlib.util
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import uvicorn
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app
from tests.conftest import FakeEngine, LanClient

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
_spec = importlib.util.spec_from_file_location("tunnel", REPO / "scripts/tunnel.py")
tunnel = importlib.util.module_from_spec(_spec)
sys.modules["tunnel"] = tunnel  # dataclasses resolve their module via sys.modules
_spec.loader.exec_module(tunnel)
helper = sys.modules["install_helper"]


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch):
    """The checks talk to 127.0.0.1 directly, not through this machine's proxy."""
    for name in (
        "HTTPS_PROXY",
        "HTTP_PROXY",
        "https_proxy",
        "http_proxy",
        "ALL_PROXY",
        "all_proxy",
    ):
        monkeypatch.delenv(name, raising=False)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def live_server(settings):
    """The real app on a real port, as cloudflared would reach it."""
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(settings, FakeEngine()), host="127.0.0.1", port=port, log_level="error"
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        assert time.monotonic() < deadline, "the server did not start"
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)


# ------------------------------------------------------------- cloudflared
@pytest.mark.parametrize(
    ("system", "machine", "asset"),
    [
        ("Windows", "AMD64", "cloudflared-windows-amd64.exe"),
        ("Linux", "x86_64", "cloudflared-linux-amd64"),
        ("Linux", "aarch64", "cloudflared-linux-arm64"),
        ("Linux", "armv7l", "cloudflared-linux-arm"),
        ("Darwin", "arm64", "cloudflared-darwin-arm64.tgz"),
        ("Darwin", "x86_64", "cloudflared-darwin-amd64.tgz"),
    ],
)
def test_picks_the_cloudflared_build_for_this_computer(system, machine, asset):
    assert tunnel.asset_name(system, machine) == asset


def test_no_build_for_an_unknown_computer_says_where_to_get_one():
    with pytest.raises(helper.InstallError, match="Install it yourself"):
        tunnel.asset_name("Plan9", "mips")


def test_reads_the_published_checksum_from_the_release_notes():
    notes = (
        "Some changes.\n\nSHA256 Hashes:\n"
        f"cloudflared-linux-amd64: {'a' * 64}\n"
        f"cloudflared-linux-amd64.deb: {'b' * 64}\n"
    )
    assert tunnel.published_sha256(notes, "cloudflared-linux-amd64") == "a" * 64
    assert tunnel.published_sha256(notes, "cloudflared-linux-arm64") is None


def test_macos_build_is_unpacked_from_its_archive(tmp_path):
    import io
    import tarfile

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        data = b"#!fake cloudflared"
        member = tarfile.TarInfo("cloudflared")
        member.size = len(data)
        archive.addfile(member, io.BytesIO(data))
    assert tunnel._single_file_from_tgz(buffer.getvalue(), "cloudflared") == b"#!fake cloudflared"


def test_token_accepts_the_whole_install_command_from_the_dashboard():
    token = "eyJhIjoiNGQ" + "x" * 60
    assert tunnel._token(token) == token
    assert tunnel._token(f"cloudflared.exe service install {token}") == token
    assert tunnel._token(f"sudo cloudflared service install {token}") == token
    with pytest.raises(argparse.ArgumentTypeError):
        tunnel._token("not-a-token")


def test_foreground_needs_a_token(capsys):
    with pytest.raises(SystemExit):
        tunnel.main(["--foreground"])
    assert "--foreground and --reinstall go with --token" in capsys.readouterr().err


# ------------------------------------------------------------------ check
def test_check_passes_when_get_and_post_reach_the_server(live_server):
    seen = []
    assert tunnel.check(live_server, out=seen.append)
    assert seen == [
        "GET  /api/health reaches the server (200)",
        "POST /api/auth/login reaches the server (422)",
    ]


def test_finds_the_local_server(live_server):
    port = int(live_server.rsplit(":", 1)[1])
    assert tunnel.local_server(port) == f"http://localhost:{port}"
    assert tunnel.local_server(free_port()) is None


class _Cloudflare(BaseHTTPRequestHandler):
    """What Cloudflare answers when Bot Fight Mode challenges a script: an HTML page."""

    def _challenge(self):
        body = b"<!DOCTYPE html><title>Just a moment...</title>"
        self.send_response(403)
        self.send_header("Content-Type", "text/html; charset=UTF-8")
        self.send_header("cf-mitigated", "challenge")
        self.send_header("Server", "cloudflare")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _challenge

    def log_message(self, *args):
        pass


def test_check_explains_a_cloudflare_challenge(capsys):
    server = HTTPServer(("127.0.0.1", 0), _Cloudflare)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert not tunnel.check(f"http://127.0.0.1:{server.server_port}")
    finally:
        server.shutdown()
    err = capsys.readouterr().err
    assert "Cloudflare blocked the request (403)" in err and "Bot Fight Mode" in err


def test_explains_the_usual_tunnel_errors():
    html = {"content-type": "text/html"}
    assert "cannot reach the server" in tunnel.explain(tunnel.Answer(502, html, b"<html>"))
    assert "Is cloudflared running" in tunnel.explain(tunnel.Answer(530, html, b"<html>"))


def test_explains_cloudflare_error_numbers():
    html = {"content-type": "text/html"}
    page = (
        b'<title>Direct IP access not allowed | Cloudflare</title><span class="cf-error-type">'
        b'Error</span>\n<span class="cf-error-code">1003</span>'
    )
    for answer in (
        tunnel.Answer(403, html, page),
        tunnel.Answer(403, {"content-type": "text/plain"}, b"error code: 1003"),
    ):
        why = tunnel.explain(answer)
        assert "error 1003" in why and "by its name" in why and "firewall" in why
    assert "error 1033" in tunnel.explain(tunnel.Answer(530, html, b"<h1>Error 1033</h1>"))
    # The server's own JSON is never read as a Cloudflare page.
    server = tunnel.Answer(403, {"content-type": "application/json"}, b'{"detail": "Error 1003"}')
    assert tunnel.cloudflare_error(server) is None


@pytest.mark.parametrize(
    "address",
    ["https://104.21.3.4", "104.21.3.4", "https://[2606:4700::1]:443", "http://1.2.3.4/x"],
)
def test_ip_addresses_are_refused_with_the_reason(address):
    with pytest.raises(argparse.ArgumentTypeError, match="error 1003"):
        tunnel._public_url(address)
    assert tunnel._public_url("https://8806.example.org/") == "https://8806.example.org"


# ------------------------------------------------------------ quick tunnel
def test_quick_tunnel_prints_its_address_and_checks_it(tmp_path, monkeypatch, capsys):
    fake = tmp_path / "cloudflared"
    fake.write_text(
        "import sys, time\n"
        "print('2026-12-03T15:00:00Z INF Requesting new quick Tunnel on trycloudflare.com...')\n"
        "print('2026-12-03T15:00:01Z INF |  https://brave-little-robot.trycloudflare.com   |')\n"
        "sys.stdout.flush()\n"
        "time.sleep(0.5)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(tunnel, "LOG", tmp_path / "tunnel.log")
    checked = []
    monkeypatch.setattr(tunnel, "check", lambda url, **_: checked.append(url) or True)
    monkeypatch.setattr(tunnel.subprocess, "Popen", _python_popen(fake))
    monkeypatch.setattr(helper, "ENV", tmp_path / ".env")

    assert tunnel.quick(argparse.Namespace(), Path("cloudflared"), "http://localhost:8000") == 0
    out = capsys.readouterr()
    assert "https://brave-little-robot.trycloudflare.com/admin" in out.out
    assert checked == ["https://brave-little-robot.trycloudflare.com"]
    # A public address: kiosks need pairing, written to .env before the address is shown.
    assert helper.env_get("FC_KIOSK_ACCESS", tmp_path / ".env") == "paired"
    assert "FC_KIOSK_ACCESS=paired" in out.out
    assert "trycloudflare" in (tmp_path / "tunnel.log").read_text(encoding="utf-8")


def _python_popen(script: Path):
    """Popen that runs `script` with this Python instead of the real cloudflared."""
    real = tunnel.subprocess.Popen

    def popen(command, **kwargs):
        assert command[1:4] == ["tunnel", "--no-autoupdate", "--url"]
        return real([sys.executable, str(script)], **kwargs)

    return popen


# ------------------------------------------------------------------- .env
def test_allow_origin_and_paired_write_env(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("FC_CORS_ORIGINS='https://a.example.org'\n", encoding="utf-8")
    monkeypatch.setattr(helper, "ENV", env)
    tunnel.allow_origins(["https://b.example.org", "https://a.example.org"])
    assert helper.env_get("FC_CORS_ORIGINS", env) == "https://a.example.org,https://b.example.org"
    with pytest.raises(argparse.ArgumentTypeError):
        tunnel.check_origin("https://example.org/path")


# ------------------------------------------------------------------- CORS
def test_cors_lets_listed_sites_read_the_public_api(settings):
    settings = settings.model_copy(update={"cors_origins": "https://8806web.example.org"})
    with LanClient(create_app(settings, FakeEngine())) as client:
        allowed = {"Origin": "https://8806web.example.org"}
        status = client.get("/api/kiosk/status", headers=allowed)
        assert status.headers["access-control-allow-origin"] == "https://8806web.example.org"
        assert "access-control-allow-credentials" not in status.headers  # no admin cookie
        preflight = client.options(
            "/api/kiosk/status",
            headers={**allowed, "Access-Control-Request-Method": "POST"},
        )
        assert preflight.status_code == 200
        other = client.get("/api/kiosk/status", headers={"Origin": "https://elsewhere.example"})
        assert "access-control-allow-origin" not in other.headers


def test_no_cors_by_default(client):
    response = client.get("/api/kiosk/status", headers={"Origin": "https://8806web.example.org"})
    assert "access-control-allow-origin" not in response.headers


def test_cors_origins_must_be_origins():
    with pytest.raises(ValidationError, match="FC_CORS_ORIGINS"):
        Settings(cors_origins="https://example.org/api")
    assert Settings(cors_origins="https://a.org, *").cors_origin_list == ["https://a.org", "*"]
