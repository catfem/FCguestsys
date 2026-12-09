"""Full backups, faces included, and restoring one (app/services/backup.py, app/backup.py)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import undefer

from app import backup as backup_cli
from app.config import Settings
from app.database import create_db_engine, upgrade_schema
from app.main import create_app
from app.models import AccessEvent, Account, FaceSample, Person
from app.services.backup import Backups
from tests.conftest import ADMIN, BLUE, RED, FakeEngine, LanClient, register, scan

TPE = timedelta(hours=8)


def utc(local: str) -> datetime:
    return datetime.fromisoformat(local) - TPE


def login(client, username, password):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def fresh_install(tmp_path, name="fresh", **overrides) -> TestClient:
    """Another server with its own empty database, as after reinstalling."""
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / name / 'new.db'}",
        admin_username=overrides.pop("admin_username", "admin"),
        admin_password=overrides.pop("admin_password", "brand-new-install-pw"),
        secret_key="another-secret",
        min_face_size=60,
        match_threshold=0.9,
        export_dir=tmp_path / name / "exports",
        backup_dir=tmp_path / name / "backups",
        kiosk_confirm_scans=overrides.pop("kiosk_confirm_scans", 1),
        **overrides,
    )
    return LanClient(create_app(settings, FakeEngine()))


def download(client) -> bytes:
    response = client.get("/api/admin/backup")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert "fcguestsys-backup-" in response.headers["content-disposition"]
    return response.content


def upload(client, data: bytes):
    files = {"file": ("backup.zip", data, "application/zip")}
    return client.post("/api/admin/backups/restore", files=files)


def rows(client, model):
    with client.app.state.session_factory() as db:
        # Every column, the deferred ones (a face's embeddings and photo) included.
        return db.query(model).options(undefer("*")).order_by(model.id).all()


def rewrite(data: bytes, change) -> bytes:
    """The backup with its files passed through `change(name, bytes) -> bytes | None`."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            content = change(name, old.read(name))
            if content is not None:
                new.writestr(name, content)
    return out.getvalue()


# --------------------------------------------------------------------- backup
def test_the_backup_holds_every_table_faces_included(admin_client):
    amy = register(admin_client, RED, full_name="Amy 陳").json()["person"]
    assert scan(admin_client, RED).json()["access"]["granted"] is True
    with zipfile.ZipFile(io.BytesIO(download(admin_client))) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        people = [json.loads(line) for line in archive.read("tables/people.jsonl").splitlines()]
        samples = archive.read("tables/face_samples.jsonl").splitlines()
        names = archive.namelist()
    assert manifest["format"] == "fcguestsys-backup" and manifest["format_version"] == 1
    assert manifest["tables"]["people"] == 1 and manifest["tables"]["face_samples"] == 3
    assert people[0]["full_name"] == "Amy 陳" and people[0]["person_type"] == "user"
    assert people[0]["id"] == amy["id"] and people[0]["created_at"].startswith("20")
    assert len(samples) == 3 and "tables/accounts.jsonl" in names
    assert "tables/access_events.jsonl" in names


def test_restore_after_a_reinstall_brings_everything_back(admin_client, tmp_path):
    amy = register(admin_client, RED, full_name="Amy").json()["person"]
    scan(admin_client, RED)
    data = download(admin_client)
    before = rows(admin_client, FaceSample)

    with fresh_install(tmp_path) as new:
        assert login(new, "admin", "brand-new-install-pw").status_code == 200
        assert scan(new, RED).json()["status"] == "unknown"  # nobody registered yet
        result = upload(new, data)
        assert result.status_code == 200, result.text
        body = result.json()
        assert body["tables"]["people"] == 1 and body["tables"]["face_samples"] == 3
        assert body["signed_in"] is True  # the same "admin" account in both
        assert body["before"].endswith("-before-restore.zip")

        # The faces, byte for byte, and recognised again straight away.
        after = rows(new, FaceSample)
        assert [(s.id, s.embedding, s.thumbnail) for s in after] == [
            (s.id, s.embedding, s.thumbnail) for s in before
        ]
        [person] = rows(new, Person)
        assert (person.id, person.full_name, person.is_inside) == (amy["id"], "Amy", True)
        assert [e.granted for e in rows(new, AccessEvent)] == [True]
        assert scan(new, RED).json()["person"]["full_name"] == "Amy"

        # The accounts too: the backup's password works, the new install's no longer does.
        new.post("/api/auth/logout")
        assert login(new, "admin", "brand-new-install-pw").status_code == 401
        assert login(new, ADMIN["username"], ADMIN["password"]).status_code == 200


def test_a_restore_can_be_undone(admin_client, tmp_path):
    register(admin_client, RED, full_name="Amy")
    data = download(admin_client)
    with fresh_install(tmp_path) as new:
        login(new, "admin", "brand-new-install-pw")
        register(new, BLUE, full_name="Ben")
        saved = upload(new, data).json()["before"]
        login(new, ADMIN["username"], ADMIN["password"])
        listing = new.get("/api/admin/backups").json()
        assert saved in [a["name"] for a in listing["archives"]] and listing["keep_days"] == 7
        assert new.get(f"/api/admin/backups/{saved}").status_code == 200

        undo = new.post(f"/api/admin/backups/{saved}/restore")
        # Its admin is "admin" too, not changed since: still signed in.
        assert undo.status_code == 200 and undo.json()["signed_in"] is True
        assert [p.full_name for p in rows(new, Person)] == ["Ben"]
        assert scan(new, BLUE).json()["person"]["full_name"] == "Ben"
        assert scan(new, RED).json()["person"] is None


def test_signed_out_when_the_account_is_not_in_the_backup(admin_client, tmp_path):
    data = download(admin_client)
    with fresh_install(tmp_path, admin_username="boss") as new:
        login(new, "boss", "brand-new-install-pw")
        result = upload(new, data).json()
        assert result["signed_in"] is False
        assert new.get("/api/admin/people").status_code == 401
        assert login(new, "boss", "brand-new-install-pw").status_code == 401
        assert login(new, ADMIN["username"], ADMIN["password"]).status_code == 200


def test_files_that_are_not_backups_change_nothing(admin_client):
    register(admin_client, RED, full_name="Amy")
    good = download(admin_client)
    folder = admin_client.app.state.settings.backup_dir

    def refused(data: bytes, code="backup_invalid") -> str:
        response = upload(admin_client, data)
        assert response.status_code == 422 and response.json()["code"] == code, response.text
        return response.json()["detail"]

    assert "not a ZIP" in refused(b"hello")
    assert "not a backup" in refused(
        rewrite(good, lambda n, c: None if n == "manifest.json" else c)
    )
    newer = json.dumps({"format": "fcguestsys-backup", "format_version": 2}).encode()
    refused(rewrite(good, lambda n, c: newer if n == "manifest.json" else c), "backup_too_new")
    extra = io.BytesIO(good)
    with zipfile.ZipFile(extra, "a") as archive:
        archive.writestr("../evil.sh", "rm -rf /")
    assert "Unexpected file" in refused(extra.getvalue())

    # A damaged row, after other tables were already filled: all rolled back.
    broken = rewrite(
        good, lambda n, c: c + b'{"id": "x", "embedding": "!!"}\n' if "face_samples" in n else c
    )
    assert "face_samples" in refused(broken)

    # A row that breaks the database's rules: a face of someone not in the backup.
    def orphan(name, content):
        if "face_samples" not in name:
            return content
        row = json.loads(content.splitlines()[0])
        row.update(id=99, person_id=12345)
        return content + json.dumps(row).encode() + b"\n"

    assert "does not fit this database" in refused(rewrite(good, orphan))

    assert [p.full_name for p in rows(admin_client, Person)] == ["Amy"]
    assert len(rows(admin_client, FaceSample)) == 3
    assert scan(admin_client, RED).json()["person"]["full_name"] == "Amy"
    assert not any(folder.glob("*-before-restore.zip"))  # nothing was replaced: none kept


def test_a_backup_from_an_older_version_restores(admin_client, tmp_path):
    """Columns and tables added since are missing from its files: they take their defaults."""
    register(admin_client, RED, full_name="Amy")

    def older(name, content):
        if name == "tables/messages.jsonl":
            return None  # a table that did not exist yet
        if name == "tables/face_samples.jsonl":
            lines = [json.loads(line) for line in content.splitlines()]
            for line in lines:
                del line["extra_embeddings"], line["extra_models"], line["source"]
            return "\n".join(json.dumps(line) for line in lines).encode()
        return content

    data = rewrite(download(admin_client), older)
    with fresh_install(tmp_path) as new:
        login(new, "admin", "brand-new-install-pw")
        assert upload(new, data).status_code == 200
        samples = rows(new, FaceSample)
        assert len(samples) == 3 and samples[0].extra_embeddings is None
        assert samples[0].source is None  # a registration photo, as before learning existed
        assert scan(new, RED).json()["person"]["full_name"] == "Amy"


def test_only_admins_back_up_and_restore(admin_client):
    created = admin_client.post(
        "/api/admin/accounts",
        json={"username": "mei", "display_name": "Mei", "role": "mentor"},
    ).json()
    mentor = LanClient(admin_client.app)
    login(mentor, "mei", created["temporary_password"])
    mentor.post(
        "/api/auth/password",
        json={"current_password": created["temporary_password"], "new_password": "mei's pw 2026"},
    )
    data = download(admin_client)
    assert mentor.get("/api/admin/backup").json()["code"] == "admin_only"
    assert mentor.get("/api/admin/backups").json()["code"] == "admin_only"
    assert upload(mentor, data).json()["code"] == "admin_only"
    assert LanClient(admin_client.app).get("/api/admin/backup").status_code == 401


# ------------------------------------------------------------ daily backups
def test_a_backup_is_saved_every_morning_and_old_ones_dropped(client, tmp_path):
    settings = client.app.state.settings.model_copy(
        update={"auto_backup_days": 2, "backup_dir": tmp_path / "auto-backups"}
    )
    backups = Backups(client.app.state.db_engine, settings)
    undo = backups.save("before-restore", utc("2026-11-30 12:00"))
    assert backups.auto_backup(utc("2026-12-01 05:00")) is None  # before the night ends
    first = backups.auto_backup(utc("2026-12-01 06:30"))
    assert first.name == "fcguestsys-backup-2026-12-01-0630-daily.zip"
    assert backups.auto_backup(utc("2026-12-01 18:00")) is None  # already done today
    backups.auto_backup(utc("2026-12-02 07:00"))
    backups.auto_backup(utc("2026-12-03 07:00"))
    assert [p.name for p in backups.archives()] == [
        "fcguestsys-backup-2026-12-03-0700-daily.zip",
        "fcguestsys-backup-2026-12-02-0700-daily.zip",
        undo.name,  # kept: only daily ones are dropped
    ]
    off = settings.model_copy(update={"auto_backup_days": 0})
    assert Backups(client.app.state.db_engine, off).auto_backup(utc("2026-12-04 07:00")) is None
    assert backups.archive("../../etc/passwd") is None
    assert backups.archive("fcguestsys-backup-2026-12-03-0700-daily.zip") is not None


# ----------------------------------------------------------- command line
def test_the_command_line_saves_and_restores(admin_client, tmp_path, monkeypatch, capsys):
    register(admin_client, RED, full_name="Amy")
    monkeypatch.chdir(tmp_path)  # no .env of the project's
    monkeypatch.setenv("FC_DATABASE_URL", admin_client.app.state.settings.database_url)
    monkeypatch.setenv("FC_BACKUP_DIR", str(tmp_path / "cli-backups"))
    assert backup_cli.main(["save", "--label", "before-update"]) == 0
    [saved] = (tmp_path / "cli-backups").glob("*-before-update.zip")
    assert backup_cli.main(["list"]) == 0
    assert saved.name in capsys.readouterr().out

    # Into a new, empty database: the tables are made first, nothing to keep.
    new_db = tmp_path / "reinstalled" / "fc.db"
    monkeypatch.setenv("FC_DATABASE_URL", f"sqlite:///{new_db}")
    assert backup_cli.main(["save", "--if-data"]) == 0
    assert "empty" in capsys.readouterr().out
    assert backup_cli.main(["restore", str(saved)]) == 1  # not a terminal: needs --yes
    assert backup_cli.main(["restore", "--yes", str(saved)]) == 0
    out = capsys.readouterr().out
    assert "Restored: 1 person, 3 face photos" in out and "as it was" not in out
    engine = create_db_engine(f"sqlite:///{new_db}")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT full_name FROM people").scalar() == "Amy"
        assert conn.exec_driver_sql("SELECT count(*) FROM accounts").scalar() == 1
    engine.dispose()

    assert backup_cli.main(["restore", "--yes", str(tmp_path / "missing.zip")]) == 1
    (tmp_path / "junk.zip").write_bytes(b"junk")
    assert backup_cli.main(["restore", "--yes", str(tmp_path / "junk.zip")]) == 1
    assert "not a ZIP" in capsys.readouterr().err


def test_backup_of_a_database_from_an_older_version(tmp_path):
    """The command line upgrades the schema first, as the server would at start-up."""
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_db_engine(url)
    upgrade_schema(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE face_samples DROP COLUMN extra_models")
    assert "face_samples.extra_models" in upgrade_schema(engine)
    settings = Settings(database_url=url, backup_dir=tmp_path / "b")
    path = Backups(engine, settings).save(
        now=datetime(2026, 12, 4, tzinfo=UTC).replace(tzinfo=None)
    )
    assert path.name == "fcguestsys-backup-2026-12-04-0800.zip"  # local time (UTC+8)
    with engine.connect() as conn:
        assert conn.execute(Account.__table__.select()).first() is None
    engine.dispose()
