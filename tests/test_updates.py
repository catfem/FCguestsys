"""Updating the server itself: scripts/update.py, scripts/serve.py and the admin endpoints."""

from __future__ import annotations

import importlib.util
import io
import json
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.models import AccessEvent, Direction, Person, PersonType
from app.services.updates import Updates
from tests.conftest import LanClient

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


update = _load("update")
serve = _load("serve")

GIT = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org"]
GIT += ["-c", "init.defaultBranch=main"]
BACKUP_STUB = (
    "import pathlib, sys\n"
    "pathlib.Path('data').mkdir(exist_ok=True)\n"
    "pathlib.Path('data/backed-up').write_text(' '.join(sys.argv[1:]))\n"
)


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run([*GIT, *args], cwd=cwd, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def write_tree(root: Path, main_py: str, extra: dict[str, str] | None = None) -> None:
    """A tiny copy of the project: enough for update.py to update, back up and check it."""
    files = {
        "app/__init__.py": "",
        "app/main.py": main_py,
        "app/backup.py": BACKUP_STUB,
        "requirements.txt": "",
        ".gitignore": "data/\n",
        **(extra or {}),
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    (root / "scripts").mkdir(exist_ok=True)
    for name in ("update.py", "fetch.py", "install_helper.py"):
        shutil.copy(REPO / "scripts" / name, root / "scripts" / name)


def commit(root: Path, message: str) -> str:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def github(tmp_path):
    """A repository standing in for GitHub ("origin"), and an install cloned from it."""
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q")
    write_tree(origin, "VERSION = 'a'\n")
    first = commit(origin, "First version")
    install = tmp_path / "install"
    git(tmp_path, "clone", "-q", str(origin), str(install))
    return origin, install, first


def copy_for(install: Path, origin: Path, passing: str, compare_status: str = "ahead") -> object:
    copy = update.Copy(install, repo="team/FCguestsys", branch="main")
    copy.git_url = str(origin)
    copy.latest_passing = lambda: {"commit": passing, "date": None, "title": "latest"}
    copy.compare = lambda base, head: {
        "status": compare_status,
        "changes": [{"commit": head, "title": "latest"}],
    }
    return copy


# ------------------------------------------------------------- update.py
def test_check_says_what_is_available(github):
    origin, install, first = github
    write_tree(origin, "VERSION = 'b'\n")
    second = commit(origin, "Second version")

    info = copy_for(install, origin, first).check()
    assert (info["state"], info["kind"], info["blocked"]) == ("up_to_date", "git", None)
    assert info["current"]["commit"] == first and info["current"]["title"] == "First version"

    info = copy_for(install, origin, second).check()
    assert info["state"] == "available" and info["changes"][0]["commit"] == second
    saved = json.loads((install / "data/update/available.json").read_text())
    assert saved["latest"]["commit"] == second

    assert copy_for(install, origin, second, "behind").check()["state"] == "newer"
    diverged = copy_for(install, origin, second, "diverged").check()
    assert (diverged["state"], diverged["blocked"]) == ("diverged", "diverged")


def test_latest_passing_picks_the_newest_passed_run(tmp_path):
    """GitHub's status=success filter lagged hours behind, so the runs are picked here."""
    copy = update.Copy(tmp_path, repo="team/FCguestsys", branch="main")
    asked = []

    def run(sha, created, status="completed", conclusion="success", branch="main"):
        return {
            "head_sha": sha,
            "head_branch": branch,
            "status": status,
            "conclusion": conclusion,
            "created_at": created,
            "head_commit": {"timestamp": created, "message": f"Version {sha}\n\nbody"},
        }

    runs = [
        run("e", "2026-12-11T09:00:00Z", status="in_progress", conclusion=None),
        run("d", "2026-12-11T08:00:00Z", conclusion="failure"),
        run("x", "2026-12-11T07:30:00Z", branch="other"),
        run("c", "2026-12-10T20:04:04Z"),
        run("b", "2026-12-09T08:28:59Z"),
    ]

    def github(path):
        asked.append(path)
        return {"workflow_runs": runs}

    copy.github = github
    latest = copy.latest_passing()
    assert latest == {"commit": "c", "date": "2026-12-10T20:04:04Z", "title": "Version c"}
    assert "status=" not in asked[0] and "branch=main" in asked[0] and "event=push" in asked[0]

    runs[:] = [run("d", "2026-12-11T08:00:00Z", conclusion="failure")]
    assert copy.latest_passing() is None


def test_check_reports_github_out_of_reach(github):
    origin, install, first = github
    copy = copy_for(install, origin, first)

    def offline():
        raise OSError("Name or service not known")

    copy.latest_passing = offline
    info = copy.check()
    assert info["state"] == "unknown" and "Could not reach GitHub" in info["error"]


def test_a_git_copy_updates_and_goes_back(github):
    origin, install, first = github
    write_tree(origin, "VERSION = 'b'\n", {"app/added.py": "NEW = True\n"})
    second = commit(origin, "Second version")
    copy = copy_for(install, origin, second)
    update.write_json(copy.request_file, {"to": second, "by": "mei", "automatic": False})

    last = copy.apply()
    assert last["result"] == "updated", last
    assert (last["from_commit"], last["to_commit"], last["by"]) == (first, second, "mei")
    assert git(install, "rev-parse", "HEAD") == second
    assert (install / "app/added.py").exists()
    assert (install / "data/backed-up").read_text() == "save --label before-update --if-data"
    assert not copy.request_file.exists()  # one attempt per request
    assert copy.state()["previous"]["commit"] == first

    copy.rollback(reason="asked")
    assert git(install, "rev-parse", "HEAD") == first
    assert not (install / "app/added.py").exists()
    assert copy.state()["last"]["result"] == "rolled_back"
    with pytest.raises(update.UpdateError):
        copy.rollback()  # nothing more to go back to


def test_a_version_that_does_not_load_is_undone(github):
    origin, install, first = github
    write_tree(origin, "raise ImportError('missing module: fancy')\n")
    broken = commit(origin, "Broken version")

    last = copy_for(install, origin, broken).apply()
    assert last["result"] == "rolled_back"
    assert "missing module: fancy" in last["message"]
    assert git(install, "rev-parse", "HEAD") == first
    assert "VERSION = 'a'" in (install / "app/main.py").read_text()


def test_local_changes_stop_an_update(github):
    origin, install, first = github
    write_tree(origin, "VERSION = 'b'\n")
    second = commit(origin, "Second version")
    (install / "app/main.py").write_text("VERSION = 'edited here'\n")

    last = copy_for(install, origin, second).apply()
    assert (last["result"], last["reason"]) == ("failed", "local_changes")
    assert git(install, "rev-parse", "HEAD") == first
    assert (install / "app/main.py").read_text() == "VERSION = 'edited here'\n"
    assert not (install / "data/backed-up").exists()  # stopped before anything was done

    git(install, "checkout", "-q", "--", "app/main.py")
    git(install, "checkout", "-q", "-b", "my-work")
    last = copy_for(install, origin, second).apply()
    assert last["reason"] == "other_branch"


def _github_zip(commit_id: str, files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for rel, text in files.items():
            archive.writestr(f"FCguestsys-{commit_id}/{rel}", text)
    return buffer.getvalue()


def test_a_zip_copy_updates_and_goes_back(tmp_path, monkeypatch):
    install = tmp_path / "install"
    install.mkdir()
    write_tree(install, "VERSION = 'a'\n", {"app/old_only.py": "OLD = True\n"})
    (install / "data/update").mkdir(parents=True)
    (install / "data/update/files.txt").write_text("app/main.py\napp/old_only.py\n")
    (install / "data/people.db").write_text("the data")
    (install / "models").mkdir()
    (install / "models/sface.onnx").write_text("model")

    new = "b" * 40
    new_files = {
        "app/__init__.py": "",
        "app/main.py": "VERSION = 'b'\n",
        "app/backup.py": BACKUP_STUB,
        "app/new.py": "NEW = True\n",
        "requirements.txt": "",
        "data/people.db": "must never be written",
        "models/sface.onnx": "must never be written",
        **{f"scripts/{n}": (REPO / "scripts" / n).read_text() for n in ("update.py", "fetch.py")},
    }
    downloads = []

    def fake_download(url, target, **kwargs):
        downloads.append(url)
        target.write_bytes(_github_zip(new, new_files))

    monkeypatch.setattr(update.fetch, "download", fake_download)
    copy = update.Copy(install, repo="team/FCguestsys", branch="main")
    copy.latest_passing = lambda: {"commit": new, "date": "2026-12-06T10:00:00Z", "title": "B"}
    assert copy.check()["state"] == "available"  # the version here is not known yet

    last = copy.apply()
    assert last["result"] == "updated", last
    assert downloads == [f"https://codeload.github.com/team/FCguestsys/zip/{new}"]
    assert (install / "app/main.py").read_text() == "VERSION = 'b'\n"
    assert (install / "app/new.py").exists() and not (install / "app/old_only.py").exists()
    assert (install / "data/people.db").read_text() == "the data"
    assert (install / "models/sface.onnx").read_text() == "model"
    assert copy.current()["commit"] == new
    copy.latest_passing = lambda: {"commit": new, "date": None, "title": "B"}
    copy.compare = lambda base, head: {"status": "identical", "changes": []}
    assert copy.check()["state"] == "up_to_date"

    copy.rollback()
    assert (install / "app/main.py").read_text() == "VERSION = 'a'\n"
    assert (install / "app/old_only.py").exists() and not (install / "app/new.py").exists()
    assert copy.current() is None  # back to the version that was never known
    assert (install / "data/update/files.txt").read_text() == "app/main.py\napp/old_only.py\n"


def test_a_zip_with_strange_paths_is_refused(tmp_path):
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("FCguestsys-x/app/main.py", "")
        zipped.writestr("FCguestsys-x/../../outside.py", "")
    with pytest.raises(update.UpdateError, match="Unexpected path"):
        update._zip_members(archive)


# -------------------------------------------------------------- serve.py
def test_health_address_comes_from_the_server_arguments():
    args = ["app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8123"]
    assert serve.health_url(args) == "http://127.0.0.1:8123/api/health"
    tls = [*args, "--ssl-keyfile", "k.pem", "--ssl-certfile", "c.pem"]
    assert serve.health_url(tls) == "https://127.0.0.1:8123/api/health"


class Scripted(serve.Supervisor):
    """A launcher whose server runs and update steps are scripted."""

    def __init__(self, root: Path, runs: list[tuple[int, bool, bool]], result="updated"):
        super().__init__(["app.main:create_app"], root=root, out=lambda line: None, grace=60)
        self.runs = runs  # (exit code, answered, asks for an update)
        self.result = result
        self.calls: list[tuple] = []

    def run_server(self, watch):
        code, answered, asks = self.runs.pop(0)
        self.calls.append(("server", watch))
        if asks:
            update.write_json(self.request_file, {"to": "b"})
        return code, answered, ["INFO:     Started server process", "ImportError: nope"]

    def run_update(self, *args):
        self.calls.append(("update", *args))
        self.request_file.unlink(missing_ok=True)
        if args[0] == "apply":
            update.write_json(
                self.root / "data/update/state.json", {"last": {"result": self.result}}
            )
        return 0


def test_the_launcher_updates_and_undoes_a_version_that_does_not_start(tmp_path):
    launcher = Scripted(tmp_path, [(0, True, True), (1, False, False), (0, True, False)])
    assert launcher.loop() == 0
    assert launcher.calls == [
        ("server", False),
        ("update", "apply"),
        ("server", True),  # the new version is watched
        ("update", "rollback", "--reason", "The new version did not start: ImportError: nope"),
        ("server", False),
    ]


def test_the_launcher_stops_with_the_server(tmp_path):
    assert Scripted(tmp_path, [(3, True, False)]).loop() == 3
    failed = Scripted(tmp_path, [(0, True, True), (0, True, False)], result="failed")
    assert failed.loop() == 0
    assert failed.calls == [("server", False), ("update", "apply"), ("server", False)]


def test_the_launcher_runs_the_server_and_tells_it(tmp_path, capsys):
    launcher = serve.Supervisor(["x"], root=tmp_path, out=lambda line: None)
    code = "import os, sys; print('supervised', os.environ.get('FC_SUPERVISED')); sys.exit(4)"
    launcher.server_command = lambda: [sys.executable, "-c", code]
    assert launcher.run_server(watch=False) == (4, True, ["supervised 1"])
    assert "supervised 1" in capsys.readouterr().out


def test_the_launcher_stops_a_new_version_that_never_answers(tmp_path):
    launcher = serve.Supervisor(["--port", "9"], root=tmp_path, out=lambda line: None, grace=1)
    launcher.server_command = lambda: [sys.executable, "-c", "import time; time.sleep(60)"]
    started = time.monotonic()
    code, answered, _ = launcher.run_server(watch=True)
    assert code != 0 and not answered and time.monotonic() - started < 30


# --------------------------------------------------------- the admin panel
AVAILABLE = {
    "checked_at": "2026-12-06T10:00:00+00:00",
    "kind": "git",
    "current": {"commit": "a" * 40, "date": "2026-12-01T10:00:00+00:00", "title": "Old"},
    "latest": {"commit": "b" * 40, "date": "2026-12-05T10:00:00+00:00", "title": "New"},
    "state": "available",
    "changes": [{"commit": "b" * 40, "title": "Classes on the calendar"}],
    "blocked": None,
    "error": None,
}


def write_available(settings, **changes) -> None:
    settings.update_dir.mkdir(parents=True, exist_ok=True)
    (settings.update_dir / "available.json").write_text(json.dumps({**AVAILABLE, **changes}))


def test_admins_see_the_update_status(admin_client, settings):
    write_available(settings)
    info = admin_client.get("/api/admin/update").json()
    assert info["state"] == "available" and info["latest"]["commit"] == "b" * 40
    assert info["changes"] == [
        {"commit": "b" * 40, "date": None, "title": "Classes on the calendar"}
    ]
    # FC_AUTO_UPDATE is the default (off in tests); the admin panel's choice is kept apart.
    assert (info["supervised"], info["auto"], info["auto_time"]) == (False, False, "03:00")

    changed = admin_client.patch("/api/admin/update", json={"auto": True}).json()
    assert changed["auto"] is True
    assert json.loads((settings.update_dir / "settings.json").read_text()) == {"auto": True}
    assert admin_client.patch("/api/admin/update", json={"auto": False}).json()["auto"] is False


def test_only_admins_see_updates(admin_client, settings):
    write_available(settings)
    account = admin_client.post(
        "/api/admin/accounts", json={"username": "mei", "display_name": "Mei", "role": "mentor"}
    ).json()
    browser = LanClient(admin_client.app)
    password = account["temporary_password"]
    browser.post("/api/auth/login", json={"username": "mei", "password": password})
    browser.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": "mei-long-password"},
    )
    refused = browser.get("/api/admin/update")
    assert refused.status_code == 403 and refused.json()["code"] == "admin_only"
    assert browser.post("/api/admin/update").json()["code"] == "admin_only"


def test_checking_asks_github_at_most_once_a_minute(admin_client, settings, monkeypatch):
    checks = []
    monkeypatch.setattr(Updates, "check", lambda self: checks.append(1) or self.checked())
    write_available(settings, checked_at=datetime.now().astimezone().isoformat())
    admin_client.post("/api/admin/update/check")
    assert checks == []
    write_available(settings, checked_at="2026-01-01T00:00:00+00:00")
    admin_client.post("/api/admin/update/check")
    assert checks == [1]


def test_an_update_needs_the_launcher(admin_client, settings, monkeypatch):
    write_available(settings)
    refused = admin_client.post("/api/admin/update")
    assert refused.status_code == 409 and refused.json()["code"] == "update_unsupervised"

    monkeypatch.setenv("FC_SUPERVISED", "1")
    write_available(settings, blocked="local_changes")
    blocked = admin_client.post("/api/admin/update").json()
    assert (blocked["code"], blocked["params"]) == ("update_blocked", {"reason": "local_changes"})
    write_available(settings, state="up_to_date")
    assert admin_client.post("/api/admin/update").json()["code"] == "update_none"


def test_an_admin_starts_an_update(admin_client, settings, monkeypatch):
    monkeypatch.setenv("FC_SUPERVISED", "1")
    write_available(settings)
    stopped = []
    admin_client.app.state.stop_server = lambda: stopped.append(True)

    answer = admin_client.post("/api/admin/update")
    assert answer.status_code == 200 and answer.json() == {"restarting": True}
    request = json.loads((settings.update_dir / "request.json").read_text())
    assert (request["to"], request["by"], request["automatic"]) == ("b" * 40, "admin", False)
    deadline = time.monotonic() + 5
    while not stopped and time.monotonic() < deadline:
        time.sleep(0.1)
    assert stopped == [True]  # once the answer was sent
    again = admin_client.post("/api/admin/update")
    assert again.json()["code"] == "update_pending"


def test_a_left_over_request_is_dropped_at_start(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.conftest import FakeEngine

    settings.update_dir.mkdir(parents=True)
    (settings.update_dir / "request.json").write_text("{}")
    with TestClient(create_app(settings, FakeEngine())):
        assert not (settings.update_dir / "request.json").exists()


@pytest.fixture
def db(settings):
    """The database alone, with no server running (its watcher must not act in these tests)."""
    from app.database import create_db_engine, create_session_factory, upgrade_schema

    engine = create_db_engine(settings.database_url)
    upgrade_schema(engine)
    with create_session_factory(engine)() as session:
        yield session
    engine.dispose()


def _night(hour: int, minute: int = 30) -> datetime:
    """A moment on 6 Dec 2026 in Taipei, as the naive UTC the database uses."""
    return datetime(2026, 12, 6, hour, minute) - timedelta(hours=8)


def test_automatic_updates_wait_for_an_empty_night(db, settings, monkeypatch):
    monkeypatch.setenv("FC_SUPERVISED", "1")
    write_available(settings, checked_at=datetime.now().astimezone().isoformat())
    updates = Updates(settings)
    updates.set_auto(True)
    assert not updates.due(db, _night(2))  # before 03:00
    assert not updates.due(db, _night(5, 1))  # the window is 03:00 to 05:00
    person = Person(full_name="Late Night", person_type=PersonType.USER, is_inside=True)
    db.add(person)
    db.commit()
    assert not updates.due(db, _night(3))  # someone is in
    person.is_inside = False
    db.add(
        AccessEvent(
            person_name="Late Night",
            person_type=PersonType.USER,
            direction=Direction.OUT,
            granted=True,
            created_at=_night(3, 20),
        )
    )
    db.commit()
    assert not updates.due(db, _night(3, 30))  # left 10 minutes ago
    assert updates.due(db, _night(3, 45))
    request = json.loads((settings.update_dir / "request.json").read_text())
    assert (request["automatic"], request["by"]) == (True, None)


def test_automatic_updates_do_not_retry_a_failed_version(db, settings, monkeypatch):
    monkeypatch.setenv("FC_SUPERVISED", "1")
    write_available(settings, checked_at=datetime.now().astimezone().isoformat())
    last = {"result": "rolled_back", "to_commit": "b" * 40, "message": "did not start"}
    (settings.update_dir / "state.json").write_text(json.dumps({"last": last}))
    updates = Updates(settings)
    updates.set_auto(True)
    assert not updates.due(db, _night(3, 45))
    updates.set_auto(False)
    (settings.update_dir / "state.json").unlink()
    assert not updates.due(db, _night(3, 45))  # turned off
    updates.set_auto(True)
    assert updates.due(db, _night(3, 45))


def test_github_is_asked_again_when_the_night_window_opens(db, settings, monkeypatch):
    monkeypatch.setenv("FC_SUPERVISED", "1")
    checks = []
    monkeypatch.setattr(Updates, "check", lambda self: checks.append(1) or self.checked())
    # Checked at 02:00 Taipei: recent, but from before tonight's window (03:00).
    write_available(settings, checked_at=(_night(2, 0)).isoformat() + "+00:00")
    monkeypatch.setattr("app.services.updates.utcnow", lambda: _night(2, 30))
    updates = Updates(settings)
    updates.set_auto(True)
    updates.due(db, _night(2, 30))
    assert checks == []  # before the window, a check two hours old is fine
    updates.due(db, _night(3, 1))
    assert checks == [1]


def test_an_update_retires_settings_left_at_an_old_default(tmp_path):
    env = tmp_path / ".env"
    env.write_text("FC_A=1\nexport FC_MATCH_THRESHOLD='0.40'\n# FC_MATCH_THRESHOLD=0.40\n")
    assert update.retire_old_defaults(env) == ["FC_MATCH_THRESHOLD"]
    lines = env.read_text().splitlines()
    assert lines[0] == "FC_A=1" and all(line.startswith("#") for line in lines[1:])
    assert update.retire_old_defaults(env) == []  # once only
    env.write_text("FC_MATCH_THRESHOLD=0.45\n")
    assert update.retire_old_defaults(env) == []
    assert update.retire_old_defaults(tmp_path / "missing") == []
