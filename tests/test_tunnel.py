"""scripts/tunnel.py: publishing through a Cloudflare Tunnel, and FC_CORS_ORIGINS."""

from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import socket
import sys
import threading
import time
from contextlib import contextmanager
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


@contextmanager
def serve(settings):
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
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(10)


@pytest.fixture
def live_server(settings):
    with serve(settings) as url:
        yield url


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


def _made_up_token(secret_bytes: int = 32) -> str:
    """Shaped like a dashboard token (base64 of JSON), with made-up values."""
    fields = {"a": "0" * 32, "t": "11111111-2222-3333-4444-555555555555"}
    fields["s"] = base64.b64encode(bytes(range(secret_bytes))).decode()
    return base64.b64encode(json.dumps(fields, separators=(",", ":")).encode()).decode()


def test_token_accepts_the_whole_install_command_from_the_dashboard():
    token = _made_up_token()
    assert tunnel._token(token) == token
    assert tunnel._token(f"cloudflared.exe service install {token}") == token
    assert tunnel._token(f"sudo cloudflared service install {token}") == token
    mac = f"brew install cloudflared && sudo cloudflared service install {token}"
    assert tunnel._token(mac) == token
    docker = f"docker run cloudflare/cloudflared:latest tunnel --no-autoupdate run --token {token}"
    assert tunnel._token(docker) == token
    with pytest.raises(argparse.ArgumentTypeError):
        tunnel._token("not-a-token")


@pytest.mark.parametrize("secret_bytes", [32, 33, 34])  # with "=", "==" and no padding
@pytest.mark.parametrize(
    "pasted",
    [
        '"{}"',
        "'{}'",
        "--token={}",
        "TUNNEL_TOKEN={}",
        "{}\u200b",  # an invisible character copied from a web page
        "\ufeff{}\r\n",
        "sudo cloudflared service install {} Copy",
        "PS C:\\> cloudflared.exe service install {}",
    ],
)
def test_token_is_found_however_it_was_pasted(pasted, secret_bytes):
    token = _made_up_token(secret_bytes)
    assert tunnel._token(pasted.format(token)) == token


def test_token_gets_back_lost_padding_and_the_alphabet_cloudflared_reads():
    token = _made_up_token(33)
    assert token.endswith("=")
    assert tunnel._token(token.rstrip("=")) == token
    urlsafe = token.replace("+", "-").replace("/", "_")
    assert tunnel._token(urlsafe) == token


@pytest.mark.parametrize(
    "pasted, says",
    [
        (_made_up_token()[:90], "cut short"),
        ("11111111-2222-3333-4444-555555555555", "tunnel's ID"),
        ("# Add cloudflare gpg key", "not the steps that install cloudflared"),
        (base64.b64encode(b'{"not": "a tunnel"}' * 3).decode(), "cut short"),
    ],
)
def test_token_refusals_say_what_was_pasted_instead(pasted, says):
    with pytest.raises(argparse.ArgumentTypeError, match=says):
        tunnel._token(pasted)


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
    named = "https://8806.example.org"
    assert "Is cloudflared running" in tunnel.explain(tunnel.Answer(530, html, b"<html>"), named)


@pytest.mark.parametrize(
    ("status", "body", "what"),
    [
        (530, b"<html>", "(530)"),
        (530, b"<h1>Error 1033</h1>", "(error 1033)"),
        # Cloudflare answers 530 with a 1xxx page; for a quick address it is never an IP number.
        (530, b'<span class="cf-error-code">1003</span>', "(error 1003)"),
        (403, b"error code: 1003", "(error 1003)"),
    ],
)
def test_explains_a_quick_address_that_nothing_is_connected_to(status, body, what):
    answer = tunnel.Answer(status, {"content-type": "text/html"}, body)
    why = tunnel.explain(answer, "https://wise-otter-blue-lake.trycloudflare.com")
    assert why.startswith(f"Nothing is connected to this quick address {what}")
    assert "new one" in why and "QR code" in why and "7844" in why
    assert "IP" not in why
    # The same page from a named tunnel keeps its own explanation.
    assert "Nothing is connected" not in tunnel.explain(answer, "https://8806.example.org")


def test_quick_tunnels_connect_over_http2_unless_told_otherwise(monkeypatch):
    monkeypatch.setenv("TUNNEL_TRANSPORT_PROTOCOL", "quic")  # left over in the shell
    parser = tunnel.build_parser()
    assert tunnel.tunnel_env(parser.parse_args([]))["TUNNEL_TRANSPORT_PROTOCOL"] == "http2"
    args = parser.parse_args(["--protocol", "quic"])
    assert tunnel.tunnel_env(args)["TUNNEL_TRANSPORT_PROTOCOL"] == "quic"
    with pytest.raises(SystemExit):
        parser.parse_args(["--protocol", "udp"])


def test_reads_the_connection_from_cloudflareds_log():
    line = (
        "2026-12-06T01:02:03Z INF Registered tunnel connection connIndex=0 "
        "connection=4b1e event=0 ip=198.41.200.13 location=tpe01 protocol=http2\n"
    )
    assert tunnel.REGISTERED.search(line)
    assert tunnel.LOG_FIELD.findall(line) == [("location", "tpe01"), ("protocol", "http2")]
    assert not tunnel.REGISTERED.search("ERR Failed to dial a quic connection error=timeout")


class _Proc:
    """cloudflared that keeps running for a number of watch rounds."""

    def __init__(self, rounds: int):
        self.rounds = rounds

    def wait(self, timeout=None):
        if self.rounds:
            self.rounds -= 1
            raise tunnel.subprocess.TimeoutExpired("cloudflared", timeout)
        return 0


def test_watch_says_when_the_address_stops_working_and_when_it_is_back(capsys):
    answers = iter([200, 530, 530, 530, 200])

    class Health(BaseHTTPRequestHandler):
        def do_GET(self):
            status = next(answers)
            ok = status == 200
            body = b'{"ok": true}' if ok else b"<h1>Error 1033</h1>"
            self.send_response(status)
            self.send_header("Content-Type", "application/json" if ok else "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Health)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        tunnel.watch(f"http://127.0.0.1:{server.server_port}", _Proc(5), every=0)
    finally:
        server.shutdown()
    out = capsys.readouterr()
    # One miss is not reported; the second in a row is, once (warnings go to stderr); then that
    # it works again.
    assert out.err.count("stopped reaching the server") == 1 and "error 1033" in out.err
    assert out.out.count("reaches the server again") == 1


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
def _fake_cloudflared(tmp_path: Path, *lines: str) -> Path:
    """A cloudflared that prints a quick tunnel's address, then `lines`, then stops."""
    fake = tmp_path / "cloudflared"
    fake.write_text(
        "import os, sys, time\n"
        "print('2026-12-03T15:00:00Z INF Requesting new quick Tunnel on trycloudflare.com...')\n"
        "print('protocol from env:', os.environ.get('TUNNEL_TRANSPORT_PROTOCOL'))\n"
        "print('2026-12-03T15:00:01Z INF |  https://brave-little-robot.trycloudflare.com   |')\n"
        + "".join(f"print({line!r})\n" for line in lines)
        + "sys.stdout.flush()\n"
        "time.sleep(0.5)\n",
        encoding="utf-8",
    )
    return fake


@pytest.fixture
def quick_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel, "LOG", tmp_path / "tunnel.log")
    monkeypatch.setattr(tunnel, "CONNECT_WAIT", 2)
    monkeypatch.setattr(helper, "ENV", tmp_path / ".env")
    monkeypatch.setenv("HOME", str(tmp_path))  # no ~/.cloudflared/config.yml of this machine
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(tunnel, "server_takes_quick", lambda local: True)
    checked = []
    monkeypatch.setattr(tunnel, "check", lambda url, **_: checked.append(url) or True)
    return checked


def test_quick_tunnel_prints_its_address_and_checks_it(tmp_path, monkeypatch, capsys, quick_setup):
    fake = _fake_cloudflared(
        tmp_path,
        "2026-12-03T15:00:02Z INF Registered tunnel connection connIndex=0 connection=4b1e "
        "event=0 ip=198.41.200.13 location=tpe01 protocol=http2",
    )
    monkeypatch.setattr(tunnel.subprocess, "Popen", _python_popen(fake))
    args = tunnel.build_parser().parse_args([])

    assert tunnel.quick(args, Path("cloudflared"), "http://localhost:8000") == 0
    out = capsys.readouterr()
    assert "https://brave-little-robot.trycloudflare.com/admin" in out.out
    assert "connected to Cloudflare (location tpe01 protocol http2)" in out.out
    assert "7844" not in out.err
    assert quick_setup == ["https://brave-little-robot.trycloudflare.com"]
    # A public address: kiosks need pairing, written to .env before the address is shown.
    assert helper.env_get("FC_KIOSK_ACCESS", tmp_path / ".env") == "paired"
    assert "FC_KIOSK_ACCESS=paired" in out.out
    log = (tmp_path / "tunnel.log").read_text(encoding="utf-8")
    assert "trycloudflare" in log and "protocol from env: http2" in log


def test_quick_tunnel_says_when_cloudflared_cannot_connect(
    tmp_path, monkeypatch, capsys, quick_setup
):
    fake = _fake_cloudflared(
        tmp_path,
        *[
            f"2026-12-03T15:00:0{n}Z ERR Failed to dial a quic connection error=timeout"
            for n in range(9)
        ],
    )
    (tmp_path / ".cloudflared").mkdir()
    (tmp_path / ".cloudflared" / "config.yml").write_text("tunnel: abc\n", encoding="utf-8")
    monkeypatch.setattr(tunnel.subprocess, "Popen", _python_popen(fake))
    args = tunnel.build_parser().parse_args(["--protocol", "quic"])

    assert tunnel.quick(args, Path("cloudflared"), "http://localhost:8000") == 0
    err = capsys.readouterr().err
    assert "config.yml exists" in err and "Rename it" in err
    assert err.count("Failed to dial") == 6 and "more in" in err  # not every retry
    assert "has not connected to Cloudflare" in err and "port 7844 (UDP)" in err
    assert "Or leave out --protocol" in err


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


# ------------------------------------------------- the server's own tunnel first
TOKEN = "eyJhIjoiMTIzNDU2Nzg5MCIsInQiOiJhYmNkZWYiLCJzIjoiWldGemRHVnlJR1ZuWnc9PSJ9"


@pytest.fixture
def no_tunnel_yet(tmp_path, monkeypatch):
    """A fresh install: an empty .env, cloudflared and the server pretended (nothing installed)."""
    env = tmp_path / ".env"
    monkeypatch.setattr(helper, "ENV", env)
    monkeypatch.delenv("FC_ALLOW_QUICK_TUNNEL", raising=False)
    monkeypatch.setattr(tunnel, "ensure_cloudflared", lambda allow_install: Path("cloudflared"))
    monkeypatch.setattr(tunnel, "local_server", lambda port: "http://localhost:8000")
    ran = {}
    monkeypatch.setattr(tunnel, "named", lambda args, *_: ran.setdefault("named", args) and 0)
    monkeypatch.setattr(tunnel, "quick", lambda args, *_: ran.setdefault("quick", args) and 0)
    return env, ran


@pytest.mark.parametrize(
    ("environ", "dotenv", "allowed"),
    [
        (None, None, False),
        (None, "true", True),
        (None, "yes", True),
        (None, "1", True),
        (None, "false", False),
        ("false", "true", False),  # the environment comes first, as for the server
        ("on", None, True),
    ],
)
def test_quick_tunnels_are_off_unless_the_setting_says_so(
    no_tunnel_yet, monkeypatch, environ, dotenv, allowed
):
    env, _ = no_tunnel_yet
    if dotenv is not None:
        env.write_text(f"FC_ALLOW_QUICK_TUNNEL={dotenv}\n", encoding="utf-8")
    if environ is not None:
        monkeypatch.setenv("FC_ALLOW_QUICK_TUNNEL", environ)
    assert tunnel.quick_allowed() is allowed
    assert Settings(_env_file=env).allow_quick_tunnel is allowed


def test_without_a_token_it_checks_the_servers_own_tunnel(no_tunnel_yet, monkeypatch, capsys):
    env, ran = no_tunnel_yet
    env.write_text("FC_PUBLIC_URL='https://8806.example.org'\n", encoding="utf-8")
    monkeypatch.setattr(tunnel, "ensure_cloudflared", lambda **_: pytest.fail("no install"))
    checked = []
    monkeypatch.setattr(tunnel, "check", lambda url, **_: checked.append(url) or True)
    assert tunnel.main([]) == 0
    assert checked == ["https://8806.example.org"] and not ran
    assert "The tunnel works." in capsys.readouterr().out

    monkeypatch.setattr(tunnel, "check", lambda url, **_: False)
    assert tunnel.main([]) == 1
    assert "--token <TOKEN> --url https://8806.example.org" in capsys.readouterr().out


def test_without_a_tunnel_or_a_terminal_it_says_how_to_make_one(no_tunnel_yet, monkeypatch, capsys):
    _, ran = no_tunnel_yet
    monkeypatch.setattr(tunnel, "interactive", lambda: False)
    assert tunnel.main([]) == 1
    err = capsys.readouterr().err
    assert "no tunnel of its own" in err and "--token <TOKEN>" in err
    assert "FC_ALLOW_QUICK_TUNNEL=true" in err and not ran


def test_without_a_tunnel_it_asks_for_one_and_sets_it_up(no_tunnel_yet, monkeypatch, capsys):
    _, ran = no_tunnel_yet
    monkeypatch.setattr(tunnel, "interactive", lambda: True)
    secrets = iter(["not a token", f"sudo cloudflared service install {TOKEN}"])
    monkeypatch.setattr(tunnel, "read_secret", lambda prompt: next(secrets))
    monkeypatch.setattr(tunnel, "read_line", lambda prompt: "8806.example.org")
    assert tunnel.main([]) == 0
    assert "quick" not in ran
    assert ran["named"].token == TOKEN and ran["named"].url == "https://8806.example.org"
    captured = capsys.readouterr()
    assert "Create a tunnel" in captured.out and "not a tunnel token" in captured.err


def _end_of_input(prompt):
    raise EOFError


@pytest.mark.parametrize("read", [lambda prompt: "", _end_of_input], ids=["empty", "ctrl-d"])
def test_asking_stops_without_an_answer(no_tunnel_yet, monkeypatch, capsys, read):
    _, ran = no_tunnel_yet
    monkeypatch.setattr(tunnel, "interactive", lambda: True)
    monkeypatch.setattr(tunnel, "read_secret", read)
    assert tunnel.main([]) == 1
    assert not ran and "no tunnel of its own" in capsys.readouterr().err


def test_a_quick_tunnel_only_when_turned_on(no_tunnel_yet):
    env, ran = no_tunnel_yet
    env.write_text("FC_ALLOW_QUICK_TUNNEL=true\n", encoding="utf-8")
    assert tunnel.main([]) == 0
    assert "quick" in ran and "named" not in ran


def test_a_quick_tunnel_stops_while_the_server_still_refuses_it(
    tmp_path, monkeypatch, capsys, quick_setup
):
    monkeypatch.setattr(tunnel, "server_takes_quick", lambda local: False)
    monkeypatch.setattr(tunnel.subprocess, "Popen", lambda *a, **k: pytest.fail("no cloudflared"))
    args = tunnel.build_parser().parse_args([])
    assert tunnel.quick(args, Path("cloudflared"), "http://localhost:8000") == 1
    captured = capsys.readouterr()
    assert "reads .env only when it starts" in captured.err and "Restart" in captured.out


def test_asks_the_running_server_whether_it_takes_quick_tunnels(settings):
    with serve(settings) as url:
        assert tunnel.server_takes_quick(url) is False
    with serve(settings.model_copy(update={"allow_quick_tunnel": True})) as url:
        assert tunnel.server_takes_quick(url) is True
    assert tunnel.server_takes_quick(f"http://127.0.0.1:{free_port()}") is True  # cannot tell


def test_check_explains_the_servers_refusal():
    body = b'{"detail": "Quick tunnels are off", "code": "quick_tunnel_off", "params": {}}'
    answer = tunnel.Answer(403, {"content-type": "application/json"}, body)
    assert tunnel.explain(answer, "https://brave-robot.trycloudflare.com") == tunnel.QUICK_OFF
