"""scripts/fetch.py: downloads with fallbacks when Python cannot check a certificate."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import ssl
import sys
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import fetch  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "download_models", REPO / "scripts/download_models.py"
)
download_models = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(download_models)

BODY = bytes(range(256)) * 1000
CERT_ERROR = urllib.error.URLError(
    ssl.SSLCertVerificationError(1, "certificate verify failed: unable to get local issuer")
)


class FakeResponse(io.BytesIO):
    def __init__(self, data: bytes):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/model.onnx":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(BODY)))
            self.end_headers()
            self.wfile.write(BODY)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_download_saves_the_file(server, tmp_path):
    target = tmp_path / "model.onnx"
    fetch.download(f"{server}/model.onnx", target, out=lambda _: None)
    assert target.read_bytes() == BODY
    assert list(tmp_path.iterdir()) == [target]  # nothing half-written left behind


def test_certificate_failure_tries_the_other_checks(tmp_path, monkeypatch):
    used = []

    def fake_open(url, context, headers, timeout):
        used.append(context)
        if context is None:
            raise CERT_ERROR
        return FakeResponse(BODY)

    monkeypatch.setattr(fetch, "_open", fake_open)
    lines: list[str] = []
    target = tmp_path / "w600k_mbf.onnx"
    fetch.download("https://example.org/w600k_mbf.onnx", target, out=lines.append)
    assert target.read_bytes() == BODY
    assert used[0] is None and isinstance(used[1], ssl.SSLContext)
    assert any("certificate verify failed" in line for line in lines)
    assert lines[-1] == "  trying again with the operating system's certificate check"


def test_other_checks_always_verify_certificates():
    contexts = list(fetch.retry_contexts())
    assert [label for label, _ in contexts] == [
        "the operating system's certificate check",
        "Mozilla's list of certificates",
    ]
    for _, context in contexts:
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname


def test_system_downloader_is_the_last_resort(tmp_path, monkeypatch):
    def fake_open(url, context, headers, timeout):
        raise CERT_ERROR

    monkeypatch.setattr(fetch, "_open", fake_open)

    def fake_tools(url, part):
        write = f"import pathlib; pathlib.Path({str(part)!r}).write_bytes(b'from curl')"
        fail = "import sys; sys.stderr.write('curl: (60) SSL problem'); sys.exit(60)"
        return [
            ("broken", [sys.executable, "-c", fail], {}),
            ("curl", [sys.executable, "-c", write], {}),
        ]

    monkeypatch.setattr(fetch, "tools", fake_tools)
    lines: list[str] = []
    target = tmp_path / "model.onnx"
    fetch.download("https://example.org/model.onnx", target, out=lines.append)
    assert target.read_bytes() == b"from curl"
    assert "  trying again with curl" in lines
    assert "  failed: curl: (60) SSL problem" in lines


def test_other_errors_skip_the_certificate_checks(server, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "tools", lambda url, part: [])
    lines: list[str] = []
    with pytest.raises(fetch.DownloadError) as caught:
        fetch.download(f"{server}/missing.onnx", tmp_path / "missing.onnx", out=lines.append)
    assert "404" in str(caught.value)
    assert "no other way to download" in str(caught.value)
    assert not any("trying again" in line for line in lines)
    assert list(tmp_path.iterdir()) == []


def test_open_url_retries_only_certificate_failures(monkeypatch):
    calls = []

    def fake_open(url, context, headers, timeout):
        calls.append(context)
        if context is None:
            raise CERT_ERROR
        return FakeResponse(b'{"ok": true}')

    monkeypatch.setattr(fetch, "_open", fake_open)
    assert fetch.read("https://api.github.com/x") == b'{"ok": true}'
    assert len(calls) == 2

    def refused(url, context, headers, timeout):
        calls.append(context)
        raise urllib.error.URLError(ConnectionRefusedError("refused"))

    calls.clear()
    monkeypatch.setattr(fetch, "_open", refused)
    with pytest.raises(urllib.error.URLError):
        fetch.read("https://api.github.com/x")
    assert calls == [None]


def test_progress_lines(capsys, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(fetch.time, "monotonic", lambda: now[0])
    piped = fetch.Progress(37_000_000, tty=False, every=5)
    for done, at in ((1_000_000, 1), (9_250_000, 6), (10_000_000, 7), (37_000_000, 12)):
        now[0] = at
        piped.update(done)
    piped.done()
    assert capsys.readouterr().out.splitlines() == [
        "    9.2 of 37.0 MB (25%)",
        "    37.0 of 37.0 MB (100%)",
    ]
    terminal = fetch.Progress(None, tty=True, every=0.25)
    now[0] = 20
    terminal.update(5_000_000)
    terminal.done()
    out = capsys.readouterr().out
    assert out.startswith("\r    5.0 MB") and out.endswith("\r")


def test_models_are_checked_whatever_downloaded_them(tmp_path, monkeypatch, capsys):
    def fake_download(url, target, **kwargs):
        target.write_bytes(b"not the model")

    monkeypatch.setattr(download_models.fetch, "download", fake_download)
    expected = hashlib.sha256(b"the model").hexdigest()
    with pytest.raises(SystemExit):
        download_models.download("m.onnx", "o/r/main/m.onnx", expected, tmp_path)
    assert capsys.readouterr().out.count("checksum mismatch") == 2  # both mirrors
    assert not (tmp_path / "m.onnx").exists()

    def right_download(url, target, **kwargs):
        target.write_bytes(b"the model")

    monkeypatch.setattr(download_models.fetch, "download", right_download)
    download_models.download("m.onnx", "o/r/main/m.onnx", expected, tmp_path)
    assert (tmp_path / "m.onnx").read_bytes() == b"the model"
