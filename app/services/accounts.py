"""Admin panel accounts: one per mentor, with a role, and hashed passwords.

Passwords are hashed with scrypt (Python's standard library) and a random salt per password.
A new account or a reset gets a temporary password that must be changed at the first sign-in.
Changing a password, role or status ends the account's other sessions.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Account, AccountRole, Person, utcnow
from app.services.errors import ConflictError, ForbiddenError, InvalidInputError, NotFoundError

MIN_PASSWORD = 10
USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{1,39}$")
# Passwords the installer or old .env files used as placeholders: such an account must change it.
PLACEHOLDER_PASSWORDS = {"", "admin", "change-me"}
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def is_placeholder(password: str) -> bool:
    """A password the first admin account can get from .env that nobody chose (or a short one)."""
    return password in PLACEHOLDER_PASSWORDS or len(password) < MIN_PASSWORD


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    parts = ["scrypt", str(_SCRYPT["n"]), str(_SCRYPT["r"]), str(_SCRYPT["p"])]
    parts += [base64.b64encode(salt).decode(), base64.b64encode(digest).decode()]
    return "$".join(parts)


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt),
            dklen=len(expected),
            n=int(n),
            r=int(r),
            p=int(p),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


# Checked when the username does not exist, so a wrong username takes as long as a wrong password.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


class KEEP:
    """An update argument that was not given (unlike None, which clears it)."""


def temporary_password() -> str:
    """Easy to read out loud or type on a phone: no 0/O or 1/l/I."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3)]
    return "-".join(groups)


class AccountService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    # ---------------------------------------------------------------- reading
    def list(self) -> list[Account]:
        return list(self.db.scalars(select(Account).order_by(Account.role, Account.display_name)))

    def get(self, account_id: int) -> Account:
        account = self.db.get(Account, account_id)
        if account is None:
            raise NotFoundError("This account no longer exists.", "account_not_found")
        return account

    def count(self) -> int:
        return self.db.scalar(select(func.count(Account.id))) or 0

    # ---------------------------------------------------------------- sign-in
    def ensure_first_account(self) -> Account | None:
        """With no accounts yet, create an admin from FC_ADMIN_USERNAME / FC_ADMIN_PASSWORD."""
        if self.count():
            return None
        password = self.settings.admin_password or ""
        account = Account(
            username=self.settings.admin_username.strip().lower() or "admin",
            display_name=self.settings.admin_username.strip() or "admin",
            role=AccountRole.ADMIN,
            password_hash=hash_password(password),
            must_change_password=is_placeholder(password),
        )
        self.db.add(account)
        self.db.commit()
        return account

    def authenticate(
        self, username: str, password: str, now: datetime | None = None
    ) -> Account | None:
        account = self.db.scalar(
            select(Account).where(Account.username == username.strip().lower())
        )
        if account is None:
            verify_password(password, _DUMMY_HASH)
            return None
        if not verify_password(password, account.password_hash) or not account.is_active:
            return None
        account.last_login_at = now or utcnow()
        self.db.commit()
        return account

    def change_password(self, account: Account, current: str, new: str) -> Account:
        if not verify_password(current, account.password_hash):
            raise InvalidInputError("The current password is not right.", "wrong_password")
        self._check_new_password(new)
        if hmac.compare_digest(current.encode(), new.encode()):
            raise InvalidInputError("Choose a new password.", "same_password")
        account.password_hash = hash_password(new)
        account.must_change_password = False
        account.session_version += 1
        self.db.commit()
        return account

    @staticmethod
    def _check_new_password(password: str) -> None:
        if len(password) < MIN_PASSWORD:
            raise InvalidInputError(
                f"Use at least {MIN_PASSWORD} characters.", "weak_password", min=MIN_PASSWORD
            )

    # --------------------------------------------------------------- managing
    def create(
        self, username: str, display_name: str, role: AccountRole, person_id: int | None = None
    ) -> tuple[Account, str]:
        username = username.strip().lower()
        if not USERNAME.match(username):
            raise InvalidInputError(
                "Usernames are 2-40 lowercase letters, digits, dots, dashes or underscores.",
                "invalid_username",
            )
        if self.db.scalar(select(Account.id).where(Account.username == username)):
            raise ConflictError(
                f"The username {username} is taken.", "username_taken", username=username
            )
        password = temporary_password()
        account = Account(
            username=username,
            display_name=display_name.strip() or username,
            role=role,
            password_hash=hash_password(password),
            must_change_password=True,
            person_id=self._person(person_id),
        )
        self.db.add(account)
        self.db.commit()
        return account, password

    def _person(self, person_id: int | None) -> int | None:
        """A kiosk profile to link: it must exist."""
        if person_id is not None and self.db.get(Person, person_id) is None:
            raise NotFoundError("This person no longer exists.", "person_not_found")
        return person_id

    def update(
        self,
        account_id: int,
        actor: Account,
        display_name: str | None = None,
        role: AccountRole | None = None,
        is_active: bool | None = None,
        person_id: int | type[KEEP] | None = KEEP,
    ) -> Account:
        """Change what is given. `person_id=None` unlinks the kiosk profile."""
        account = self.get(account_id)
        if display_name is not None and display_name.strip():
            account.display_name = display_name.strip()
        if person_id is not KEEP:
            account.person_id = self._person(person_id)
        changes_access = (role is not None and role != account.role) or (
            is_active is not None and is_active != account.is_active
        )
        if changes_access:
            if account.id == actor.id:
                raise ForbiddenError(
                    "You cannot change your own role or turn yourself off.", "own_account"
                )
            demoted = role is not None and role != AccountRole.ADMIN
            if account.role == AccountRole.ADMIN and (demoted or is_active is False):
                self._keep_an_admin(account)
            if role is not None:
                account.role = role
            if is_active is not None:
                account.is_active = is_active
            account.session_version += 1
        self.db.commit()
        return account

    def reset_password(self, account_id: int) -> tuple[Account, str]:
        account = self.get(account_id)
        password = temporary_password()
        account.password_hash = hash_password(password)
        account.must_change_password = True
        account.session_version += 1
        self.db.commit()
        return account, password

    def delete(self, account_id: int, actor: Account) -> None:
        account = self.get(account_id)
        if account.id == actor.id:
            raise ForbiddenError("You cannot delete your own account.", "own_account")
        if account.role == AccountRole.ADMIN:
            self._keep_an_admin(account)
        self.db.delete(account)
        self.db.commit()

    def _keep_an_admin(self, account: Account) -> None:
        others = self.db.scalar(
            select(func.count(Account.id)).where(
                Account.role == AccountRole.ADMIN,
                Account.is_active.is_(True),
                Account.id != account.id,
            )
        )
        if not others:
            raise ForbiddenError("There must always be at least one active admin.", "last_admin")
