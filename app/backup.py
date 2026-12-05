"""Back up and restore everything from a shell (see app/services/backup.py).

    python -m app.backup save [--to FOLDER] [--label WORD] [--if-data]
    python -m app.backup restore FILE [--yes]
    python -m app.backup list

Run from the project folder, so the settings in .env apply. Restore with the server stopped,
or restart it afterwards: a running server keeps the faces it had loaded until it restarts.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from app.config import Settings
from app.database import create_db_engine, upgrade_schema
from app.services.backup import BackupError, Backups

LABEL = re.compile(r"^[a-z]+(-[a-z]+)*$")


def _label(value: str) -> str:
    if value and not LABEL.fullmatch(value):  # argparse checks the default "" too
        raise argparse.ArgumentTypeError("lowercase letters and dashes only, e.g. before-update")
    return value


def _count(counts: dict[str, int], table: str, one: str, many: str) -> str:
    number = counts.get(table, 0)
    return f"{number} {one if number == 1 else many}"


def _size(path: Path) -> str:
    size = path.stat().st_size
    return f"{size / (1 << 20):.1f} MB" if size >= 1 << 20 else f"{max(1, size >> 10)} KB"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.backup",
        description="Back up everything (faces included) to one file, or restore such a file.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    save = sub.add_parser("save", help="save a backup file")
    save.add_argument("--to", type=Path, help="folder to save it in (default: FC_BACKUP_DIR)")
    save.add_argument("--label", type=_label, default="", help="added to the file name")
    save.add_argument(
        "--if-data", action="store_true", help="do nothing when the database is empty"
    )
    restore = sub.add_parser("restore", help="replace everything with a backup file")
    restore.add_argument("file", type=Path)
    restore.add_argument("-y", "--yes", action="store_true", help="do not ask first")
    sub.add_parser("list", help="list the backups saved on this server")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings()
    engine = create_db_engine(settings.database_url)
    upgrade_schema(engine)  # a database from an older version gets the newer columns first
    backups = Backups(engine, settings)
    try:
        if args.command == "save":
            if args.if_data and not backups.has_data():
                print("The database is empty: nothing to back up.")
                return 0
            path = backups.save(args.label, folder=args.to)
            print(f"Saved a backup: {path} ({_size(path)})")
        elif args.command == "list":
            found = backups.archives()
            for path in found:
                print(f"{path.name}  {_size(path)}")
            print(f"{len(found)} backup(s) in {backups.folder}")
        else:
            return _restore(backups, args.file.expanduser().resolve(), args.yes)
    except BackupError as exc:
        print(f"Backup: {exc.message}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0


def _restore(backups: Backups, path: Path, yes: bool) -> int:
    if not path.is_file():
        print(f"No such file: {path}", file=sys.stderr)
        return 1
    manifest = backups.read_manifest(path)
    people = manifest.get("tables", {}).get("people", "?")
    made = str(manifest.get("created_at", "?"))[:16].replace("T", " ")
    version = manifest.get("app_version", "?")
    print(f"{path.name}: made {made} UTC by version {version}, {people} people.")
    if not yes:
        if not sys.stdin.isatty():
            print("Add --yes to restore without being asked.", file=sys.stderr)
            return 1
        answer = input("Replace everything in this database with it? Type yes: ")
        if answer.strip().lower() != "yes":
            print("Nothing was changed.")
            return 1
    result = backups.restore(path, keep_current=backups.has_data())
    if result["before"]:
        print(f"The data as it was is saved in {result['before']}")
    counts = result["tables"]
    print(
        f"Restored: {_count(counts, 'people', 'person', 'people')}, "
        f"{_count(counts, 'face_samples', 'face photo', 'face photos')}, "
        f"{_count(counts, 'access_events', 'sign-in or sign-out', 'sign-ins and sign-outs')}, "
        f"{_count(counts, 'accounts', 'account', 'accounts')}."
    )
    if result["skipped"]:
        print(f"Skipped (unknown to this version): {', '.join(result['skipped'])}")
    print("Sign in with the accounts from the backup. Restart the server if it is running.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
