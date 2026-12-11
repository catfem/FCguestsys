#!/usr/bin/env python3
"""Update the workshop server to the newest version that passed its tests (CI) on GitHub.

  python scripts/update.py check      what is available (saved for the admin panel too)
  python scripts/update.py apply      update now, with the server stopped
  python scripts/update.py rollback   go back to the version before the last update
  python scripts/update.py status     this copy's version and how the last update went

Usually the server does this itself: the installers start it through scripts/serve.py, an admin
starts an update on the System page, and with automatic updates on it happens at night when
nobody is in. An update:

1. saves a backup of the data (data/backups/…-before-update.zip);
2. updates the code: `git merge --ff-only` in a copy made with git, else the files of GitHub's
   ZIP of that version (the files it replaces are kept, to go back);
3. installs the Python packages when requirements.txt changed, and downloads new face models;
4. checks that the new code loads. When any step fails, the old version comes back.

Only commits on the branch (main) whose CI run passed are installed. Changes made to the code
here, another branch checked out, or commits that are not on main stop it; nothing changes then.
FC_UPDATE_REPO (owner/name) and FC_UPDATE_BRANCH choose where updates come from.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import zipfile
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"
WORKFLOW = "ci.yml"  # the workflow whose passing run makes a commit installable
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
# A ZIP update never touches these: the data, the models, the virtualenv and the settings.
KEEP = {"data", "models", ".venv", ".env", ".tools", ".git"}
MAX_CHANGES = 30
RUNS_LOOKED_AT = 30  # the newest CI runs on the branch searched for one that passed
# Settings that .env.example once wrote out with their default, and the default they had then.
# Where .env still holds that old value, the line is turned into a comment so the server takes
# the new default (and a version before it, which had the old default, behaves the same).
OLD_DEFAULTS = {"FC_MATCH_THRESHOLD": "0.40"}


class UpdateError(Exception):
    """An update could not be made; `reason` is a stable code the admin panel translates."""

    def __init__(self, message: str, reason: str = "failed"):
        super().__init__(message)
        self.reason = reason


# ------------------------------------------------------------------ helpers
def now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def first_line(text: str | None) -> str:
    return (text or "").strip().splitlines()[0][:200] if (text or "").strip() else ""


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    part.replace(path)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def setting(name: str, default: str, root: Path = ROOT) -> str:
    """FC_* from the environment, else from .env (as the server reads it), else the default."""
    value = os.environ.get(name)
    if value:
        return value
    try:
        from install_helper import env_get

        return env_get(name, root / ".env") or default
    except Exception:  # no python-dotenv: run outside the virtualenv
        return default


class Copy:
    """This installation of the server: its files, its version, and data/update/."""

    def __init__(self, root: Path = ROOT, repo: str | None = None, branch: str | None = None):
        self.root = root
        self.repo = repo or setting("FC_UPDATE_REPO", "catfem/FCguestsys", root)
        self.branch = branch or setting("FC_UPDATE_BRANCH", "main", root)
        if not REPO.fullmatch(self.repo):
            raise UpdateError(f"FC_UPDATE_REPO must look like owner/name, not {self.repo!r}")
        self.dir = root / "data" / "update"
        self.git_url = f"https://github.com/{self.repo}.git"
        self.zip_url = f"https://codeload.github.com/{self.repo}/zip/{{commit}}"

    # files in data/update/
    @property
    def available_file(self) -> Path:
        return self.dir / "available.json"

    @property
    def state_file(self) -> Path:
        return self.dir / "state.json"

    @property
    def request_file(self) -> Path:
        return self.dir / "request.json"

    def state(self) -> dict:
        return read_json(self.state_file, {}) or {}

    def save_state(self, **changes) -> dict:
        state = {**self.state(), **changes}
        write_json(self.state_file, state)
        return state

    def log(self, line: str) -> None:
        fetch.say(line)
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with (self.dir / "update.log").open("a", encoding="utf-8") as fh:
                fh.write(f"{now()} {line}\n")
        except OSError:
            pass

    # ----------------------------------------------------------------- kind
    def kind(self) -> str:
        if Path("/.dockerenv").exists():
            return "docker"
        return "git" if (self.root / ".git").exists() else "zip"

    def git(self, *args: str, check: bool = True) -> str:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=self.root,
                capture_output=True,
                text=True,
                errors="replace",
                env=env,
                timeout=600,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise UpdateError(f"git {args[0]}: {exc}") from exc
        if check and result.returncode:
            problem = (result.stderr or result.stdout).strip().splitlines()
            raise UpdateError(f"git {args[0]}: {problem[-1] if problem else result.returncode}")
        return result.stdout.strip()

    def current(self) -> dict | None:
        """The version installed here: {commit, date, title}, or None when unknown."""
        if self.kind() == "git" and shutil.which("git"):
            try:
                commit, date, title = self.git("log", "-1", "--format=%H%n%cI%n%s").split("\n", 2)
            except (UpdateError, ValueError):
                return None
            return {"commit": commit, "date": date, "title": title}
        installed = self.state().get("installed")
        return installed if isinstance(installed, dict) and installed.get("commit") else None

    def blocked(self) -> str | None:
        """Why this copy cannot update itself, or None."""
        kind = self.kind()
        if kind == "docker":
            return "docker"
        if kind != "git":
            return None
        if not shutil.which("git"):
            return "git_missing"
        branch = self.git("rev-parse", "--abbrev-ref", "HEAD", check=False)
        if branch != self.branch:
            return "other_branch"
        if self.git("status", "--porcelain", "--untracked-files=no", check=False):
            return "local_changes"
        return None

    # --------------------------------------------------------------- GitHub
    def github(self, path: str) -> dict:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        return json.loads(fetch.read(f"{API}{path}", headers=headers, timeout=30))

    def latest_passing(self) -> dict | None:
        """The newest commit on the branch whose CI run (a push) passed."""
        # The newest runs, picked here. GitHub's own status=success filter lags behind: it went on
        # listing an older run for hours after a newer one had passed, so servers saw no update.
        runs = self.github(
            f"/repos/{self.repo}/actions/workflows/{WORKFLOW}/runs"
            f"?branch={self.branch}&event=push&per_page={RUNS_LOOKED_AT}"
        ).get("workflow_runs", [])
        passed = [
            r
            for r in runs
            if r.get("status") == "completed"
            and r.get("conclusion") == "success"
            and r.get("head_branch", self.branch) == self.branch
        ]
        if not passed:
            return None
        run = max(passed, key=lambda r: r.get("created_at") or "")
        head = run.get("head_commit") or {}
        return {
            "commit": run["head_sha"],
            "date": head.get("timestamp"),
            "title": first_line(head.get("message")),
        }

    def compare(self, base: str, head: str) -> dict:
        """GitHub's comparison: status (ahead, behind, identical, diverged) and what changed."""
        data = self.github(f"/repos/{self.repo}/compare/{base}...{head}?per_page=100")
        commits = [c for c in data.get("commits", []) if len(c.get("parents", [])) < 2]
        changes = [
            {"commit": c["sha"], "title": first_line(c.get("commit", {}).get("message"))}
            for c in reversed(commits)  # newest first; merge commits left out
        ]
        return {"status": data.get("status"), "changes": changes[:MAX_CHANGES]}

    # ----------------------------------------------------------------- check
    def check(self) -> dict:
        """What is available, saved in data/update/available.json for the admin panel."""
        info = {
            "checked_at": now(),
            "kind": self.kind(),
            "repo": self.repo,
            "branch": self.branch,
            "current": self.current(),
            "latest": None,
            "state": "unknown",
            "changes": [],
            "blocked": None,
            "error": None,
        }
        try:
            info["blocked"] = self.blocked()
            latest = info["latest"] = self.latest_passing()
            current = info["current"]
            if latest is None:
                info["error"] = f"No passing {WORKFLOW} run on {self.branch} yet."
            elif current is None:
                info["state"] = "available"  # a ZIP install that never updated: version unknown
            elif current["commit"] == latest["commit"]:
                info["state"] = "up_to_date"
            else:
                try:
                    compared = self.compare(current["commit"], latest["commit"])
                except urllib.error.HTTPError as exc:
                    if exc.code != 404:
                        raise
                    compared = {"status": "diverged", "changes": []}  # not a commit GitHub knows
                info["changes"] = compared["changes"]
                info["state"] = {
                    "ahead": "available",
                    "identical": "up_to_date",
                    "behind": "newer",
                    "diverged": "diverged",
                }.get(compared["status"], "unknown")
                if info["state"] == "diverged" and not info["blocked"]:
                    info["blocked"] = "diverged"
        except UpdateError as exc:
            info["error"] = str(exc)
        except (OSError, ValueError, KeyError) as exc:
            info["error"] = f"Could not reach GitHub: {getattr(exc, 'reason', exc)}"[:300]
        write_json(self.available_file, info)
        return info

    # ----------------------------------------------------------------- apply
    def apply(self, python: str = sys.executable) -> dict:
        """Update to the newest passing version. The server must not be running."""
        request = read_json(self.request_file, {}) or {}
        self.request_file.unlink(missing_ok=True)  # one attempt per request, whatever happens
        info = self.check()
        old = info["current"]
        target = info["latest"]
        base = {
            "from_commit": old and old["commit"],
            "to_commit": target and target["commit"],
            "at": now(),
            "by": request.get("by"),
            "automatic": bool(request.get("automatic")),
        }
        if info["error"]:
            return self._failed(base, info["error"], "unreachable")
        if info["blocked"]:
            reason = info["blocked"]
            return self._failed(base, f"This copy cannot update itself ({reason}).", reason)
        if info["state"] != "available":
            return self._failed(base, "There is nothing newer to install.", "none")

        self.log(f"Updating {short(old)} -> {short(target)}")
        self.log("Saving a backup of the data")
        backup = self._run(
            [python, "-m", "app.backup", "save", "--label", "before-update", "--if-data"]
        )
        if backup:
            return self._failed(base, f"The backup failed, nothing was changed: {backup}", "backup")

        requirements = sha256_of(self.root / "requirements.txt")
        kind = info["kind"]
        try:
            if kind == "git":
                self._git_switch(target["commit"])
            else:
                self._zip_switch(target["commit"])
        except (UpdateError, OSError, zipfile.BadZipFile) as exc:
            self.log(f"Could not update the code: {exc}")
            if kind != "git":
                self._zip_restore()
            return self._failed(base, f"Could not update the code: {exc}", "code")

        self.save_state(previous={**(old or {}), "kind": kind, "requirements": requirements})
        # The rest runs in the new version's own update.py: it knows what the new code needs.
        new_script = str(self.root / "scripts" / "update.py")
        problem = self._run([python, new_script, "finish", "--requirements", requirements])
        if problem:
            self.log(f"The new version is not ready: {problem}")
            self.rollback(python, reason=f"The new version is not ready: {problem}", base=base)
            return self.state()["last"]
        if kind != "git":
            self.save_state(installed=target)
        last = {**base, "at": now(), "result": "updated", "message": None}
        self.save_state(last=last)
        # What the admin panel shows: this version is now the newest one.
        shown = {
            **info,
            "current": target,
            "state": "up_to_date",
            "changes": [],
            "checked_at": now(),
        }
        write_json(self.available_file, shown)
        self.log(f"Updated to {short(target)}")
        return last

    def finish(self, python: str, old_requirements: str) -> None:
        """The steps after the code changed, run by the new version: packages, models, a load."""
        if sha256_of(self.root / "requirements.txt") != old_requirements:
            self.log("Installing the Python packages")
            self._must(pip_install(python))
        if (self.root / "scripts" / "download_models.py").exists():
            self.log("Checking the face models")
            self._must([python, "scripts/download_models.py"])
        if (self.root / "app" / "main.py").exists():
            self._must([python, "-c", "import app.main"])
        for name in retire_old_defaults(self.root / ".env"):
            self.log(f"{name} was at its old default: the new default applies now")

    def rollback(self, python: str = sys.executable, reason: str = "", base: dict | None = None):
        """Back to the version before the last update."""
        state = self.state()
        previous = state.get("previous")
        if not previous:
            raise UpdateError("There is no earlier version to go back to.", "no_previous")
        failed_at = self.current()
        self.log(f"Going back to {short(previous)}")
        if previous.get("kind") == "git":
            self.git("reset", "--keep", previous["commit"])
        else:
            self._zip_restore()
            version = {k: previous.get(k) for k in ("commit", "date", "title")}
            self.save_state(installed=version if previous.get("commit") else None)
        if previous.get("requirements") != sha256_of(self.root / "requirements.txt"):
            problem = self._run(pip_install(python))
            if problem:
                self.log(f"Could not reinstall the old packages: {problem}")
        base = base or {
            "from_commit": previous.get("commit"),
            "to_commit": failed_at and failed_at["commit"],
            "at": now(),
            "by": None,
            "automatic": False,
        }
        last = {**base, "at": now(), "result": "rolled_back", "message": reason or None}
        self.save_state(previous=None, last=last)
        self.log(f"Back on {short(previous)}")
        self.check()  # what the admin panel shows: this version, and what is available
        return last

    # ------------------------------------------------------------ the code
    def _git_switch(self, commit: str) -> None:
        self.log(f"Fetching {commit[:7]} from {self.git_url}")
        self.git("fetch", "--no-tags", "--quiet", self.git_url, self.branch)
        if not self.git("cat-file", "-t", commit, check=False):
            self.git("fetch", "--no-tags", "--quiet", self.git_url, commit)
        ancestor = subprocess.run(
            ["git", "merge-base", "--is-ancestor", "HEAD", commit],
            cwd=self.root,
            capture_output=True,
        )
        if ancestor.returncode != 0:
            raise UpdateError("This copy has commits that are not on the branch.", "diverged")
        self.git("merge", "--ff-only", "--quiet", commit)

    @property
    def _previous_dir(self) -> Path:
        return self.dir / "previous"

    def _zip_switch(self, commit: str) -> None:
        work = self.dir / "download"
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        archive = work / "source.zip"
        url = self.zip_url.format(commit=commit)
        self.log(f"Downloading {url}")
        fetch.download(url, archive, out=self.log)
        files = _zip_members(archive)

        previous = self._previous_dir
        shutil.rmtree(previous, ignore_errors=True)
        previous.mkdir(parents=True)
        manifest = self.dir / "files.txt"
        listed = manifest.read_text(encoding="utf-8").splitlines() if manifest.exists() else []
        old_files = {line for line in listed if line}
        meta = {"added": [], "manifest": sorted(old_files)}
        write_json(self.dir / "previous.json", meta)
        with zipfile.ZipFile(archive) as zipped:
            for rel, (name, mode) in sorted(files.items()):
                dest = self.root / rel
                if dest.exists():
                    _copy(dest, previous / rel)
                else:
                    meta["added"].append(rel)
                    write_json(self.dir / "previous.json", meta)
                dest.parent.mkdir(parents=True, exist_ok=True)
                part = dest.with_name(dest.name + ".update")
                part.write_bytes(zipped.read(name))
                if mode and os.name != "nt":
                    part.chmod(mode & 0o777)
                part.replace(dest)
        for rel in sorted(old_files - set(files)):  # gone in the new version
            dest = self.root / rel
            if dest.is_file():
                _copy(dest, previous / rel)
                dest.unlink()
        manifest.write_text("\n".join(sorted(files)) + "\n", encoding="utf-8")
        shutil.rmtree(work, ignore_errors=True)

    def _zip_restore(self) -> None:
        meta = read_json(self.dir / "previous.json", {}) or {}
        previous = self._previous_dir
        for rel in meta.get("added", []):
            (self.root / rel).unlink(missing_ok=True)
        if previous.exists():
            for path in previous.rglob("*"):
                if path.is_file():
                    _copy(path, self.root / path.relative_to(previous))
        manifest = self.dir / "files.txt"
        if meta.get("manifest"):
            manifest.write_text("\n".join(meta["manifest"]) + "\n", encoding="utf-8")
        else:
            manifest.unlink(missing_ok=True)

    # --------------------------------------------------------------- running
    def _run(self, command: list[str]) -> str | None:
        """Run a step here; None when it worked, else its last line of output."""
        try:
            result = subprocess.run(
                command,
                cwd=self.root,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                timeout=3600,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return str(exc)
        for line in result.stdout.splitlines():
            self.log(f"    {line}")
        if result.returncode == 0:
            return None
        lines = [line for line in result.stdout.strip().splitlines() if line.strip()]
        return lines[-1].strip() if lines else f"exit code {result.returncode}"

    def _must(self, command: list[str]) -> None:
        problem = self._run(command)
        if problem:
            raise UpdateError(problem)

    def _failed(self, base: dict, message: str, reason: str) -> dict:
        self.log(message)
        last = {**base, "at": now(), "result": "failed", "reason": reason, "message": message}
        self.save_state(last=last)
        return last


def pip_install(python: str) -> list[str]:
    return [python, "-m", "pip", "install", "--disable-pip-version-check", "--quiet",
            "-r", "requirements.txt"]  # fmt: skip


def retire_old_defaults(env: Path) -> list[str]:
    """Comment out OLD_DEFAULTS lines still at their old value in `env`; returns their names."""
    if not env.is_file():
        return []
    lines = env.read_text(encoding="utf-8").splitlines()
    retired = []
    for i, line in enumerate(lines):
        name, sep, value = line.partition("=")
        name = name.strip().removeprefix("export ").strip()
        old = OLD_DEFAULTS.get(name)
        if sep and old is not None and value.strip().strip("'\"") == old:
            lines[i] = f"# {line.strip()}  (the old default; the server now uses its own)"
            retired.append(name)
    if retired:
        env.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return retired


def short(version: dict | None) -> str:
    return version["commit"][:7] if version and version.get("commit") else "an unknown version"


def _copy(source: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)


def _zip_members(archive: Path) -> dict[str, tuple[str, int]]:
    """GitHub's ZIP of a commit, as {path in the project: (name in the ZIP, file mode)}."""
    files: dict[str, tuple[str, int]] = {}
    with zipfile.ZipFile(archive) as zipped:
        for member in zipped.infolist():
            if member.is_dir():
                continue
            parts = member.filename.split("/")[1:]  # without the top folder, "FCguestsys-<sha>"
            if not parts or any(p in {"", ".", ".."} or ":" in p or "\\" in p for p in parts):
                if parts:
                    raise UpdateError(f"Unexpected path in the download: {member.filename}")
                continue
            if parts[0] in KEEP:
                continue
            files["/".join(parts)] = (member.filename, member.external_attr >> 16)
    if "app/main.py" not in files:
        raise UpdateError("The download does not contain the server (app/main.py).")
    return files


# --------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="what is available").add_argument(
        "--quiet", action="store_true", help="print nothing; only save it for the admin panel"
    )
    commands.add_parser("apply", help="update now (the server must be stopped)")
    rollback = commands.add_parser("rollback", help="back to the version before the last update")
    rollback.add_argument("--reason", default="", help="why, for the admin panel")
    commands.add_parser("status", help="this copy's version and the last update")
    finish = commands.add_parser("finish", help=argparse.SUPPRESS)
    finish.add_argument("--requirements", default="")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)

    try:
        copy = Copy()
        if args.command == "check":
            info = copy.check()
            if not args.quiet:
                print(json.dumps(info, indent=2, ensure_ascii=False))
            return 0
        if args.command == "apply":
            last = copy.apply()
            return 0 if last["result"] == "updated" else 1
        if args.command == "rollback":
            copy.rollback(reason=args.reason)
            return 0
        if args.command == "finish":
            copy.finish(sys.executable, args.requirements)
            return 0
        status = {"kind": copy.kind(), "current": copy.current(), **copy.state()}
        print(json.dumps(status, indent=2, ensure_ascii=False))
        return 0
    except UpdateError as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
