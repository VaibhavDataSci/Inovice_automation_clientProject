"""One-time CLI utility to create the initial administrator account securely.

Usage:
    # Interactive prompts (recommended):
    .venv/bin/python -m backend.app.cli.create_admin

    # Or via environment variables (local SQLite or Catalyst Data Store with CATALYST_AUTH):
    INITIAL_ADMIN_EMAIL="admin@company.com" \\
    INITIAL_ADMIN_NAME="Primary Admin" \\
    INITIAL_ADMIN_PASSWORD="..." \\
    .venv/bin/python -m backend.app.cli.create_admin
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from backend.app.database import Base, IS_SQLITE, SessionLocal, engine, migrate_auth_schema, open_db_session
from backend.app.services.auth_service import (
    InitialAdminExistsError,
    ValidationAuthError,
    create_initial_admin,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Bootstrap the sole initial ADMIN user for Invoice to Excel Automation."
    )
    parser.add_argument("--email", help="Administrator email (or set INITIAL_ADMIN_EMAIL env var)")
    parser.add_argument("--name", help="Administrator full name (or set INITIAL_ADMIN_NAME env var)")
    args = parser.parse_args(argv)

    email = (args.email or os.environ.get("INITIAL_ADMIN_EMAIL") or "").strip()
    full_name = (args.name or os.environ.get("INITIAL_ADMIN_NAME") or "").strip()
    password = os.environ.get("INITIAL_ADMIN_PASSWORD")

    if not email:
        if not sys.stdin.isatty():
            print("Error: --email or INITIAL_ADMIN_EMAIL is required in non-interactive mode.", file=sys.stderr)
            return 1
        email = input("Administrator Email: ").strip()

    if not full_name:
        if sys.stdin.isatty():
            full_name = input("Administrator Full Name [Company Administrator]: ").strip() or "Company Administrator"
        else:
            full_name = "Company Administrator"

    if not password:
        if not sys.stdin.isatty():
            print("Error: INITIAL_ADMIN_PASSWORD is required in non-interactive mode.", file=sys.stderr)
            return 1
        password = getpass.getpass("Administrator Password (min 8 chars): ")
        confirm = getpass.getpass("Confirm Password: ")
        if password != confirm:
            print("Error: Passwords do not match.", file=sys.stderr)
            return 1

    import backend.app.models  # noqa: F401
    if IS_SQLITE and engine is not None:
        Base.metadata.create_all(bind=engine)
        migrate_auth_schema(engine)

    db = SessionLocal() if (IS_SQLITE and SessionLocal is not None) else open_db_session()
    try:
        user = create_initial_admin(
            db,
            email=email,
            full_name=full_name,
            password=password,
        )
        print(f"Initial administrator created successfully: {user.email} (id={user.id})")
        return 0
    except InitialAdminExistsError as exc:
        print(f"Aborted: {exc}", file=sys.stderr)
        return 2
    except ValidationAuthError as exc:
        print(f"Validation error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
