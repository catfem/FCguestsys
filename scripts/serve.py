#!/usr/bin/env python3
"""Run the workshop server, and install updates between runs.

The installers start the server with this: the Windows task through data/run-server.cmd, the
systemd service on Linux. It runs uvicorn with the arguments it is given, and

* when the server stops because an update was asked for (data/update/request.json, written by
  the admin panel or the nightly check), runs scripts/update.py apply and starts it again;
* when the new version does not start (it stops within two minutes, or never answers), goes
  back to the old one (update.py rollback) and starts that;
* otherwise stops when the server stops, with its exit code.

  python scripts/serve.py app.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers

The server knows it runs here from FC_SUPERVISED=1: only then does it offer to update itself.
"""

from __future__ import annotations

import collections
import contextlib
import json
import os
import signal
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = ROOT / "data" / "update"
GRACE = 120  # seconds a new version has to start and answer before it is undone


def say(line: str) -> None:
    print(f"[serve] {line}", flush=True)


def health_url(args: list[str]) -> str:
    """Where the server will answer, from uvicorn's arguments."""
    port = "8000"
    if "--port" in args and args.index("--port") + 1 < len(args):
        port = args[args.index("--port") + 1]
    scheme = "https" if "--ssl-certfile" in args else "http"
    return f"{scheme}://127.0.0.1:{port}/api/health"


def answers(url: str, timeout: float = 3) -> bool:
    # Our own server, maybe with its self-signed certificate (--https): nothing to verify.
    context = ssl._create_unverified_context()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context)
    )
    try:
        with opener.open(url, timeout=timeout) as response:
            return response.status == 200
    except (OSError, ValueError):
        return False


class Supervisor:
    def __init__(
        self,
        args: list[str],
        root: Path = ROOT,
        python: str = sys.executable,
        out: Callable[[str], None] = say,
        grace: float = GRACE,
    ):
        self.args = args
        self.root = root
        self.python = python
        self.out = out
        self.grace = grace
        self.stopping = False
        self.child: subprocess.Popen | None = None

    @property
    def request_file(self) -> Path:
        return self.root / "data" / "update" / "request.json"

    def server_command(self) -> list[str]:
        return [self.python, "-m", "uvicorn", *self.args]

    def run_server(self, watch: bool) -> tuple[int, bool, list[str]]:
        """Run the server until it stops: (exit code, whether it answered, its last lines).

        With `watch` (a new version), a server that does not answer within the grace period is
        stopped, so that the old version can come back.
        """
        env = {**os.environ, "FC_SUPERVISED": "1", "PYTHONUNBUFFERED": "1"}
        self.child = subprocess.Popen(
            self.server_command(),
            cwd=self.root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            bufsize=1,
        )
        answered = threading.Event()
        if watch:
            threading.Thread(target=self._watch, args=(self.child, answered), daemon=True).start()
        else:
            answered.set()
        tail: collections.deque[str] = collections.deque(maxlen=20)
        assert self.child.stdout is not None
        for line in self.child.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            tail.append(line.rstrip())
        code = self.child.wait()
        return code, answered.is_set(), list(tail)

    def _watch(self, child: subprocess.Popen, answered: threading.Event) -> None:
        url = health_url(self.args)
        deadline = time.monotonic() + self.grace
        while time.monotonic() < deadline and child.poll() is None:
            if answers(url):
                answered.set()
                return
            time.sleep(2)
        if child.poll() is None:
            self.out(f"The new version does not answer at {url}; stopping it.")
            child.terminate()

    def run_update(self, *args: str) -> int:
        script = self.root / "scripts" / "update.py"
        return subprocess.run([self.python, str(script), *args], cwd=self.root).returncode

    def last_update(self) -> dict:
        try:
            state = json.loads((self.root / "data" / "update" / "state.json").read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return state.get("last") or {}

    def stop(self, *_args) -> None:
        """Ctrl+C or the service stopping: stop the server, then this."""
        self.stopping = True
        if self.child and self.child.poll() is None:
            with contextlib.suppress(OSError):
                self.child.terminate()

    def loop(self) -> int:
        new_version = False
        while True:
            started = time.monotonic()
            code, answered, tail = self.run_server(watch=new_version)
            if self.stopping:
                return code
            if self.request_file.exists():
                self.out("Stopped for an update.")
                self.run_update("apply")
                new_version = self.last_update().get("result") == "updated"
                continue
            quick = time.monotonic() - started < self.grace
            if new_version and (quick or not answered):
                why = next((line for line in reversed(tail) if line.strip()), f"exit code {code}")
                self.out(f"The new version did not start: {why}")
                self.run_update("rollback", "--reason", f"The new version did not start: {why}")
                new_version = False
                continue
            return code


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(__doc__, file=sys.stderr)
        return 2
    os.chdir(ROOT)
    supervisor = Supervisor(args)
    signal.signal(signal.SIGINT, supervisor.stop)
    signal.signal(signal.SIGTERM, supervisor.stop)
    if hasattr(signal, "SIGBREAK"):  # Windows: Ctrl+Break, and closing the window
        signal.signal(signal.SIGBREAK, supervisor.stop)
    return supervisor.loop()


if __name__ == "__main__":
    sys.exit(main())
