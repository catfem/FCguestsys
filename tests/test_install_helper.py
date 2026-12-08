"""scripts/install_helper.py: the install steps shared by install.sh and install.ps1."""

from __future__ import annotations

import importlib.util
import ssl
from pathlib import Path

import pytest

from app.config import Settings

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("install_helper", REPO / "scripts/install_helper.py")
helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(helper)


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project folder with only .env.example, wired into the helper's paths."""
    (tmp_path / ".env.example").write_bytes((REPO / ".env.example").read_bytes())
    data = tmp_path / "data"
    paths = {
        "ROOT": tmp_path,
        "ENV": tmp_path / ".env",
        "EXAMPLE": tmp_path / ".env.example",
        "DATA": data,
        "TLS": data / "tls",
        "LAUNCHER": data / "run-server.cmd",
        "PASSWORD_MARKER": data / ".admin-password-generated",
    }
    for name, value in paths.items():
        monkeypatch.setattr(helper, name, value)
    monkeypatch.chdir(tmp_path)
    for key in ("LOCATION", "LOCATION_ZH", "CLOSING_TIME", "LANGUAGE"):
        monkeypatch.delenv(f"FC_INSTALL_{key}", raising=False)
    monkeypatch.delenv("FC_INSTALL_ADMIN_USER", raising=False)
    monkeypatch.delenv("FC_INSTALL_ADMIN_PASSWORD", raising=False)
    return tmp_path


def parse(*argv: str):
    return helper.build_parser().parse_args(list(argv))


class FakeTerminal:
    def __init__(self, answers: list[str], secrets: list[str]) -> None:
        self.answers, self.secrets, self.questions = answers, secrets, []

    def ask(self, question: str, default: str) -> str:
        self.questions.append(question)
        return self.answers.pop(0) or default

    def secret(self, prompt: str) -> str:
        return self.secrets.pop(0)


# ------------------------------------------------------------------ .env
def test_values_round_trip_through_the_apps_parser(project):
    env = project / ".env"
    env.write_text("# keep me\nexport FC_LOCATION_NAME=old\nOTHER=1\n", encoding="utf-8")
    tricky = '崇光 · it\'s "quoted" $HOME #not-a-comment \\ end'

    helper.env_set("FC_LOCATION_NAME", tricky)
    helper.env_set("FC_NEW", "x")

    assert helper.env_get("FC_LOCATION_NAME") == tricky
    assert Settings(_env_file=env).location_name == tricky
    text = env.read_bytes().decode("utf-8")
    assert text.startswith("# keep me\nFC_LOCATION_NAME='")
    assert "OTHER=1\n" in text and text.endswith("FC_NEW='x'\n") and "\r" not in text


def test_settings_read_env_as_utf8():
    # Windows would otherwise read .env in the local code page and garble Chinese names.
    assert Settings.model_config["env_file_encoding"] == "utf-8"


# ------------------------------------------------------------- configure
def test_configure_without_questions(project, monkeypatch, capsys):
    monkeypatch.setenv("FC_INSTALL_LOCATION_ZH", "崇光高中 · 機器人工作室 B1")
    monkeypatch.setenv("FC_INSTALL_LANGUAGE", "zh-TW")
    assert helper.main(["configure", "--no-input", "--closing-time", "21:30", "--step", "5"]) == 0

    password = helper.env_get("FC_ADMIN_PASSWORD")
    assert len(password) >= 15 and password not in helper.WEAK_PASSWORDS
    assert helper.env_get("FC_SECRET_KEY") and helper.env_get("FC_ADMIN_USERNAME") == "admin"
    assert helper.env_get("FC_LOCATION_NAME_ZH") == "崇光高中 · 機器人工作室 B1"
    assert helper.env_get("FC_DEFAULT_LANGUAGE") == "zh-Hant"
    assert helper.env_get("FC_CLOSING_TIME") == "21:30"
    assert (project / ".env").stat().st_mode & 0o777 == 0o600
    out = capsys.readouterr().out
    assert "05  Writing settings to .env" in out and "Generated an admin password" in out
    assert "Closing time 21:30: mentors still in are notified" in out

    # The summary shows a generated password once; a second install keeps it.
    helper.main(["summary", "--port", "8123"])
    assert password in capsys.readouterr().out
    helper.main(["configure", "--no-input"])
    assert helper.env_get("FC_ADMIN_PASSWORD") == password
    helper.main(["summary", "--port", "8123"])
    out = capsys.readouterr().out
    assert password not in out and "Keeping the existing admin password" in out
    assert "http://localhost:8123/admin" in out


def test_configure_asks_and_checks_answers(project, capsys):
    (project / ".env").write_bytes((project / ".env.example").read_bytes())
    helper.env_set("FC_DEFAULT_LANGUAGE", "auto")
    terminal = FakeTerminal(
        answers=["Workshop B", "", "jp", "en"],
        secrets=["short", "long enough pw", "different", "long enough pw", "long enough pw"],
    )
    helper.configure(parse("configure"), terminal)

    assert helper.env_get("FC_ADMIN_PASSWORD") == "long enough pw"
    assert not helper.PASSWORD_MARKER.exists()  # typed in, so not shown again at the end
    assert helper.env_get("FC_LOCATION_NAME") == "Workshop B"
    assert helper.env_get("FC_LOCATION_NAME_ZH") == "崇光高中 · 機器人工作室"  # Enter keeps it
    assert helper.env_get("FC_DEFAULT_LANGUAGE") == "en"
    err = capsys.readouterr().err
    assert "at least 10 characters" in err and "did not match" in err and "Type auto" in err


def test_options_are_validated(project):
    for argv in (["configure", "--closing-time", "25:00"], ["configure", "--language", "jp"]):
        with pytest.raises(SystemExit):
            helper.main(argv)


# ------------------------------------------------------------ launcher
def test_windows_launcher(project):
    helper.write_launcher(parse("launcher", "--port", "8123"))
    raw = helper.LAUNCHER.read_bytes()
    text = raw.decode("ascii")
    assert text.count("\r\n") == text.count("\n")  # CRLF throughout, as cmd.exe expects
    expected = (
        r".venv\Scripts\python.exe scripts\serve.py app.main:create_app --factory "
        r"--host 0.0.0.0 --port 8123 --proxy-headers >> data\server.log 2>&1"
    )
    assert expected in text and 'cd /d "%~dp0.."' in text
    # install.ps1 stops a running server by matching its command line, launcher included.
    assert "app.main:create_app" in expected and "--port 8123" in expected

    helper.TLS.mkdir(parents=True)
    (helper.TLS / "cert.pem").write_text("x")
    (helper.TLS / "key.pem").write_text("x")
    helper.write_launcher(parse("launcher", "--port", "8123"))
    assert r"--ssl-keyfile data\tls\key.pem --ssl-certfile data\tls\cert.pem" in (
        helper.LAUNCHER.read_text(encoding="ascii")
    )

    with pytest.raises(helper.InstallError):
        helper.write_launcher(parse("launcher", "--host", "0.0.0.0 & calc"))


# ---------------------------------------------------------------- cert
def test_certificate_is_usable_and_kept(project, capsys):
    pytest.importorskip("cryptography")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes

    helper.make_cert(parse("cert"))
    cert_path, key_path = helper.TLS / "cert.pem", helper.TLS / "key.pem"
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert_path, key_path)
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "localhost" in names.get_values_for_type(x509.DNSName)
    assert key_path.stat().st_mode & 0o777 == 0o600

    # The same fingerprint the phone app computes over the DER bytes.
    expected = cert.fingerprint(hashes.SHA256())
    assert helper.cert_fingerprint() == expected.hex(":").upper()

    before = cert_path.read_bytes()
    helper.make_cert(parse("cert"))
    assert cert_path.read_bytes() == before
    assert "Keeping the certificate" in capsys.readouterr().out


def test_wait_gives_up_on_a_closed_port(project):
    assert helper.wait(parse("wait", "--port", "1", "--seconds", "1")) == 1


def test_configure_retires_the_old_match_threshold(project, capsys):
    # .env written from an older .env.example, which spelled out the default of then.
    (project / ".env").write_text("FC_SECRET_KEY='x'\nFC_MATCH_THRESHOLD=0.40\n", encoding="utf-8")
    helper.main(["configure", "--no-input"])
    assert helper.env_get("FC_MATCH_THRESHOLD") == ""
    assert Settings(_env_file=project / ".env").match_threshold == 0.50
    assert "FC_MATCH_THRESHOLD was at its old default" in capsys.readouterr().out

    # A value someone chose stays.
    helper.env_set("FC_MATCH_THRESHOLD", "0.5")
    helper.main(["configure", "--no-input"])
    assert helper.env_get("FC_MATCH_THRESHOLD") == "0.5"
