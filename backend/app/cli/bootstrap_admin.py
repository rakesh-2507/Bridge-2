"""Create the first organization administrator interactively."""

import getpass
import re
import sys

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.identity import SystemRole, User, UserSystemRole

# Serialize concurrent bootstrap attempts on PostgreSQL.
_BOOTSTRAP_LOCK_ID = 2_026_123_001
_EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _prompt_non_empty(label: str, maximum: int) -> str:
    while True:
        value = input(label).strip()
        if value and len(value) <= maximum:
            return value
        print(f"Enter a value between 1 and {maximum} characters.")


def _prompt_email() -> str:
    while True:
        email = input("Admin email: ").strip().lower()
        if len(email) <= 255 and _EMAIL_PATTERN.fullmatch(email):
            return email
        print("Enter a valid email address (maximum 255 characters).")


def _prompt_password() -> str:
    while True:
        password = getpass.getpass("Admin password (minimum 12 characters): ")
        if len(password) < 12:
            print("Password must contain at least 12 characters.")
            continue
        if len(password) > 256:
            print("Password must not exceed 256 characters.")
            continue
        confirmation = getpass.getpass("Confirm admin password: ")
        if password != confirmation:
            print("Passwords do not match. Try again.")
            continue
        return password


def create_first_admin(db: Session, full_name: str, email: str, password: str) -> User:
    """Create the first ADMIN user; refuse if an administrator already exists."""
    db.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": _BOOTSTRAP_LOCK_ID})

    admin_role = db.scalar(select(SystemRole).where(SystemRole.code == "ADMIN"))
    if admin_role is None:
        raise RuntimeError("ADMIN system role is missing. Run database migrations first.")

    existing_admin = db.scalar(
        select(User.id)
        .join(UserSystemRole, UserSystemRole.user_id == User.id)
        .where(UserSystemRole.role_id == admin_role.id)
        .limit(1)
    )
    if existing_admin is not None:
        raise RuntimeError("An ADMIN user already exists. Bootstrap is disabled.")

    existing_user = db.scalar(select(User.id).where(User.email == email))
    if existing_user is not None:
        raise RuntimeError("A user with this email already exists.")

    user = User(
        full_name=full_name,
        email=email,
        password_hash=hash_password(password),
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(UserSystemRole(user_id=user.id, role_id=admin_role.id))
    db.flush()
    return user


def main() -> int:
    print("Bridge 2.0 — First administrator setup")
    print("This creates an administrator directly in the local database.\n")
    full_name = _prompt_non_empty("Full name: ", 160)
    email = _prompt_email()
    password = _prompt_password()

    try:
        with SessionLocal.begin() as db:
            user = create_first_admin(db, full_name, email, password)
            user_id = user.id
    except RuntimeError as exc:
        print(f"Bootstrap stopped: {exc}", file=sys.stderr)
        return 1

    print("\nAdministrator created successfully.")
    print(f"User ID: {user_id}")
    print(f"Email: {email}")
    print("You can now sign in through POST /api/v1/auth/login.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
