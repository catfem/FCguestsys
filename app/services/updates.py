"""Updating the server itself, from the admin panel or at night.

The work is done by scripts/update.py, outside this process: the server only reads what it saved
(data/update/), asks it to check GitHub, and asks for an update by writing request.json and
stopping. scripts/serve.py, which the installers use to start the server, then runs the update
and starts the server again. A server started some other way (by hand, Docker) cannot restart
itself, so it never stops for an update.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, Settings
from app.models import AccessEvent, Person
from app.schemas import UpdateInfo
from app.services.errors import ConflictError

logger = logging.getLogger(__name__)

WINDOW = timedelta(hours=2)  # automatic updates start from update_time until this much later
QUIET = timedelta(minutes=20)  # ...when nobody is in and nobody came or went for this long
CHECK_TIMEOUT = 90


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _parse(stamp: Any) -> datetime | None:
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


class Updates:
    def __init__(self, settings: Settings, root: Path = PROJECT_ROOT) -> None:
        self.settings = settings
        self.root = root
        self.dir = settings.update_dir
        self.in_docker = Path("/.dockerenv").exists()

    # ------------------------------------------------------------- files
    def _read(self, name: str) -> dict:
        try:
            data = json.loads((self.dir / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, name: str, data: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        part = self.dir / f"{name}.part"
        part.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        part.replace(self.dir / name)

    @property
    def supervised(self) -> bool:
        """Started by scripts/serve.py, which updates it and starts it again."""
        return os.environ.get("FC_SUPERVISED") == "1"

    @property
    def auto(self) -> bool:
        chosen = self._read("settings.json").get("auto")
        return chosen if isinstance(chosen, bool) else self.settings.auto_update

    def set_auto(self, on: bool) -> None:
        self._write("settings.json", {**self._read("settings.json"), "auto": on})

    @property
    def pending(self) -> bool:
        return (self.dir / "request.json").exists()

    def clear_stale_request(self) -> None:
        """At start-up: a request left from before (the server was stopped another way)."""
        if self.pending:
            logger.warning("Dropping an update request left from before the server started")
            (self.dir / "request.json").unlink(missing_ok=True)

    # ------------------------------------------------------------- check
    def checked(self) -> dict:
        return self._read("available.json")

    def check(self) -> dict:
        """Ask scripts/update.py what is available (it reads GitHub); returns what it saved."""
        script = self.root / "scripts" / "update.py"
        try:
            result = subprocess.run(
                [sys.executable, str(script), "check", "--quiet"],
                cwd=self.root,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=CHECK_TIMEOUT,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.warning("Could not check for updates: %s", exc)
            return {**self.checked(), "error": str(exc)[:300], "checked_at": _now_text()}
        if result.returncode != 0:
            problem = (result.stderr or result.stdout).strip().splitlines()
            message = problem[-1] if problem else f"exit code {result.returncode}"
            logger.warning("Could not check for updates: %s", message)
            return {**self.checked(), "error": message[:300], "checked_at": _now_text()}
        return self.checked()

    def stale(self) -> bool:
        """Never checked, or checked before the last update changed the version here."""
        checked_at = _parse(self.checked().get("checked_at"))
        last_at = _parse((self._read("state.json").get("last") or {}).get("at"))
        return checked_at is None or (last_at is not None and last_at >= checked_at)

    def check_due(self, now: datetime | None = None) -> bool:
        checked_at = _parse(self.checked().get("checked_at"))
        hours = timedelta(hours=self.settings.update_check_hours)
        return self.stale() or checked_at is None or (now or utcnow()) - checked_at >= hours

    # -------------------------------------------------------------- info
    def info(self) -> UpdateInfo:
        checked = self.checked()
        state = self._read("state.json")
        kind = checked.get("kind") or ("git" if (self.root / ".git").exists() else "zip")
        if self.in_docker:
            kind = "docker"
        return UpdateInfo.model_validate(
            {
                "kind": kind,
                "supervised": self.supervised,
                "repo": self.settings.update_repo,
                "branch": self.settings.update_branch,
                "current": checked.get("current"),
                "latest": checked.get("latest"),
                "state": checked.get("state") or "unknown",
                "changes": checked.get("changes") or [],
                "blocked": checked.get("blocked"),
                "checked_at": _parse(checked.get("checked_at")),
                "check_error": checked.get("error"),
                "auto": self.auto,
                "auto_time": self.settings.update_time.strftime("%H:%M"),
                "pending": self.pending,
                "last": state.get("last") or None,
            }
        )

    # ----------------------------------------------------------- request
    def request(self, by: str | None, automatic: bool = False) -> None:
        """Ask for an update; the caller then stops the server (scripts/serve.py takes over)."""
        if not self.supervised:
            raise ConflictError(
                "The server was not started by its launcher (scripts/serve.py), so it cannot "
                "start again after an update. Run the installer again once.",
                "update_unsupervised",
            )
        if self.pending:
            raise ConflictError("An update is already starting.", "update_pending")
        info = self.info()
        if info.blocked or info.kind == "docker":
            raise ConflictError(
                "This copy of the server cannot update itself.",
                "update_blocked",
                reason=info.blocked or "docker",
            )
        if info.state != "available" or info.latest is None:
            raise ConflictError("There is no newer version to install.", "update_none")
        self._write(
            "request.json",
            {
                "to": info.latest.commit,
                "by": by,
                "automatic": automatic,
                "at": _now_text(),
            },
        )
        logger.warning(
            "Stopping to update to %s (%s)",
            info.latest.commit[:7],
            "automatic" if automatic else f"asked by {by}",
        )

    # --------------------------------------------------------- automatic
    def due(self, db: Session, now: datetime | None = None) -> bool:
        """At night, when nobody is in: True when an automatic update was just asked for."""
        if not (self.supervised and self.auto) or self.pending:
            return False
        now = now or utcnow()
        local = now.replace(tzinfo=UTC).astimezone(self.settings.tz)
        start = local.replace(
            hour=self.settings.update_time.hour,
            minute=self.settings.update_time.minute,
            second=0,
            microsecond=0,
        )
        if local < start:
            start -= timedelta(days=1)
        tonight = local - start < WINDOW
        checked_at = _parse(self.checked().get("checked_at"))
        opened = start.astimezone(UTC).replace(tzinfo=None)
        if self.check_due(now) or (tonight and (checked_at is None or checked_at < opened)):
            self.check()  # every few hours, and again when tonight's window opens
        if not tonight:
            return False
        info = self.info()
        if info.state != "available" or info.blocked or info.latest is None:
            return False
        last = info.last
        if last and last.result != "updated" and last.to_commit == info.latest.commit:
            return False  # it failed before: wait for a newer version, or an admin
        if db.scalar(select(func.count()).select_from(Person).where(Person.is_inside.is_(True))):
            return False
        latest_event = db.scalar(select(func.max(AccessEvent.created_at)))
        if latest_event and now - latest_event < QUIET:
            return False
        try:
            self.request(None, automatic=True)
        except ConflictError as exc:
            logger.info("No automatic update: %s", exc.message)
            return False
        return True


def _now_text() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()
