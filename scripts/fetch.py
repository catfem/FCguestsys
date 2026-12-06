"""Download files over HTTPS, with fallbacks for computers where Python cannot check certificates.

Python checks a site's certificate against the root certificates it finds on this computer. On
Windows that can fail ("certificate verify failed: unable to get local issuer certificate") while
browsers work, because Windows only downloads a missing root certificate when its own programs ask
for it. When Python's own check fails, this tries again:

1. with the operating system's certificate check (truststore), which on Windows fetches the
   missing root certificate;
2. with Mozilla's list of root certificates (certifi);
3. with the system's downloader: curl (part of Windows 10 and later, macOS and most Linux), then
   PowerShell on Windows or wget elsewhere.

pip carries truststore and certifi, so they are there in every virtualenv. Certificates are always
checked; callers also check each file's SHA-256. Standard library only: the installers run this
before anything else is installed.
"""

from __future__ import annotations

import os
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

WINDOWS = os.name == "nt"
USER_AGENT = "fcguestsys/1"
Out = Callable[[str], None]


class DownloadError(OSError):
    """Every way of downloading the file failed."""


def say(line: str) -> None:
    print(line, flush=True)


def is_certificate_error(exc: BaseException) -> bool:
    reason = getattr(exc, "reason", exc)
    return isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(
        exc
    )


# ------------------------------------------------------------ certificate checks
def _system_check() -> ssl.SSLContext | None:
    try:
        import truststore
    except ImportError:
        try:
            from pip._vendor import truststore
        except ImportError:
            return None
    try:
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:  # an operating system truststore does not support
        return None


def _mozilla_list() -> ssl.SSLContext | None:
    try:
        import certifi
    except ImportError:
        try:
            from pip._vendor import certifi
        except ImportError:
            return None
    try:
        return ssl.create_default_context(cafile=certifi.where())
    except OSError:
        return None


def retry_contexts() -> Iterator[tuple[str, ssl.SSLContext]]:
    """Other ways to check a certificate, tried in turn after Python's own check failed."""
    for label, make in (
        ("the operating system's certificate check", _system_check),
        ("Mozilla's list of certificates", _mozilla_list),
    ):
        context = make()
        if context is not None:
            yield label, context


def _open(url: str, context: ssl.SSLContext | None, headers: dict[str, str], timeout: float):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
    return urllib.request.urlopen(request, timeout=timeout, context=context)


def open_url(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 60,
    out: Out | None = None,
):
    """urlopen, trying the other certificate checks when Python's own one fails."""
    headers = headers or {}
    try:
        return _open(url, None, headers, timeout)
    except OSError as exc:
        if not is_certificate_error(exc):
            raise
        failure: OSError = exc
    for label, context in retry_contexts():
        if out:
            out(f"  Python could not check the certificate; trying {label}")
        try:
            return _open(url, context, headers, timeout)
        except OSError as exc:
            failure = exc
    raise failure


def read(url: str, *, headers: dict[str, str] | None = None, timeout: float = 60) -> bytes:
    with open_url(url, headers=headers, timeout=timeout) as response:
        return response.read()


# ----------------------------------------------------------------- progress
def _mb(size: int) -> str:
    return f"{size / 1_000_000:.1f}"


class Progress:
    """How much has arrived: one updating line in a terminal, a line every few seconds otherwise."""

    def __init__(self, total: int | None, tty: bool | None = None, every: float | None = None):
        self.total = total
        self.tty = sys.stdout.isatty() if tty is None else tty
        self.every = every if every is not None else (0.25 if self.tty else 5.0)
        self.started = self.last = time.monotonic()
        self.shown = False

    def text(self, done: int) -> str:
        if self.total:
            return f"    {_mb(done)} of {_mb(self.total)} MB ({100 * done // self.total}%)"
        return f"    {_mb(done)} MB"

    def update(self, done: int) -> None:
        now = time.monotonic()
        if now - self.last < self.every:
            return
        self.last = now
        if self.tty:
            print("\r" + self.text(done), end="", flush=True)
        else:
            print(self.text(done), flush=True)
        self.shown = True

    def done(self) -> None:
        if self.tty and self.shown:
            print("\r" + " " * 40 + "\r", end="", flush=True)


def _save(response, part: Path) -> None:
    length = response.headers.get("Content-Length")
    progress = Progress(int(length) if length and length.isdigit() else None)
    done = 0
    try:
        with part.open("wb") as fh:
            while chunk := response.read(1 << 16):
                fh.write(chunk)
                done += len(chunk)
                progress.update(done)
    finally:
        progress.done()


# --------------------------------------------------------- system downloaders
def tools(url: str, part: Path) -> list[tuple[str, list[str], dict[str, str]]]:
    """The system's own downloaders: (name, command, extra environment)."""
    found: list[tuple[str, list[str], dict[str, str]]] = []
    tty = sys.stdout.isatty()
    curl = shutil.which("curl")
    if curl:
        shown = ["--progress-bar"] if tty else ["--silent", "--show-error"]
        command = [curl, "--fail", "--location", "--retry", "2", *shown, "--output", str(part), url]
        found.append(("curl", command, {}))
    if WINDOWS:
        powershell = shutil.which("powershell") or shutil.which("pwsh")
        if powershell:
            # The address and file go in through the environment: nothing to quote.
            script = (
                "$ProgressPreference = 'SilentlyContinue'; "
                "$p = [Net.ServicePointManager]::SecurityProtocol; "
                "[Net.ServicePointManager]::SecurityProtocol = $p -bor 'Tls12'; "
                "Invoke-WebRequest -UseBasicParsing "
                "-Uri $env:FC_FETCH_URL -OutFile $env:FC_FETCH_FILE"
            )
            command = [powershell, "-NoProfile", "-NonInteractive", "-Command", script]
            found.append(("PowerShell", command, {"FC_FETCH_URL": url, "FC_FETCH_FILE": str(part)}))
    else:
        wget = shutil.which("wget")
        if wget:
            shown = ["--show-progress", "--progress=bar:force"] if tty else []
            found.append(("wget", [wget, "--quiet", *shown, "-O", str(part), url], {}))
    return found


def _run_tool(command: list[str], env: dict[str, str]) -> str | None:
    """Run a downloader; None when it worked, else what went wrong."""
    try:
        result = subprocess.run(
            command,
            env={**os.environ, **env},
            stdout=subprocess.DEVNULL,
            stderr=None if sys.stdout.isatty() else subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=1800,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if result.returncode == 0:
        return None
    lines = (result.stderr or "").strip().splitlines()
    return lines[-1] if lines else f"exit code {result.returncode}"


# ------------------------------------------------------------------ download
def download(url: str, target: Path, *, out: Out = say, timeout: float = 60) -> None:
    """Save `url` as `target`, trying every way there is; DownloadError if none worked.

    The file is written next to `target` first and moved into place only once it is complete.
    """
    part = target.with_name(target.name + ".download")
    failures: list[str] = []

    def tried(how: str, error: object) -> None:
        part.unlink(missing_ok=True)
        failures.append(f"{how}: {error}")
        out(f"  failed: {error}")

    def finish() -> None:
        part.replace(target)

    try:
        with _open(url, None, {}, timeout) as response:
            _save(response, part)
        return finish()
    except OSError as exc:
        tried("Python", exc)
        certificate = is_certificate_error(exc)

    if certificate:
        for label, context in retry_contexts():
            out(f"  trying again with {label}")
            try:
                with _open(url, context, {}, timeout) as response:
                    _save(response, part)
                return finish()
            except OSError as exc:
                tried(label, exc)

    for name, command, env in tools(url, part):
        out(f"  trying again with {name}")
        error = _run_tool(command, env)
        if error is None and part.exists():
            return finish()
        tried(name, error or "no file")

    if not failures[1:]:
        failures.append("no other way to download was found (curl, PowerShell or wget)")
    raise DownloadError("; ".join(failures))
