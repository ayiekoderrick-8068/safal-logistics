r"""Management commands.

    uv run python -m app.cli create-admin --username derrick \
        --email you@example.com --name "Your Name"
    uv run python -m app.cli load-sample
    uv run python -m app.cli clear-sample --yes
    uv run python -m app.cli load-maintenance-sample
    uv run python -m app.cli clear-maintenance-sample --yes

    uv run python -m app.cli set-password --username derrick

create-admin reads the password from LOGITRACK_ADMIN_PASSWORD or prompts for it.
set-password reads it from LOGITRACK_NEW_PASSWORD or prompts twice (no echo).
"""

import argparse
import getpass
import os
import sys
from datetime import UTC, datetime

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, or_, select

from .audit import record_event
from .db import SessionLocal
from .deps import revoke_sessions
from .models import Role, User, UserStatus
from .sample_data import clear_sample_data, load_sample_data
from .security import hash_password, validate_password


def create_admin(args: argparse.Namespace) -> int:
    try:
        email = validate_email(args.email, check_deliverability=False).normalized
    except EmailNotValidError as exc:
        print(f"Invalid email: {exc}", file=sys.stderr)
        return 2
    password = os.environ.get("LOGITRACK_ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    if error := validate_password(password):
        print(error, file=sys.stderr)
        return 2
    with SessionLocal() as db:
        exists = db.scalar(
            select(User).where(
                or_(
                    func.lower(User.username) == args.username.lower(),
                    func.lower(User.email) == email.lower(),
                )
            )
        )
        if exists:
            print("A user with that username or email already exists.", file=sys.stderr)
            return 1
        user = User(
            username=args.username,
            email=email,
            full_name=args.name,
            password_hash=hash_password(password),
            role=Role.ADMIN,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        db.flush()
        record_event(
            db,
            action="user.created",
            entity_type="user",
            entity_id=user.id,
            summary=f"Administrator {user.username} created via CLI",
        )
        db.commit()
        print(f"Created administrator '{user.username}' (id {user.id}).")
    return 0


def load_sample(_: argparse.Namespace) -> int:
    with SessionLocal() as db:
        try:
            counts = load_sample_data(db)
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            return 1
    print(f"Sample data loaded (clearly flagged in the UI): {counts}")
    return 0


def clear_sample(args: argparse.Namespace) -> int:
    if not args.yes:
        print("Pass --yes to confirm deleting the sample dataset.", file=sys.stderr)
        return 2
    with SessionLocal() as db:
        try:
            clear_sample_data(db)
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            return 1
    print("Sample data removed.")
    return 0


def simulate_positions_cmd(_: argparse.Namespace) -> int:
    from .services.simulation import simulate_positions

    with SessionLocal() as db:
        try:
            added = simulate_positions(db)
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            return 1
    print(f"Stored {added} SIMULATED positions (labelled as simulated in the UI).")
    return 0


def load_maintenance_sample_cmd(_: argparse.Namespace) -> int:
    from .maintenance_sample import load_maintenance_sample

    with SessionLocal() as db:
        try:
            counts = load_maintenance_sample(db)
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            return 1
    print(f"Maintenance sample data loaded (clearly flagged in the UI): {counts}")
    return 0


def clear_maintenance_sample_cmd(args: argparse.Namespace) -> int:
    from .maintenance_sample import clear_maintenance_sample

    if not args.yes:
        print("Pass --yes to confirm deleting the maintenance sample dataset.", file=sys.stderr)
        return 2
    with SessionLocal() as db:
        try:
            clear_maintenance_sample(db)
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            return 1
    print("Maintenance sample data removed.")
    return 0


def reset_e2e(args: argparse.Namespace) -> int:
    from .e2e_db import reset_e2e_database

    if not args.yes:
        print("Pass --yes to confirm rebuilding the e2e database.", file=sys.stderr)
        return 2
    try:
        name = reset_e2e_database()
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"E2E database '{name}' rebuilt.")
    return 0


def refresh_alerts_cmd(_: argparse.Namespace) -> int:
    from .services.alerts import refresh_alerts
    from .services.notifications import deliver_pending

    with SessionLocal() as db:
        stats = refresh_alerts(db, force=True)
        stats.update(deliver_pending(db))
    print(f"Alerts refreshed: {stats}")
    return 0


def unlock_login(args: argparse.Namespace) -> int:
    from .services.throttle import unlock

    if not args.username and not args.ip:
        print("Give --username and/or --ip.", file=sys.stderr)
        return 2
    with SessionLocal() as db:
        n = unlock(db, identifier=args.username, ip=args.ip)
        record_event(
            db,
            action="auth.unlocked",
            entity_type="user",
            summary="Sign-in lock cleared via CLI",
            changes={"ip": args.ip},
        )
        db.commit()
    print(f"Cleared {n} sign-in counter(s).")
    return 0


def _read_new_password() -> str | None:
    """New password from LOGITRACK_NEW_PASSWORD, or typed twice without echo."""
    if env := os.environ.get("LOGITRACK_NEW_PASSWORD"):
        return env
    first = getpass.getpass("New password: ")
    if getpass.getpass("Repeat new password: ") != first:
        print("Passwords do not match.", file=sys.stderr)
        return None
    return first


def set_password(args: argparse.Namespace) -> int:
    from .services.throttle import unlock

    with SessionLocal() as db:
        ident = args.username.lower()
        user = db.scalar(
            select(User).where(
                or_(func.lower(User.username) == ident, func.lower(User.email) == ident)
            )
        )
        if user is None:
            print("No user with that username or email.", file=sys.stderr)
            return 1
        password = _read_new_password()
        if password is None:
            return 2
        if error := validate_password(password):
            print(error, file=sys.stderr)
            return 2
        user.password_hash = hash_password(password)
        user.password_changed_at = datetime.now(UTC)
        user.must_change_password = False
        revoke_sessions(user)  # anyone holding the old password's sessions is signed out
        record_event(
            db,
            action="user.password_reset",
            entity_type="user",
            entity_id=user.id,
            summary=f"Password for {user.username} reset via CLI",
        )
        db.commit()
        # A forgotten password often follows failed attempts: clear this account's lockout
        # (sign-in counters are keyed by whatever was typed, so clear username and email).
        for typed in {user.username, user.email}:
            unlock(db, identifier=typed)
    print(f"Password updated for '{user.username}'. Existing sessions have been signed out.")
    return 0


def generate_push_keys(_: argparse.Namespace) -> int:
    from .services.notifications import generate_vapid_keys

    public, private = generate_vapid_keys()
    print("Add these to .env and keep the private key secret:")
    print(f"LOGITRACK_VAPID_PUBLIC_KEY={public}")
    print(f"LOGITRACK_VAPID_PRIVATE_KEY={private}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="LogiTrack management")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("create-admin", help="Create an active administrator account")
    p.add_argument("--username", required=True)
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    p.set_defaults(func=create_admin)

    sub.add_parser("load-sample", help="Load the labelled sample dataset").set_defaults(
        func=load_sample
    )

    sub.add_parser(
        "simulate-positions", help="Refresh SIMULATED vehicle positions (sample data only)"
    ).set_defaults(func=simulate_positions_cmd)

    p = sub.add_parser("clear-sample", help="Delete the sample dataset")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=clear_sample)

    sub.add_parser(
        "load-maintenance-sample", help="Load the labelled maintenance sample dataset"
    ).set_defaults(func=load_maintenance_sample_cmd)

    p = sub.add_parser("clear-maintenance-sample", help="Delete the maintenance sample dataset")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=clear_maintenance_sample_cmd)

    sub.add_parser("refresh-alerts", help="Re-evaluate operational alerts (for cron)").set_defaults(
        func=refresh_alerts_cmd
    )

    sub.add_parser("generate-push-keys", help="Print new Web Push (VAPID) keys").set_defaults(
        func=generate_push_keys
    )

    p = sub.add_parser("unlock-login", help="Clear a sign-in lockout (account and/or IP)")
    p.add_argument("--username", help="Username or email that is locked out")
    p.add_argument("--ip", help="Client IP address that is locked out")
    p.set_defaults(func=unlock_login)

    p = sub.add_parser("set-password", help="Set a new password for an existing user")
    p.add_argument("--username", required=True, help="Username or email")
    p.set_defaults(func=set_password)

    p = sub.add_parser("reset-e2e", help="Rebuild the disposable *_e2e test database")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=reset_e2e)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
