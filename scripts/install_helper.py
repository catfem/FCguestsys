#!/usr/bin/env python3
"""Install steps shared by install.sh (Linux, macOS) and install.ps1 (Windows).

Both installers find Python, fetch the project and build .venv, then run this script with the
virtualenv's Python from the project folder:

  configure    write .env: secret key, admin login, location names, closing time, language
  self-check   start the real server on a spare port and ask it for its pages
  cert         create a self-signed HTTPS certificate in data/tls/
  launcher     write data/run-server.cmd, which starts the server on Windows
  wait         wait until the server answers (after a service was started)
  summary      print the addresses, a newly generated admin password, and how to start
               (--restored: the accounts came from a backup)

Values that may contain spaces or quotes (location names, the admin password) can also be
given in FC_INSTALL_* environment variables, so no shell has to quote them.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import ipaddress
import os
import re
import secrets
import shlex
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TextIO

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
EXAMPLE = ROOT / ".env.example"
DATA = ROOT / "data"
TLS = DATA / "tls"
LAUNCHER = DATA / "run-server.cmd"
# Marks that this run generated the admin password, so `summary` shows it once. Holds no secret.
PASSWORD_MARKER = DATA / ".admin-password-generated"

WINDOWS = os.name == "nt"
WEAK_PASSWORDS = {"", "admin", "change-me"}
MIN_PASSWORD = 10
CLOSING = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")
PUBLIC_URL = re.compile(r"^https://[a-z0-9.-]+\.[a-z]{2,}(:\d+)?$", re.IGNORECASE)
HOST = re.compile(r"^[A-Za-z0-9.:\-]+$")
LANGUAGES = {
    "auto": "auto",
    "en": "en",
    "zh-hant": "zh-Hant",
    "zh-tw": "zh-Hant",
    "zh-hk": "zh-Hant",
    "zh-mo": "zh-Hant",
    "zh_tw": "zh-Hant",
    "zh_hk": "zh-Hant",
}


class InstallError(Exception):
    """Stops the install with a message for the person running it."""


# ------------------------------------------------------------------ output
def _ansi_enabled() -> bool:
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if not WINDOWS:
        return True
    try:  # Windows 10+ consoles understand ANSI colours once asked to.
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        return bool(
            kernel32.GetConsoleMode(handle, ctypes.byref(mode))
            and kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        )
    except (AttributeError, OSError):
        return False


COLOR = _ansi_enabled()
# The classic Windows console font has no check mark; Windows Terminal does.
MARK = "✓" if not WINDOWS or os.environ.get("WT_SESSION") else "ok"


def _style(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if COLOR else text


def step(number: int, text: str) -> None:
    print(f"\n{_style('1', f'{number:02d}  {text}')}", flush=True)


def info(text: str) -> None:
    print(f"    {text}", flush=True)


def ok(text: str) -> None:
    print(f"    {_style('32', MARK)} {text}", flush=True)


def warn(text: str) -> None:
    print(f"    {_style('33', '!')} {text}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- prompts
class Terminal:
    """The person's console, even when stdin/stdout are pipes (curl ... | bash)."""

    def __init__(self) -> None:
        self._io: tuple[TextIO, TextIO] | None = None

    def _open(self) -> tuple[TextIO, TextIO]:
        if self._io is None:
            names = ("CONIN$", "CONOUT$") if WINDOWS else ("/dev/tty", "/dev/tty")
            try:
                self._io = (
                    open(names[0], encoding="utf-8"),  # noqa: SIM115 — kept open for later prompts
                    open(names[1], "w", encoding="utf-8"),  # noqa: SIM115
                )
            except OSError:
                self._io = (sys.stdin, sys.stdout)
        return self._io

    def ask(self, question: str, default: str) -> str:
        reader, writer = self._open()
        writer.write(f"    {question} [{default}]: ")
        writer.flush()
        answer = reader.readline()
        return answer.strip() or default

    @staticmethod
    def secret(prompt: str) -> str:
        import getpass

        return getpass.getpass(f"    {prompt}")


# -------------------------------------------------------------------- .env
def env_get(key: str, path: Path | None = None) -> str:
    """Read one value with the same parser the app uses (python-dotenv)."""
    from dotenv import dotenv_values

    path = path or ENV
    if not path.exists():
        return ""
    return dotenv_values(path, encoding="utf-8").get(key) or ""


def env_set(key: str, value: str, path: Path | None = None) -> None:
    """Replace or append KEY=VALUE, single-quoted so $ " # and spaces stay literal."""
    path = path or ENV
    quoted = "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    pattern = re.compile(rf"^\s*(export\s+)?{re.escape(key)}\s*=")
    for i, line in enumerate(lines):
        if pattern.match(line):
            lines[i] = f"{key}={quoted}"
            break
    else:
        lines.append(f"{key}={quoted}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def restrict(path: Path) -> None:
    """Make a secret file readable only by the current user."""
    if not WINDOWS:
        path.chmod(0o600)
        return
    try:
        whoami = subprocess.run(
            ["whoami", "/user", "/fo", "csv", "/nh"],
            capture_output=True,
            text=True,
            errors="replace",
            check=True,
        )
        sid = whoami.stdout.strip().split(",")[-1].strip('"')
        if not sid.startswith("S-1-"):
            raise ValueError(sid)
        # Only this user and SYSTEM (for backups); no inherited "Users" access.
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"*{sid}:F", "*S-1-5-18:F"],
            capture_output=True,
            check=True,
        )
    except (OSError, ValueError, subprocess.CalledProcessError):
        warn(f"Could not limit who can read {path.name}; it holds the admin password.")


def normalize_language(value: str) -> str | None:
    return LANGUAGES.get(value.strip().lower())


# --------------------------------------------------------------- configure
def _updater():
    """scripts/update.py, for the settings both it and the installers bring up to date."""
    path = Path(__file__).with_name("update.py")
    spec = importlib.util.spec_from_file_location("fc_update", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def configure(args: argparse.Namespace, terminal: Terminal | None = None) -> None:
    step(args.step, "Writing settings to .env")
    interactive = not args.no_input
    terminal = terminal or Terminal()

    if not ENV.exists():
        ENV.write_bytes(EXAMPLE.read_bytes())
        info("Created .env from .env.example")
    restrict(ENV)
    for name in _updater().retire_old_defaults(ENV):
        info(f"{name} was at its old default: the new default applies now")

    if not env_get("FC_SECRET_KEY"):
        env_set("FC_SECRET_KEY", secrets.token_urlsafe(32))
        ok("Generated FC_SECRET_KEY (keeps admins signed in across restarts)")

    if args.admin_user:
        env_set("FC_ADMIN_USERNAME", args.admin_user)
    if not env_get("FC_ADMIN_USERNAME"):
        env_set("FC_ADMIN_USERNAME", "admin")

    _configure_password(args, interactive, terminal)

    if args.location:
        env_set("FC_LOCATION_NAME", args.location)
    elif interactive:
        current = env_get("FC_LOCATION_NAME") or "Robotics workshop"
        env_set("FC_LOCATION_NAME", terminal.ask("Workshop name on the kiosk (English)", current))
    if args.location_zh:
        env_set("FC_LOCATION_NAME_ZH", args.location_zh)
    elif interactive:
        current = env_get("FC_LOCATION_NAME_ZH") or "機器人工作室"
        env_set("FC_LOCATION_NAME_ZH", terminal.ask("Workshop name on the kiosk (中文)", current))
    ok(f"Kiosk location: {env_get('FC_LOCATION_NAME')} / {env_get('FC_LOCATION_NAME_ZH')}")

    if args.closing_time:
        env_set("FC_CLOSING_TIME", args.closing_time)
    closing = env_get("FC_CLOSING_TIME") or "00:00"
    if env_get("FC_AUTO_SIGN_OUT").strip().lower() in {"0", "false", "no", "off"}:
        ok(f"Closing time {closing}: mentors still in are notified; automatic sign-out is off")
    else:
        ok(f"Closing time {closing}: mentors still in are notified; late nights are noted")

    if args.language:
        env_set("FC_DEFAULT_LANGUAGE", args.language)
    elif interactive and env_get("FC_DEFAULT_LANGUAGE") in {"", "auto"}:
        while True:
            answer = terminal.ask("Interface language: auto, en or zh-Hant (繁體中文)", "auto")
            chosen = normalize_language(answer)
            if chosen:
                env_set("FC_DEFAULT_LANGUAGE", chosen)
                break
            warn("Type auto, en or zh-Hant.")
    _configure_public_url(args)

    language = env_get("FC_DEFAULT_LANGUAGE")
    if language == "en":
        ok("Interface language: English")
    elif language == "zh-Hant":
        ok("Interface language: 繁體中文 (Traditional Chinese)")
    else:
        ok("Interface language: follows each browser (English or 繁體中文)")


def _configure_public_url(args: argparse.Namespace) -> None:
    """A public address (Cloudflare Tunnel) means only paired screens may run the kiosk."""
    if args.public_url == "off":
        env_set("FC_PUBLIC_URL", "")
        ok("Not published on the internet (FC_PUBLIC_URL cleared)")
        return
    if args.public_url:
        env_set("FC_PUBLIC_URL", args.public_url)
        env_set("FC_KIOSK_ACCESS", "paired")
    url = env_get("FC_PUBLIC_URL")
    if not url:
        return
    ok(f"Public address: {url}")
    if env_get("FC_KIOSK_ACCESS") == "paired":
        ok("Only kiosk screens an admin pairs can use the camera (FC_KIOSK_ACCESS=paired)")
    else:
        warn("FC_KIOSK_ACCESS is not 'paired': anyone who finds the address can use the kiosk.")


def _configure_password(args: argparse.Namespace, interactive: bool, terminal: Terminal) -> None:
    PASSWORD_MARKER.unlink(missing_ok=True)
    if args.admin_password:
        env_set("FC_ADMIN_PASSWORD", args.admin_password)
        ok("Admin password set from the command line")
        return
    if env_get("FC_ADMIN_PASSWORD") not in WEAK_PASSWORDS:
        ok("Keeping the existing admin password")
        return

    password = ""
    while interactive:
        first = terminal.secret("Admin password (empty = generate one): ")
        if not first:
            break
        if len(first) < MIN_PASSWORD:
            warn(f"Use at least {MIN_PASSWORD} characters.")
            continue
        if terminal.secret("Repeat the password: ") == first:
            password = first
            break
        warn("The passwords did not match.")

    if password:
        env_set("FC_ADMIN_PASSWORD", password)
        ok("Admin password saved")
    else:
        env_set("FC_ADMIN_PASSWORD", secrets.token_urlsafe(15))
        DATA.mkdir(exist_ok=True)
        PASSWORD_MARKER.touch()
        ok("Generated an admin password (shown at the end)")


# -------------------------------------------------------------- self-check
def self_check(args: argparse.Namespace) -> None:
    """Start the real server on a spare local port, fetch a few pages, stop it."""
    step(args.step, "Checking that the server can start")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    started = time.monotonic()
    command = [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory"]
    command += ["--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"]
    proc = subprocess.Popen(
        command,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    base = f"http://127.0.0.1:{port}"
    try:
        while True:
            if proc.poll() is not None:
                print(proc.stdout.read() if proc.stdout else "")
                raise InstallError("The server did not start (its output is above).")
            try:
                health = _fetch_json(f"{base}/api/health", timeout=2)
                break
            except OSError:
                if time.monotonic() - started > 60:
                    raise InstallError("The server did not answer within 60 seconds.") from None
                time.sleep(0.5)
        with _opener().open(f"{base}/", timeout=5) as response:
            if response.status != 200:
                raise InstallError(f"The kiosk page returned {response.status}.")
        _fetch_json(f"{base}/api/kiosk/config")["location_name"]
        _fetch_json(f"{base}/api/kiosk/status")["closes_at"]  # time zone and closing time
        elapsed = time.monotonic() - started
        ok(
            f"Version {health['version']} answered in {elapsed:.1f} s; "
            "kiosk page, config and status OK"
        )
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _opener(verify: bool = True) -> urllib.request.OpenerDirector:
    handlers: list[urllib.request.BaseHandler] = [urllib.request.ProxyHandler({})]  # never a proxy
    if not verify:  # our own self-signed certificate on this machine
        handlers.append(urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
    return urllib.request.build_opener(*handlers)


def _fetch_json(url: str, timeout: float = 5) -> dict:
    import json

    with _opener().open(url, timeout=timeout) as response:
        return json.load(response)


# -------------------------------------------------------------- network
def lan_ip() -> str:
    """This machine's address on the local network (no packet is sent)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 9))
        return sock.getsockname()[0]
    except OSError:
        return ""
    finally:
        sock.close()


def has_tls() -> bool:
    return (TLS / "cert.pem").is_file() and (TLS / "key.pem").is_file()


def cert_fingerprint() -> str:
    """SHA-256 of the HTTPS certificate, as the Android app shows it before trusting it."""
    import hashlib

    der = ssl.PEM_cert_to_DER_cert((TLS / "cert.pem").read_text(encoding="ascii"))
    return hashlib.sha256(der).digest().hex(":").upper()


# -------------------------------------------------------------------- cert
def make_cert(args: argparse.Namespace) -> None:
    step(args.step, "Creating a self-signed HTTPS certificate")
    if has_tls():
        ok("Keeping the certificate in data/tls/")
        return
    x509, hashes, serialization, rsa, oid = _cryptography()

    dns = ["localhost"]
    hostname = socket.gethostname()
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", hostname) and hostname not in dns:
        dns.append(hostname)
    ips = ["127.0.0.1"] + ([lan] if (lan := lan_ip()) and lan != "127.0.0.1" else [])
    names = [x509.DNSName(n) for n in dns] + [x509.IPAddress(ipaddress.ip_address(a)) for a in ips]

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(oid.NameOID.COMMON_NAME, "FCguestsys")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=825))  # the longest Apple devices accept
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    TLS.mkdir(parents=True, exist_ok=True)
    key_path = TLS / "key.pem"
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    restrict(key_path)
    (TLS / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    ok(f"Certificate for {', '.join(dns + ips)} (valid 825 days)")
    info("Browsers will warn once per device. Accept the warning, or install data/tls/cert.pem")
    info("as a trusted certificate on that device.")
    info(f"SHA-256 fingerprint (the phone app asks you to check it): {cert_fingerprint()}")


def _cryptography():
    """Import cryptography, installing it into this virtualenv the first time."""
    try:
        importlib.import_module("cryptography.x509")
        missing = False
    except ImportError:
        missing = True
    if missing:
        info("Installing the cryptography package (only needed to make the certificate)")
        pip = [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check"]
        if subprocess.run([*pip, "cryptography>=42"]).returncode:
            raise InstallError("pip could not install cryptography (see the error above).")
        importlib.invalidate_caches()
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509 import oid

    return x509, hashes, serialization, rsa, oid


# ------------------------------------------------------- run command / launcher
def run_arguments(host: str, port: int, windows: bool = WINDOWS) -> list[str]:
    """Arguments after the Python executable that start the server.

    Through scripts/serve.py, which runs uvicorn and installs updates between runs (see
    scripts/update.py); the server can update itself only when it was started this way.
    """
    if not HOST.fullmatch(host):
        raise InstallError(f"'{host}' is not a host address.")
    sep = "\\" if windows else "/"
    args = [f"scripts{sep}serve.py", "app.main:create_app", "--factory"]
    args += ["--host", host, "--port", str(port), "--proxy-headers"]
    if has_tls():
        args += ["--ssl-keyfile", f"data{sep}tls{sep}key.pem"]
        args += ["--ssl-certfile", f"data{sep}tls{sep}cert.pem"]
    return args


def write_launcher(args: argparse.Namespace) -> None:
    """data/run-server.cmd: double-click to run the server; the Windows task runs it with --log."""
    command = " ".join([r".venv\Scripts\python.exe", *run_arguments(args.host, args.port, True)])
    lines = [
        "@echo off",
        "rem Starts the Team 8806 workshop kiosk server. Written by install.ps1; run that again",
        "rem to change the port or HTTPS. Double-click to run it here; Ctrl+C stops it.",
        'cd /d "%~dp0.."',
        "set PYTHONUTF8=1",
        'if /i "%~1"=="--log" (',
        f"  {command} >> data\\server.log 2>&1",
        ") else (",
        f"  {command}",
        ")",
        "",
    ]
    DATA.mkdir(exist_ok=True)
    LAUNCHER.write_text("\r\n".join(lines), encoding="ascii", newline="")


# -------------------------------------------------------------------- wait
def wait(args: argparse.Namespace) -> int:
    host = "127.0.0.1" if args.host in {"0.0.0.0", "::", ""} else args.host
    url = f"{'https' if has_tls() else 'http'}://{host}:{args.port}/api/health"
    deadline = time.monotonic() + args.seconds
    while time.monotonic() < deadline:
        try:
            with _opener(verify=False).open(url, timeout=2) as response:
                if response.status == 200:
                    ok(f"The server answers at {url.removesuffix('/api/health')}")
                    return 0
        except OSError:
            pass
        time.sleep(1)
    warn(f"No answer from {url} after {args.seconds} s.")
    return 1


# ----------------------------------------------------------------- summary
def summary(args: argparse.Namespace) -> None:
    step(args.step, "Done")
    scheme = "https" if has_tls() else "http"
    info(f"Kiosk:  {scheme}://localhost:{args.port}/")
    user = env_get("FC_ADMIN_USERNAME") or "admin"
    info(f"Admin:  {scheme}://localhost:{args.port}/admin   (user: {user})")
    lan = lan_ip()
    if scheme == "https":
        info(_style("2", f"Certificate fingerprint: {cert_fingerprint()}"))
    public = env_get("FC_PUBLIC_URL")
    if public:
        info(f"Public: {public}/admin   (through your Cloudflare Tunnel)")
        pair = "Pair each kiosk screen: sign in there as an admin, then System → Kiosk screens."
        info(_style("2", pair))
    if lan and args.host == "0.0.0.0":
        info(f"On other devices: {scheme}://{lan}:{args.port}/")
        if scheme == "http":
            again = "-Https" if WINDOWS else "--https"
            info(
                _style("2", f"Their camera only works over HTTPS; run the installer with {again}.")
            )
        if WINDOWS and not args.service:
            info(_style("2", "If Windows asks whether Python may accept connections, allow it on"))
            info(_style("2", "private networks, or tablets cannot reach the kiosk."))

    if args.restored:
        # The accounts are the backup's now: the password made for a new one is not used.
        PASSWORD_MARKER.unlink(missing_ok=True)
        info(_style("1", "Sign in with the accounts from the backup, with their own passwords."))
    if PASSWORD_MARKER.exists():
        print(f"\n    {_style('1', 'Admin password: ' + env_get('FC_ADMIN_PASSWORD'))}")
        info(f"Shown once. It is stored in {ENV} (readable only by you).")
        PASSWORD_MARKER.unlink()

    if args.service or args.start:
        return
    print("\n    Start the server with:")
    if WINDOWS:
        info(f"  double-click {LAUNCHER}")
        info(f"  or in PowerShell: & '{LAUNCHER}'")
    else:
        command = [".venv/bin/python", *run_arguments(args.host, args.port)]
        info(f"  cd {shlex.quote(str(ROOT))} && {shlex.join(command)}")


# --------------------------------------------------------------------- CLI
def _closing_time(value: str) -> str:
    if not CLOSING.fullmatch(value):
        raise argparse.ArgumentTypeError("use a 24-hour time like 21:00")
    return value


def _language(value: str) -> str:
    chosen = normalize_language(value)
    if not chosen:
        raise argparse.ArgumentTypeError("use auto, en or zh-Hant")
    return chosen


def _public_url(value: str) -> str:
    value = value.strip().rstrip("/")
    if value.lower() in {"off", "none"}:
        return "off"
    if not PUBLIC_URL.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "use the full https:// address, e.g. https://8806.example.org"
        )
    return value


def _env(name: str) -> str:
    return os.environ.get(f"FC_INSTALL_{name}", "")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name: str, handler: Callable[[argparse.Namespace], int | None]):
        cmd = sub.add_parser(name)
        cmd.set_defaults(handler=handler)
        cmd.add_argument("--step", type=int, default=1, help="number shown before the step title")
        return cmd

    cfg = command("configure", configure)
    cfg.add_argument("--location", default=_env("LOCATION"))
    cfg.add_argument("--location-zh", default=_env("LOCATION_ZH"))
    cfg.add_argument("--closing-time", type=_closing_time, default=_env("CLOSING_TIME") or None)
    cfg.add_argument("--language", type=_language, default=_env("LANGUAGE") or None)
    cfg.add_argument("--admin-user", default=_env("ADMIN_USER"))
    cfg.add_argument("--admin-password", default=_env("ADMIN_PASSWORD"))
    cfg.add_argument("--public-url", type=_public_url, default=_env("PUBLIC_URL") or None)
    cfg.add_argument("--no-input", action="store_true", help="never ask; use defaults")

    command("self-check", self_check)
    command("cert", make_cert)

    for name, handler in (("launcher", write_launcher), ("wait", wait), ("summary", summary)):
        cmd = command(name, handler)
        cmd.add_argument("--host", default="0.0.0.0")
        cmd.add_argument("--port", type=int, default=8000)
        if name == "wait":
            cmd.add_argument("--seconds", type=int, default=60)
        if name == "summary":
            cmd.add_argument("--service", action="store_true")
            cmd.add_argument("--start", action="store_true")
            cmd.add_argument("--restored", action="store_true", help="a backup was restored")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    os.chdir(ROOT)
    try:
        return args.handler(args) or 0
    except InstallError as exc:
        print(f"\n{_style('31', 'Install stopped:')} {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
