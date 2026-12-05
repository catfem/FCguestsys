"""Full backups of the database, faces included, and restoring one.

A backup is a ZIP: ``manifest.json`` and one JSON-lines file per table (``tables/<name>.jsonl``)
holding every row: people, their face photos and embeddings, the access log, hours, points,
accounts (password hashes), messages, kiosk pairings and the rest. Unlike the CSV export, it can
be read back in: into a fresh install (say, after reinstalling the system), into a newer version
(columns added since stay empty or take their default; embeddings of a recognition model turned
on since are computed from the face photos when the server starts), and into another database
(SQLite or PostgreSQL).

Restoring replaces everything in the database with the backup's contents. The data as it was
is saved as a backup first (``...-before-restore.zip``), so a restore can be undone.

Admins download and restore backups on the System page; one is also saved automatically every
morning (FC_AUTO_BACKUP_DAYS keeps that many) in FC_BACKUP_DIR. From a shell (the installers use
it): ``python -m app.backup save`` and ``python -m app.backup restore <file>``.
"""

from __future__ import annotations

import base64
import enum
import io
import json
import logging
import re
import zipfile
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import IO, Any

from sqlalchemy import (
    Column,
    Connection,
    Engine,
    Integer,
    Table,
    delete,
    func,
    insert,
    select,
    text,
)
from sqlalchemy import Date as SADate
from sqlalchemy import DateTime as SADateTime
from sqlalchemy import Enum as SAEnum
from sqlalchemy import LargeBinary as SALargeBinary
from sqlalchemy import Time as SATime
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.types import TypeDecorator

from app import __version__
from app.config import Settings
from app.database import Base
from app.models import utcnow
from app.services.errors import InvalidInputError

logger = logging.getLogger(__name__)

FORMAT = "fcguestsys-backup"
FORMAT_VERSION = 1
MANIFEST = "manifest.json"
TABLE_FILE = re.compile(r"^tables/([a-z][a-z0-9_]*)\.jsonl$")
ARCHIVE_NAME = re.compile(r"^fcguestsys-backup-\d{4}-\d{2}-\d{2}-\d{4}(-[a-z-]+)?\.zip$")
# Limits for a backup being restored: far beyond a workshop's data, well short of a zip bomb.
MAX_UNCOMPRESSED = 8 << 30
MAX_ROW_BYTES = 64 << 20
BATCH = 500


class BackupError(InvalidInputError):
    """Why a file cannot be restored; the message is also the `reason` param, for clients."""

    default_code = "backup_invalid"

    def __init__(self, message: str, code: str | None = None, **params: Any) -> None:
        super().__init__(message, code, reason=message, **params)


def _tables() -> list[Table]:
    """Every table, parents before the tables that refer to them."""
    return list(Base.metadata.sorted_tables)


def _kind(column: Column) -> str:
    kind = column.type
    if isinstance(kind, TypeDecorator):
        kind = kind.impl_instance
    if isinstance(kind, SALargeBinary):
        return "bytes"
    if isinstance(kind, SAEnum) and kind.enum_class is not None:
        return "enum"
    if isinstance(kind, SADateTime):
        return "datetime"
    if isinstance(kind, SADate):
        return "date"
    if isinstance(kind, SATime):
        return "time"
    return "plain"


def _encode(value: Any) -> Any:
    if isinstance(value, enum.Enum):  # before str: most are StrEnums
        return value.value
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, bytes | bytearray | memoryview):
        return base64.b64encode(bytes(value)).decode("ascii")
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    raise TypeError(f"cannot back up a {type(value).__name__}")


def _decode(column: Column, value: Any) -> Any:
    if value is None:
        return None
    kind = _kind(column)
    if kind == "bytes":
        return base64.b64decode(value, validate=True)
    if kind == "enum":
        enum_class = column.type.enum_class
        try:
            return enum_class(value)
        except ValueError:
            return enum_class[value]  # by name: raises KeyError for an unknown one
    if kind == "datetime":
        return datetime.fromisoformat(value)
    if kind == "date":
        return date.fromisoformat(value)
    if kind == "time":
        return time.fromisoformat(value)
    return value


class Backups:
    def __init__(self, engine: Engine, settings: Settings) -> None:
        self.engine = engine
        self.settings = settings

    # ------------------------------------------------------------------ writing
    def filename(self, now: datetime | None = None, label: str = "") -> str:
        local = (now or utcnow()).replace(tzinfo=UTC).astimezone(self.settings.tz)
        return f"fcguestsys-backup-{local:%Y-%m-%d-%H%M}{'-' + label if label else ''}.zip"

    def write(self, out: IO[bytes], now: datetime | None = None) -> dict[str, int]:
        """Write a backup of everything to `out`; return the rows per table."""
        counts: dict[str, int] = {}
        made = (now or utcnow()).replace(tzinfo=UTC)
        stamp = made.astimezone(self.settings.tz).timetuple()[:6]  # ZIP times are local
        with (
            zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive,
            self.engine.connect() as conn,
        ):
            # Every table as of the same moment: a face saved halfway through must not end up
            # in the backup without the person it belongs to.
            if conn.dialect.name == "postgresql":
                conn.execution_options(isolation_level="REPEATABLE READ")
            with conn.begin():
                if conn.dialect.name == "sqlite":
                    conn.exec_driver_sql("BEGIN")  # pysqlite only begins one to write
                for table in _tables():
                    count = 0
                    info = zipfile.ZipInfo(f"tables/{table.name}.jsonl", stamp)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with archive.open(info, "w") as member:
                        rows = conn.execute(select(table)).mappings()
                        for row in rows:
                            line = {key: _encode(value) for key, value in row.items()}
                            member.write(json.dumps(line, ensure_ascii=False).encode() + b"\n")
                            count += 1
                    counts[table.name] = count
            manifest = {
                "format": FORMAT,
                "format_version": FORMAT_VERSION,
                "app_version": __version__,
                "created_at": made.isoformat(),
                "tables": counts,
            }
            info = zipfile.ZipInfo(MANIFEST, stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, json.dumps(manifest, indent=2))
        return counts

    def build(self, now: datetime | None = None) -> bytes:
        buffer = io.BytesIO()
        self.write(buffer, now)
        return buffer.getvalue()

    def save(
        self, label: str = "", now: datetime | None = None, folder: Path | None = None
    ) -> Path:
        """Save a backup in the backup folder (or `folder`); return its path."""
        folder = folder or self.folder
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / self.filename(now, label)
        partial = target.with_suffix(".part")
        with partial.open("wb") as out:
            self.write(out, now)
        partial.replace(target)
        return target

    def has_data(self) -> bool:
        """Whether any table has a row (a new install's database has none)."""
        with self.engine.connect() as conn:
            return any(
                conn.execute(select(func.count()).select_from(table)).scalar()
                for table in _tables()
            )

    # -------------------------------------------------------- automatic backups
    @property
    def folder(self) -> Path:
        return Path(self.settings.backup_dir)

    def archives(self) -> list[Path]:
        """Backups kept on the server, newest first."""
        if not self.folder.is_dir():
            return []
        found = [p for p in self.folder.iterdir() if ARCHIVE_NAME.match(p.name)]
        return sorted(found, key=lambda p: p.name[len("fcguestsys-backup-") :], reverse=True)

    def archive(self, name: str) -> Path | None:
        if not ARCHIVE_NAME.match(name):
            return None
        path = self.folder / name
        return path if path.is_file() else None

    def auto_backup(self, now: datetime | None = None) -> Path | None:
        """Once a day, after the night's automatic sign-outs: save a backup, drop old ones (the
        ones saved before a restore are kept until an admin deletes them)."""
        days = self.settings.auto_backup_days
        if days <= 0:
            return None
        now = now or utcnow()
        local = now.replace(tzinfo=UTC).astimezone(self.settings.tz)
        if local.time() < self.settings.auto_sign_out_time:
            return None
        daily = [p for p in self.archives() if p.name.endswith("-daily.zip")]
        if any(p.name.startswith(f"fcguestsys-backup-{local:%Y-%m-%d}-") for p in daily):
            return None
        target = self.save("daily", now)
        for old in [target, *daily][days:]:
            old.unlink(missing_ok=True)
        return target

    # ---------------------------------------------------------------- restoring
    def read_manifest(self, path: Path) -> dict[str, Any]:
        """The backup's manifest, after checking the file is a backup this version can read."""
        try:
            archive = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError):
            raise BackupError("That file is not a backup (not a ZIP file).") from None
        with archive:
            names = archive.namelist()
            if MANIFEST not in names:
                raise BackupError("That ZIP file is not a backup from this system.")
            if sum(info.file_size for info in archive.infolist()) > MAX_UNCOMPRESSED:
                raise BackupError("That backup is too large to restore.")
            try:
                manifest = json.loads(archive.read(MANIFEST))
            except ValueError:
                raise BackupError("The backup's manifest is damaged.") from None
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise BackupError("That ZIP file is not a backup from this system.")
        version = manifest.get("format_version")
        if not isinstance(version, int) or version > FORMAT_VERSION:
            raise BackupError(
                "That backup was made by a newer version. Update this server first.",
                "backup_too_new",
            )
        return manifest

    def restore(self, path: Path, keep_current: bool = True) -> dict[str, Any]:
        """Replace everything in the database with the backup at `path`.

        With `keep_current`, the data as it was is saved as a backup first. Returns the rows
        restored per table, the tables the backup did not know (left empty) and the backup's
        own tables this version does not have (skipped), and the backup saved first.
        """
        manifest = self.read_manifest(path)
        tables = {table.name: table for table in _tables()}
        with zipfile.ZipFile(path) as archive:
            files = {}
            for name in archive.namelist():
                if match := TABLE_FILE.match(name):
                    files[match.group(1)] = name
                elif name != MANIFEST and not name.endswith("/"):
                    raise BackupError(f"Unexpected file in the backup: {name}")
            before = self.save("before-restore") if keep_current else None
            try:
                restored = self._replace_all(archive, files)
            except BaseException:
                if before:  # nothing changed: the copy is not needed
                    before.unlink(missing_ok=True)
                raise
        unknown = sorted(set(files) - set(tables))
        missing = sorted(set(tables) - set(files))
        logger.info(
            "Restored a backup from %s (made %s by version %s): %s",
            path.name,
            manifest.get("created_at"),
            manifest.get("app_version"),
            ", ".join(f"{n} {c}" for n, c in restored.items() if c),
        )
        return {
            "tables": restored,
            "missing": missing,
            "skipped": unknown,
            "before": before,
            "manifest": manifest,
        }

    def _replace_all(self, archive: zipfile.ZipFile, files: dict[str, str]) -> dict[str, int]:
        """In one transaction: empty every table, then fill it from the backup."""
        restored: dict[str, int] = {}
        try:
            with self.engine.begin() as conn:
                for table in reversed(_tables()):
                    conn.execute(delete(table))
                for table in _tables():
                    if table.name in files:
                        restored[table.name] = self._insert(conn, table, archive, files[table.name])
                self._reset_sequences(conn)
        except SQLAlchemyError as exc:
            detail = str(getattr(exc, "orig", None) or exc).splitlines()[0]
            raise BackupError(
                f"The backup does not fit this database ({detail}). Nothing was changed."
            ) from None
        return restored

    def _insert(self, conn: Connection, table: Table, archive: zipfile.ZipFile, member: str) -> int:
        columns = {column.name: column for column in table.columns}
        batch: list[dict[str, Any]] = []
        count = 0
        number = 0
        with archive.open(member) as lines:
            while raw := lines.readline(MAX_ROW_BYTES + 1):
                number += 1
                if len(raw) > MAX_ROW_BYTES:
                    raise BackupError(f"{member}, line {number}: too long.")
                if not raw.strip():
                    continue
                try:
                    row = json.loads(raw)
                    if not isinstance(row, dict):
                        raise ValueError("not an object")
                    values = {
                        key: _decode(columns[key], value)
                        for key, value in row.items()
                        if key in columns
                    }
                except (ValueError, KeyError, TypeError) as exc:
                    raise BackupError(
                        f"{member}, line {number}: {exc}. Nothing was changed."
                    ) from None
                batch.append(values)
                if len(batch) >= BATCH:
                    count += self._flush(conn, table, batch)
        return count + self._flush(conn, table, batch)

    @staticmethod
    def _flush(conn: Connection, table: Table, batch: list[dict[str, Any]]) -> int:
        if not batch:
            return 0
        # Rows may lack columns added after the backup was made: insert each set of columns
        # in its own statement, so a missing column takes its default.
        by_columns: dict[tuple[str, ...], list[dict[str, Any]]] = {}
        for row in batch:
            by_columns.setdefault(tuple(sorted(row)), []).append(row)
        for rows in by_columns.values():
            conn.execute(insert(table), rows)
        count = len(batch)
        batch.clear()
        return count

    @staticmethod
    def _reset_sequences(conn: Connection) -> None:
        """PostgreSQL hands out new ids from a sequence, which the restored rows did not move
        on. (SQLite takes the highest id in the table.)"""
        if conn.dialect.name != "postgresql":
            return
        for table in _tables():
            [*key] = table.primary_key.columns
            if len(key) != 1 or not isinstance(key[0].type, Integer):
                continue
            highest = conn.execute(select(func.max(key[0]))).scalar()
            conn.execute(
                text("SELECT setval(pg_get_serial_sequence(:t, :c), :v, :called)"),
                {"t": table.name, "c": key[0].name, "v": highest or 1, "called": bool(highest)},
            )
