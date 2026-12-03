"""Manage admin-panel accounts from the server's own terminal.

For the day nobody can sign in: everyone forgot their password, or the only admin left the team.
Day-to-day, admins manage accounts in the admin panel (Accounts). Run this on the server, from the
project folder, with the same settings (.env) the server uses; it can run while the server is up.

Usage:
  python scripts/accounts.py list
  python scripts/accounts.py reset USERNAME
  python scripts/accounts.py create USERNAME [--name "Display name"] [--role admin|mentor|viewer]

`reset` and `create` print a temporary password, which must be changed at the next sign-in.
On Windows use .venv\\Scripts\\python.exe; elsewhere .venv/bin/python.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select

from app.config import get_settings
from app.database import create_db_engine, create_session_factory, upgrade_schema
from app.models import Account, AccountRole
from app.services.accounts import AccountService
from app.services.errors import ServiceError


def _state(account: Account) -> str:
    if not account.is_active:
        return "off"
    return "temporary password" if account.must_change_password else "active"


def _show_password(account: Account, password: str) -> None:
    print(f"\n  {account.display_name} ({account.username}, {account.role.value})")
    print(f"  Temporary password: {password}")
    print("  They choose their own password when they next sign in.\n")


def _list(service: AccountService) -> int:
    zone = ZoneInfo(service.settings.timezone)
    for a in service.list():
        seen = "never"
        if stamp := a.last_login_at:
            stamp = stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)  # SQLite keeps UTC
            seen = stamp.astimezone(zone).strftime("%Y-%m-%d %H:%M")
        print(f"  {a.username:<24} {a.role.value:<7} {_state(a):<19} {seen:<17} {a.display_name}")
    return 0


def _reset(service: AccountService, username: str) -> int:
    name = username.strip().lower()
    account = service.db.scalar(select(Account).where(Account.username == name))
    if account is None:
        print(f"No account named {username}. Run `list` to see them.", file=sys.stderr)
        return 1
    account, password = service.reset_password(account.id)
    if not account.is_active:
        account.is_active = True
        service.db.commit()
        print("  The account was turned off; it is on again.")
    _show_password(account, password)
    return 0


def _create(service: AccountService, username: str, name: str, role: str) -> int:
    account, password = service.create(username, name or username, AccountRole(role))
    _show_password(account, password)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="show every account")
    reset = sub.add_parser("reset", help="give an account a new temporary password")
    reset.add_argument("username")
    create = sub.add_parser("create", help="add an account (admin unless --role says otherwise)")
    create.add_argument("username")
    create.add_argument("--name", default="")
    create.add_argument("--role", choices=[r.value for r in AccountRole], default="admin")
    args = parser.parse_args(argv)

    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    upgrade_schema(engine)
    try:
        with create_session_factory(engine)() as db:
            service = AccountService(db, settings)
            service.ensure_first_account()
            if args.command == "list":
                return _list(service)
            if args.command == "reset":
                return _reset(service, args.username)
            return _create(service, args.username, args.name, args.role)
    except ServiceError as exc:
        print(exc.message, file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
