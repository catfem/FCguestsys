#!/usr/bin/env python3
"""Publish the workshop server on the internet through a Cloudflare Tunnel.

tunnel.sh (Linux, macOS) and tunnel.cmd (Windows) run this with the virtualenv's Python:

  tunnel.sh --token <TOKEN> --url https://8806.example.org
      Your own address, from a tunnel made in the Cloudflare dashboard (Zero Trust -> Networks ->
      Tunnels). cloudflared is installed as a service that starts at boot, and .env gets
      FC_PUBLIC_URL and FC_KIOSK_ACCESS=paired. --foreground runs it in this window instead.

  tunnel.sh
      Checks the server's own tunnel (FC_PUBLIC_URL). With none yet, asks for the token and the
      address and sets it up as above.
      With FC_ALLOW_QUICK_TUNNEL=true in .env (for a demonstration) it starts a quick tunnel
      instead: a temporary https://<words>.trycloudflare.com address, no Cloudflare account or
      domain needed, until Ctrl+C. Its address changes every time, so phones and kiosk screens
      lose the server; the server refuses such addresses unless the setting is on.

  tunnel.sh --check https://8806.example.org
      Check that API GET and POST requests reach the server through the tunnel.

cloudflared is the program that runs a tunnel. When it is missing it is installed: with winget on
Windows, Homebrew on macOS, otherwise Cloudflare's own build from GitHub into .tools/ (no admin
rights needed). Wrangler is not needed: it deploys Cloudflare Workers and Pages, not tunnels.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import ctypes
import hashlib
import ipaddress
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# The sibling modules, from any working directory.
import fetch
from install_helper import (
    PUBLIC_URL,
    ROOT,
    WINDOWS,
    InstallError,
    _style,
    env_get,
    env_set,
    info,
    ok,
    step,
    warn,
)

TOOLS = ROOT / ".tools"
LOG = ROOT / "data" / "tunnel.log"
RELEASES = "https://github.com/cloudflare/cloudflared/releases"
RELEASE_API = "https://api.github.com/repos/cloudflare/cloudflared/releases/latest"
# "INF Registered tunnel connection connIndex=0 connection=… ip=198.41.200.13 location=tpe01
# protocol=http2": cloudflared reached Cloudflare and the address can work.
CONNECT_WAIT = 30  # seconds for cloudflared to connect once it has an address
REGISTERED = re.compile(r"Registered tunnel connection\b")
LOG_FIELD = re.compile(r"\b(location|protocol)=(\S+)")
QUICK_URL = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com")
ORIGIN = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?$")
USER_AGENT = "fcguestsys-tunnel-check/1"
QUICK_SETTING = "FC_ALLOW_QUICK_TUNNEL"
TRUE = {"1", "on", "t", "true", "y", "yes"}  # what the server's settings read as "on"
SCRIPT = "tunnel.cmd" if WINDOWS else "./tunnel.sh"
# Where winget puts cloudflared; a window opened before the install does not have it on PATH yet.
WINDOWS_PLACES = [
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "cloudflared",
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "cloudflared",
    Path(os.environ.get("LOCALAPPDATA", r"C:\Users\Default\AppData\Local"))
    / "Microsoft/WinGet/Links",
]


# ----------------------------------------------------------- cloudflared
def exe_name(windows: bool = WINDOWS) -> str:
    return "cloudflared.exe" if windows else "cloudflared"


def find_cloudflared() -> Path | None:
    found = shutil.which("cloudflared")
    if found:
        return Path(found)
    places = [
        TOOLS,
        *(WINDOWS_PLACES if WINDOWS else [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]),
    ]
    for place in places:
        candidate = place / exe_name()
        if candidate.is_file():
            return candidate
    return None


def asset_name(system: str, machine: str) -> str:
    """The file on Cloudflare's GitHub releases page for this computer."""
    system, machine = system.lower(), machine.lower()
    arch = {
        "x86_64": "amd64",
        "amd64": "amd64",
        "aarch64": "arm64",
        "arm64": "arm64",
        "armv7l": "arm",
        "armv6l": "arm",
        "i386": "386",
        "i686": "386",
        "x86": "386",
    }.get(machine)
    if system == "windows" and arch in {"amd64", "386"}:
        return f"cloudflared-windows-{arch}.exe"
    if system == "darwin" and arch in {"amd64", "arm64"}:
        return f"cloudflared-darwin-{arch}.tgz"
    if system == "linux" and arch:
        return f"cloudflared-linux-{arch}"
    raise InstallError(
        f"No cloudflared build for {system} on {machine}. Install it yourself: "
        "https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"
    )


def published_sha256(notes: str, asset: str) -> str | None:
    """The SHA-256 Cloudflare lists for `asset` in the release notes ("name: hash"), if any."""
    match = re.search(rf"^\s*{re.escape(asset)}\s*:\s*([0-9a-f]{{64}})\s*$", notes, re.MULTILINE)
    return match.group(1) if match else None


def _download(url: str, timeout: float = 120) -> bytes:
    # Follows the redirect; tries the system's certificate check when Python's own one fails.
    return fetch.read(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)


def download_cloudflared() -> Path:
    asset = asset_name(platform.system(), platform.machine())
    info(f"Downloading {asset} from {RELEASES}")
    data = _download(f"{RELEASES}/latest/download/{asset}")
    try:
        notes = json.loads(_download(RELEASE_API, timeout=20)).get("body") or ""
    except (OSError, ValueError):
        notes = ""
    expected = published_sha256(notes, asset)
    actual = hashlib.sha256(data).hexdigest()
    if expected and expected != actual:
        raise InstallError(
            f"The download of {asset} does not match its published SHA-256. Try again."
        )
    if expected:
        ok("SHA-256 matches the one in the release notes")
    else:
        warn(
            "Could not read the published SHA-256 to compare; "
            "the download came over HTTPS from GitHub."
        )

    TOOLS.mkdir(exist_ok=True)
    target = TOOLS / exe_name()
    if asset.endswith(".tgz"):
        data = _single_file_from_tgz(data, "cloudflared")
    target.write_bytes(data)
    if not WINDOWS:
        target.chmod(0o755)
    return target


def _single_file_from_tgz(data: bytes, name: str) -> bytes:
    import io

    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            if member.isfile() and Path(member.name).name == name:
                extracted = archive.extractfile(member)
                if extracted:
                    return extracted.read()
    raise InstallError(f"The download has no {name} in it.")


def install_cloudflared() -> Path:
    """Install cloudflared the usual way for this system, else download Cloudflare's build."""
    system = platform.system()
    manager = None
    if system == "Windows" and shutil.which("winget"):
        manager = [
            "winget", "install", "--id", "Cloudflare.cloudflared", "--exact", "--silent",
            "--accept-source-agreements", "--accept-package-agreements",
        ]  # fmt: skip
    elif system == "Darwin" and shutil.which("brew"):
        manager = ["brew", "install", "cloudflared"]
    if manager:
        info("Installing cloudflared: " + " ".join(manager[:4]))
        if subprocess.run(manager).returncode == 0 and (found := find_cloudflared()):
            return found
        warn("That did not work; downloading Cloudflare's build instead.")
    return download_cloudflared()


def ensure_cloudflared(allow_install: bool) -> Path:
    found = find_cloudflared()
    if not found:
        if not allow_install:
            raise InstallError(f"cloudflared is not installed. Get it from {RELEASES}")
        found = install_cloudflared()
    version = subprocess.run(
        [str(found), "--version"], capture_output=True, text=True, errors="replace"
    )
    if version.returncode != 0:
        raise InstallError(f"{found} does not run: {(version.stderr or version.stdout).strip()}")
    ok(f"{version.stdout.strip() or 'cloudflared'} at {found}")
    return found


# ------------------------------------------------------------ the server
def local_server(port: int) -> str | None:
    """The address the workshop server answers on here (http or https), or None."""
    insecure = ssl._create_unverified_context()  # our own self-signed certificate (--https)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=insecure)
    )
    for scheme in ("http", "https"):
        try:
            with opener.open(f"{scheme}://127.0.0.1:{port}/api/health", timeout=3) as response:
                if response.status == 200:
                    return f"{scheme}://localhost:{port}"
        except (OSError, ValueError):
            continue
    return None


def quick_allowed() -> bool:
    """FC_ALLOW_QUICK_TUNNEL, read the way the server reads it: the environment, then .env."""
    value = os.environ.get(QUICK_SETTING)
    if value is None:
        value = env_get(QUICK_SETTING)
    return value.strip().lower() in TRUE


def server_takes_quick(local: str) -> bool:
    """Whether the server here answers a request for a trycloudflare.com address. It reads
    FC_ALLOW_QUICK_TUNNEL from .env only when it starts. True when it cannot tell."""
    insecure = ssl._create_unverified_context()  # our own self-signed certificate (--https)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=insecure)
    )
    url = local.replace("://localhost:", "://127.0.0.1:") + "/api/health"
    request = urllib.request.Request(url, headers={"Host": "check.trycloudflare.com"})
    try:
        with opener.open(request, timeout=5):
            return True
    except urllib.error.HTTPError as exc:
        answer = Answer(exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read())
        return server_code(answer) != "quick_tunnel_off"
    except (OSError, ValueError):
        return True


# ----------------------------------------------------------------- check
@dataclass
class Answer:
    status: int
    headers: dict[str, str]
    body: bytes


def _request(
    url: str, method: str = "GET", payload: dict | None = None, timeout: float = 15
) -> Answer:
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return Answer(
                response.status,
                {k.lower(): v for k, v in response.headers.items()},
                response.read(),
            )
    except urllib.error.HTTPError as exc:
        return Answer(exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read())


def from_server(answer: Answer) -> bool:
    """True when the workshop server wrote this answer (JSON), not Cloudflare (an HTML page)."""
    if not answer.headers.get("content-type", "").startswith("application/json"):
        return False
    try:
        json.loads(answer.body)
    except ValueError:
        return False
    return True


def server_code(answer: Answer) -> str | None:
    """The workshop server's error code in an answer, such as "quick_tunnel_off"."""
    if not from_server(answer):
        return None
    body = json.loads(answer.body)
    return body.get("code") if isinstance(body, dict) else None


# Cloudflare's own error pages say "Error 1003" (HTML) or "error code: 1003" (plain text).
CLOUDFLARE_ERROR = re.compile(
    rb"(?:Error|error code:?)\s*(1\d{3})\b|cf-error-code[^>]*>\s*(1\d{3})\b"
)
CLOUDFLARE_ERRORS = {
    1003: (
        "Cloudflare refused an IP address (error 1003, direct IP access not allowed). Open the "
        "tunnel by its name, e.g. https://8806.example.org, never by a number like 104.21.x.x: "
        "in the browser, in the app's server address and in FC_PUBLIC_URL. The Windows firewall "
        "has nothing to do with it (cloudflared only connects out), so do not turn it off."
    ),
    1001: (
        "Cloudflare does not know this name (error 1001). The domain must be on your Cloudflare "
        "account, and the tunnel needs a public hostname for it."
    ),
    1014: (
        "The name's DNS record points at a tunnel of another Cloudflare account (error 1014). "
        "Add the public hostname in the tunnel itself, which makes the right record."
    ),
    1016: (
        "cloudflared cannot find the server (error 1016). In the tunnel's public hostname the "
        "service must be http://localhost:<port>."
    ),
    1033: "No tunnel is connected for this address (error 1033). Is cloudflared running?",
}


def cloudflare_error(answer: Answer) -> int | None:
    """The number of Cloudflare's own error page, when the answer is one."""
    if from_server(answer):
        return None
    match = CLOUDFLARE_ERROR.search(answer.body[:200_000])
    return int(match.group(1) or match.group(2)) if match else None


QUICK_GONE = (
    "Nothing is connected to this quick address ({what}). A trycloudflare.com address works "
    "only while the cloudflared that got it stays connected to Cloudflare, and every start gets "
    "a new one: use the address the tunnel window printed last, and link phones again with a new "
    "QR code. If that window is still open, cloudflared could not connect or lost its connection: "
    "it connects out to port 7844, which some school, office and router firewalls block. Try "
    "another network, such as a phone's hotspot. The Windows firewall lets it out by default."
)
EDGE_BLOCKED = (
    "cloudflared got an address but has not connected to Cloudflare, so the address answers 530. "
    "It connects out to port 7844 ({transport}) of region1.v2.argotunnel.com and "
    "region2.v2.argotunnel.com; a firewall on this network (school, office, router) that blocks "
    "that port stops every tunnel. Try another network, such as a phone's hotspot, to see "
    "whether it is the network.{hint} cloudflared's log: {log}"
)


QUICK_OFF = (
    "The server refuses quick tunnels (403). Put FC_ALLOW_QUICK_TUNNEL=true in .env and restart "
    "the server: it reads .env only when it starts."
)


def is_quick(url: str) -> bool:
    """A quick tunnel's temporary address (https://<words>.trycloudflare.com)."""
    return (urllib.parse.urlsplit(url).hostname or "").endswith(".trycloudflare.com")


def explain(answer: Answer, url: str = "") -> str:
    """Why an answer came from Cloudflare instead of the server, and what to do."""
    status = answer.status
    if server_code(answer) == "quick_tunnel_off":
        return QUICK_OFF
    code = cloudflare_error(answer)
    if is_quick(url) and (code in {1003, 1033} or (status == 530 and not from_server(answer))):
        return QUICK_GONE.format(what=f"error {code}" if code else f"{status}")
    if code in CLOUDFLARE_ERRORS:
        return CLOUDFLARE_ERRORS[code]
    challenged = answer.headers.get("cf-mitigated") == "challenge"
    if challenged or (status in {403, 429} and not from_server(answer)):
        return (
            f"Cloudflare blocked the request ({status}): a bot check or firewall rule. "
            "Apps and scripts cannot solve a challenge. In the Cloudflare dashboard turn off "
            "Security -> Bots -> Bot Fight Mode for this domain, or add a WAF custom rule that "
            "skips it for URI path starting with /api/. An Access application in front of "
            "/api/admin also locks out the Android app."
        )
    if status in {502, 504}:
        return (
            f"The tunnel is up but cannot reach the server ({status}). Is the server running? "
            "In the tunnel's public hostname the service must be http://localhost:<port> "
            "(https://… with No TLS Verify if you installed with --https)."
        )
    if status == 530:
        return "No tunnel is connected for this address (530). Is cloudflared running?"
    if status == 404:
        return (
            "Not found (404): the address points somewhere else, or the public hostname has a path."
        )
    return f"Unexpected answer {status} that is not from the workshop server."


def check(url: str, attempts: int = 1, wait: float = 5, out: Callable[[str], None] = ok) -> bool:
    """GET and POST through the public address; True when both reach the workshop server."""
    url = url.rstrip("/")
    tests = [
        ("GET ", "/api/health", "GET", None, {200}),
        # An empty sign-in: the server answers 422 (the form is incomplete); nobody signs in.
        ("POST", "/api/auth/login", "POST", {}, {422}),
    ]
    for attempt in range(1, attempts + 1):
        problems = []
        for label, path, method, payload, expected in tests:
            try:
                answer = _request(url + path, method, payload)
            except (OSError, ValueError) as exc:
                problems.append(f"{label} {path}: {getattr(exc, 'reason', exc)}")
                continue
            if answer.status in expected and from_server(answer):
                out(f"{label} {path} reaches the server ({answer.status})")
            else:
                problems.append(f"{label} {path}: {explain(answer, url)}")
        if not problems:
            return True
        if attempt < attempts:
            time.sleep(wait)  # a new tunnel takes a few seconds to be reachable
            continue
        for problem in problems:
            warn(problem)
    return False


# ------------------------------------------------------------------ .env
def check_origin(value: str) -> str:
    value = value.strip().rstrip("/")
    if value != "*" and not ORIGIN.fullmatch(value):
        raise argparse.ArgumentTypeError("use an origin like https://8806web.example.org (no path)")
    return value


def allow_origins(origins: list[str]) -> None:
    current = [o.strip() for o in env_get("FC_CORS_ORIGINS").split(",") if o.strip()]
    merged = current + [o for o in origins if o not in current]
    env_set("FC_CORS_ORIGINS", ",".join(merged))
    ok("Web pages on " + ", ".join(merged) + " may call the API (FC_CORS_ORIGINS)")


def require_pairing() -> None:
    """Every tunnel publishes the kiosk, so kiosks must be paired: .env says so. The server does
    not wait for that (or a restart): it asks for pairing on every request through a tunnel."""
    if env_get("FC_KIOSK_ACCESS") != "paired":
        env_set("FC_KIOSK_ACCESS", "paired")
    ok("Kiosks need pairing: only screens an admin pairs use the camera (FC_KIOSK_ACCESS=paired)")


def restart_hint() -> None:
    if WINDOWS:
        info("Restart the server so it reads .env: Restart-ScheduledTask FCguestsys (or close and")
        info("start data\\run-server.cmd again).")
    else:
        info("Restart the server so it reads .env: sudo systemctl restart fcguestsys (or stop and")
        info("start it again).")


# ----------------------------------------------------------------- modes
def tunnel_env(args: argparse.Namespace) -> dict[str, str]:
    """cloudflared's environment. Its own default is QUIC, over UDP port 7844, which many school
    and office networks block or drop without an error: the window keeps running while the
    address answers 530. HTTP/2 goes over TCP (port 7844 too), which more networks let out."""
    return {**os.environ, "TUNNEL_TRANSPORT_PROTOCOL": args.protocol}


def watch(url: str, proc: subprocess.Popen, every: float = 60) -> None:
    """While the tunnel runs, say when its address stops reaching the server, and when it is
    back: otherwise a dead quick address looks just like a working one in the window."""
    working, failures = True, 0
    while True:
        try:
            proc.wait(every)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            answer = _request(url + "/api/health", "GET", None)
            reached = answer.status == 200 and from_server(answer)
            why = "" if reached else explain(answer, url)
        except (OSError, ValueError) as exc:
            reached, why = False, str(getattr(exc, "reason", exc))
        if reached:
            if not working:
                ok(f"{url} reaches the server again")
            working, failures = True, 0
            continue
        failures += 1
        if working and failures >= 2:  # one miss can be the network; two in a row are not
            warn(f"{url} stopped reaching the server: {why} (cloudflared's log: {LOG})")
            working = False


def quick(args: argparse.Namespace, cloudflared: Path, local: str) -> int:
    step(3, "Quick tunnel")
    info("A temporary address, no account needed. It stops with this window (Ctrl+C).")
    info(f"It is on for a demonstration ({QUICK_SETTING}=true in .env). To publish the server for")
    info(f"good, give it its own tunnel: {SCRIPT} --token <TOKEN> --url https://<your address>")
    require_pairing()
    if not server_takes_quick(local):
        warn(
            f"{QUICK_SETTING} is on in .env, but the server refuses quick tunnels: it reads .env "
            "only when it starts, and it started before that."
        )
        restart_hint()
        info("Then run this again.")
        return 1
    command = [str(cloudflared), "tunnel", "--no-autoupdate", "--url", local]
    if local.startswith("https:"):
        command.append("--no-tls-verify")  # our own self-signed certificate
    for config in (Path.home() / ".cloudflared" / name for name in ("config.yml", "config.yaml")):
        if config.exists():  # Cloudflare: quick tunnels do not work while one is there
            warn(
                f"{config} exists. cloudflared reads it, and quick tunnels do not work while it is "
                "there (it is for a named tunnel). Rename it while you use a quick tunnel."
            )
    LOG.parent.mkdir(exist_ok=True)
    info(f"Connecting to Cloudflare over {args.protocol} (--protocol).")
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        env=tunnel_env(args),
    )
    found, connected = threading.Event(), threading.Event()
    address: list[str] = []

    def read_log() -> None:
        shown = 0  # cloudflared retries every few seconds; show the first errors only
        with LOG.open("a", encoding="utf-8") as log:
            for line in proc.stdout or []:
                log.write(line)
                log.flush()
                if not found.is_set() and (match := QUICK_URL.search(line)):
                    address.append(match.group(0))
                    found.set()
                elif not connected.is_set() and REGISTERED.search(line):
                    connected.set()
                    fields = " ".join(f"{k} {v}" for k, v in LOG_FIELD.findall(line))
                    ok(f"cloudflared is connected to Cloudflare ({fields or 'see its log'})")
                elif " ERR " in line and not connected.is_set() and shown < 6:
                    shown += 1
                    warn(line.strip()[-160:] + (f"   (more in {LOG})" if shown == 6 else ""))

    threading.Thread(target=read_log, daemon=True).start()
    try:
        deadline = time.monotonic() + 60
        while not found.wait(1):
            if proc.poll() is not None or time.monotonic() > deadline:
                proc.terminate()
                raise InstallError(f"cloudflared did not get an address. Its log: {LOG}")
        url = address[0]
        print()
        info(_style("1", f"Kiosk:  {url}/"))
        info(_style("1", f"Admin:  {url}/admin"))
        info(f"API:    {url}/api/…   (log: {LOG})")
        info("A kiosk screen opened at this address needs pairing first: Admin -> System.")
        if not connected.wait(CONNECT_WAIT):
            transport = {"http2": "TCP", "quic": "UDP"}.get(args.protocol, "UDP, then TCP")
            hint = (
                ""
                if args.protocol == "http2"
                else " Or leave out --protocol: HTTP/2 over TCP gets through more networks."
            )
            warn(EDGE_BLOCKED.format(transport=transport, hint=hint, log=LOG))
        step(4, "Checking GET and POST through the tunnel")
        if not check(url, attempts=12):
            warn("The tunnel is running, but the checks failed (see above).")
        print()
        info("Running. Press Ctrl+C to stop the tunnel. This window says so if the address stops")
        info("working; the address is new every time the tunnel starts.")
        watch(url, proc)
        return proc.wait()
    except KeyboardInterrupt:
        print()
        info("Stopping the tunnel.")
        return 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()


def _is_admin() -> bool:
    if WINDOWS:
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (AttributeError, OSError):
            return False
    return os.geteuid() == 0


def _as_admin(command: list[str]) -> list[str]:
    if _is_admin():
        return command
    if WINDOWS:
        raise InstallError(
            "Installing the tunnel as a Windows service needs an administrator: right-click "
            "Command Prompt, 'Run as administrator', and run tunnel.cmd again. Or add --foreground "
            "to run it in this window only."
        )
    if not shutil.which("sudo"):
        raise InstallError("Installing the tunnel as a service needs root; run this as root.")
    return ["sudo", *command]


def named(args: argparse.Namespace, cloudflared: Path, local: str | None) -> int:
    step(3, "Your tunnel")
    if args.url:
        env_set("FC_PUBLIC_URL", args.url)
        ok(f"FC_PUBLIC_URL={args.url}")
    url = args.url or env_get("FC_PUBLIC_URL")
    require_pairing()
    if args.url:
        restart_hint()
    info("In the Cloudflare dashboard, the tunnel's public hostname must point at")
    info(
        _style("1", f"    {local or 'http://localhost:8000'}")
        + ("   (turn on No TLS Verify)" if local and local.startswith("https") else "")
    )

    if args.foreground:
        info("Running the tunnel in this window. Press Ctrl+C to stop it.")
        env = {
            **tunnel_env(args),
            "TUNNEL_TOKEN": args.token,
        }  # not on the command line, where others see it
        proc = subprocess.Popen([str(cloudflared), "tunnel", "--no-autoupdate", "run"], env=env)
        try:
            if url:
                time.sleep(3)
                step(4, "Checking GET and POST through the tunnel")
                check(url, attempts=12)
            return proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
            return 0

    command = _as_admin([str(cloudflared), "service", "install", args.token])
    result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    output = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        if "already installed" in output.lower():
            raise InstallError(
                "A cloudflared service is already installed. To replace its tunnel, "
                "run this again with --reinstall."
            )
        raise InstallError(f"cloudflared could not install the service:\n{output[-800:]}")
    ok("cloudflared runs as a service and starts at boot")
    if url:
        step(4, "Checking GET and POST through the tunnel")
        if not check(url, attempts=12):
            return 1
    else:
        info("Pass --url https://<your hostname> to check GET and POST through it.")
    return 0


NO_TUNNEL = (
    "This server has no tunnel of its own yet (FC_PUBLIC_URL in .env), and quick tunnels "
    "(temporary trycloudflare.com addresses) are off. Make a tunnel in the Cloudflare dashboard "
    f"and run: {SCRIPT} --token <TOKEN> --url https://<your address> (see README.md, "
    f"'Deploying'). For a demonstration, put {QUICK_SETTING}=true in .env, restart the server and "
    "run this again."
)


def own_tunnel(url: str) -> int:
    """No --token and quick tunnels off: check the tunnel the server already has."""
    step(1, f"This server's tunnel: {url}")
    info(f"(FC_PUBLIC_URL in .env. Quick tunnels are off: {QUICK_SETTING} in .env.)")
    if check(url, attempts=2):
        ok("The tunnel works.")
        return 0
    info(f"To set the tunnel up on this computer again: {SCRIPT} --token <TOKEN> --url {url}")
    info("(the token is in the Cloudflare dashboard: Zero Trust -> Networks -> Tunnels).")
    return 1


def interactive() -> bool:
    return sys.stdin.isatty()


def read_line(prompt: str) -> str:
    return input(f"    {prompt}")


def read_secret(prompt: str) -> str:
    import getpass

    return getpass.getpass(f"    {prompt}")


def _ask(prompt: str, parse: Callable[[str], str], read: Callable[[str], str]) -> str:
    for _ in range(3):
        try:
            answer = read(prompt).strip()
        except EOFError:  # Ctrl+D, or no more input
            print()
            answer = ""
        if not answer:
            raise InstallError(NO_TUNNEL)
        try:
            return parse(answer)
        except argparse.ArgumentTypeError as exc:
            warn(str(exc))
    raise InstallError(NO_TUNNEL)


def ask_for_tunnel(args: argparse.Namespace) -> None:
    """No tunnel of its own yet, and quick tunnels are off: set one up now. It needs the token
    and the address of a tunnel made in the Cloudflare dashboard."""
    step(0, "The server's own tunnel")
    info("The server is published through a tunnel of its own, at an address that stays the same.")
    info(f"Quick tunnels (temporary trycloudflare.com addresses) are off; {QUICK_SETTING}=true in")
    info(".env turns them on for a demonstration.")
    print()
    info("Make the tunnel once, in the Cloudflare dashboard (a free account with your domain):")
    info("  1. Zero Trust -> Networks -> Tunnels -> Create a tunnel -> Cloudflared, and name it.")
    info("  2. Copy the install command it shows: it holds the tunnel's token.")
    info("  3. Public Hostname: your address, such as 8806.example.org, with the service")
    info(f"     http://localhost:{args.port}.")
    print()
    args.token = _ask(
        "Tunnel token, or the whole install command (not shown as you paste): ", _token, read_secret
    )
    args.url = _ask(
        "The tunnel's address, such as https://8806.example.org: ",
        lambda value: _public_url(value if "://" in value else f"https://{value}"),
        read_line,
    )


def uninstall(cloudflared: Path) -> None:
    result = subprocess.run(
        _as_admin([str(cloudflared), "service", "uninstall"]),
        capture_output=True,
        text=True,
        errors="replace",
    )
    if result.returncode == 0:
        ok("Removed the cloudflared service")
    else:
        warn("cloudflared: " + (result.stdout + result.stderr).strip()[-300:])


# ------------------------------------------------------------------ main
def _public_url(value: str) -> str:
    value = value.strip().rstrip("/")
    try:
        host = urllib.parse.urlsplit(value if "://" in value else f"https://{value}").hostname
        ipaddress.ip_address(host or "")
    except ValueError:
        pass  # a name, as it should be
    else:
        raise argparse.ArgumentTypeError(
            f"{host} is an IP address. Cloudflare answers those with error 1003 (direct IP access "
            "not allowed): use the tunnel's name, e.g. https://8806.example.org"
        )
    if not PUBLIC_URL.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "use the full https:// address, e.g. https://8806.example.org"
        )
    return value


# Characters a browser or chat app can copy along with a token that nobody sees.
_INVISIBLE = dict.fromkeys(map(ord, "​‌‍⁠﻿­"))
_TOKEN_LIKE = re.compile(r"[A-Za-z0-9+/_-]{40,}={0,2}")
_TUNNEL_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def _tunnel_token(candidate: str) -> str | None:
    """The token as cloudflared reads it (base64 of JSON with the account "a", the tunnel "t"
    and its secret "s"), with the padding put back if it was lost, or None."""
    token = candidate.rstrip("=")
    token += "=" * (-len(token) % 4)
    for alphabet in (b"+/", b"-_"):
        try:
            fields = json.loads(base64.b64decode(token, altchars=alphabet, validate=True))
        except (ValueError, binascii.Error):
            continue
        if isinstance(fields, dict) and all(isinstance(fields.get(k), str) for k in "ats"):
            return token if alphabet == b"+/" else token.replace("-", "+").replace("_", "/")
    return None


def _token(value: str) -> str:
    """The tunnel token in what was pasted: the token itself, or anything holding it, such as
    one of the dashboard's install commands, with or without quotes, TUNNEL_TOKEN= or --token=."""
    value = value.translate(_INVISIBLE)
    candidates = _TOKEN_LIKE.findall(value)
    for candidate in candidates:
        token = _tunnel_token(candidate)
        if token:
            return token
    if any(c.startswith("eyJ") for c in candidates):
        raise argparse.ArgumentTypeError(
            "that token is cut short or changed. Copy it again from the Cloudflare dashboard, "
            "in one piece: the install command, or the token alone (the long string starting "
            "with eyJ)"
        )
    if _TUNNEL_ID.search(value):
        raise argparse.ArgumentTypeError(
            "that is the tunnel's ID, not its token. The token is the long string starting "
            "with eyJ at the end of the install command the dashboard shows for the tunnel"
        )
    raise argparse.ArgumentTypeError(
        "that is not a tunnel token (a long string starting with eyJ). Copy the line that "
        "ends with it, such as: cloudflared service install eyJ..., not the steps that "
        "install cloudflared"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tunnel",
        description="Publish the workshop server through a Cloudflare Tunnel of its own. "
        "Without --token: check it, or set it up (asking for the token and address). Quick "
        "tunnels (temporary trycloudflare.com addresses) only with FC_ALLOW_QUICK_TUNNEL=true "
        "in .env, for a demonstration.",
        epilog="Installs cloudflared when it is missing. See README.md, 'Deploying'.",
    )
    parser.add_argument(
        "--token",
        type=_token,
        help="tunnel token from the Cloudflare dashboard (or the whole install command)",
    )
    parser.add_argument("--url", type=_public_url, help="the tunnel's public address, https://…")
    parser.add_argument(
        "--foreground",
        action="store_true",
        help="with --token: run in this window, not as a service",
    )
    parser.add_argument(
        "--reinstall",
        action="store_true",
        help="with --token: replace an installed cloudflared service",
    )
    parser.add_argument("--uninstall", action="store_true", help="remove the cloudflared service")
    parser.add_argument(
        "--check",
        type=_public_url,
        metavar="URL",
        help="only check GET and POST through this address",
    )
    parser.add_argument(
        "--paired",
        action="store_true",
        help=argparse.SUPPRESS,  # every tunnel sets FC_KIOSK_ACCESS=paired; kept for old scripts
    )
    parser.add_argument(
        "--allow-origin", type=check_origin, action="append", default=[], metavar="ORIGIN",
        help="let web pages on ORIGIN call the API from the browser (FC_CORS_ORIGINS); repeatable",
    )  # fmt: skip
    parser.add_argument(
        "--port", type=int, default=8000, help="the server's port here (default 8000)"
    )
    parser.add_argument(
        "--protocol",
        choices=["http2", "quic", "auto"],
        default="http2",
        help="how cloudflared connects to Cloudflare: http2 over TCP (the default here; works "
        "where UDP is blocked), quic over UDP port 7844, or auto (cloudflared's own default)",
    )
    parser.add_argument("--no-install", action="store_true", help="never install cloudflared")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if (args.foreground or args.reinstall) and not args.token:
        parser.error("--foreground and --reinstall go with --token")
    os.chdir(ROOT)
    try:
        if args.check:
            step(1, f"Checking {args.check}")
            return 0 if check(args.check) else 1
        if args.allow_origin:
            allow_origins(args.allow_origin)
            restart_hint()
        if not args.token and not args.uninstall and not quick_allowed():
            # Quick tunnels are off: the server's own tunnel, checked or set up now.
            if url := env_get("FC_PUBLIC_URL"):
                return own_tunnel(url)
            if not interactive():
                raise InstallError(NO_TUNNEL)
            ask_for_tunnel(args)

        step(1, "cloudflared")
        cloudflared = ensure_cloudflared(allow_install=not args.no_install)
        if args.uninstall or args.reinstall:
            uninstall(cloudflared)
            if args.uninstall:
                return 0

        step(2, "The workshop server")
        local = local_server(args.port)
        if local:
            ok(f"Answers at {local}")
        elif args.token:
            warn(
                f"Nothing answers on port {args.port} yet; "
                "the tunnel will connect once the server runs."
            )
        else:
            raise InstallError(
                f"The server does not answer on port {args.port}. "
                "Start it first (see the installer's summary), or pass --port."
            )
        return (
            named(args, cloudflared, local) if args.token else quick(args, cloudflared, local or "")
        )
    except InstallError as exc:
        print(f"\n{_style('31', 'Stopped:')} {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
