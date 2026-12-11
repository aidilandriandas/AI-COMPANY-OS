"""CLI administrasi.

Contoh (dari root repository):
    uv run python -m backend.app.cli create-manager --username manager --email manager@example.com
    uv run python -m backend.app.cli reset-password --username manager
    uv run python -m backend.app.cli unlock --username manager
    uv run python -m backend.app.cli list-users
    uv run python -m backend.app.cli setup-manager   (dipakai skrip setup: akun otomatis)
    uv run python -m backend.app.cli setup-manager --interactive

Password dibaca secara interaktif (tidak tampil di layar dan tidak tersimpan di riwayat shell).
Untuk otomatisasi, password dapat diberikan lewat variabel environment AICOS_PASSWORD.
"""

from __future__ import annotations

import argparse
import getpass
import os
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select

from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import User
from backend.app.security.passwords import hash_password, validate_password_strength
from backend.app.services import users as user_service
from backend.app.services.audit import record_event
from backend.app.services.auth import revoke_all_sessions


def _read_password(username: str, email: str) -> str:
    settings = get_settings()
    from_env = os.environ.get("AICOS_PASSWORD")
    if from_env:
        password = from_env
    else:
        password = getpass.getpass("Password baru: ")
        if password != getpass.getpass("Ulangi password: "):
            sys.exit("Password tidak sama.")
    problems = validate_password_strength(
        password, settings.password_min_length, username=username, email=email
    )
    if problems:
        sys.exit("Password ditolak: " + " ".join(problems))
    return password


def _find(db, username: str) -> User:  # type: ignore[no-untyped-def]
    user = db.scalar(select(User).where(func.lower(User.username) == username.lower()))
    if user is None:
        sys.exit(f"User '{username}' tidak ditemukan.")
    return user


def cmd_create_manager(args: argparse.Namespace) -> None:
    settings = get_settings()
    password = _read_password(args.username, args.email)
    with get_session_factory()() as db:
        try:
            user = user_service.create_user(
                db,
                username=args.username,
                email=args.email,
                full_name=args.full_name,
                password=password,
                role_names=["manager"],
                password_min_length=settings.password_min_length,
            )
        except user_service.UserServiceError as exc:
            sys.exit(f"Gagal: {exc}")
        db.commit()
        record_event(
            action="user.create",
            outcome="success",
            actor_type="system",
            actor_label="cli",
            resource_type="user",
            resource_id=user.id,
            details={"username": user.username, "roles": ["manager"], "via": "cli"},
        )
        print(f"Akun Manager '{user.username}' dibuat.")


def cmd_reset_password(args: argparse.Namespace) -> None:
    with get_session_factory()() as db:
        user = _find(db, args.username)
        user.password_hash = hash_password(_read_password(user.username, user.email))
        user.password_changed_at = datetime.now(UTC)
        user.failed_login_count = 0
        user.locked_until = None
        db.commit()
        revoked = revoke_all_sessions(db, user.id, "password_reset_cli")
        record_event(
            action="auth.password_reset",
            outcome="success",
            actor_type="system",
            actor_label="cli",
            resource_type="user",
            resource_id=user.id,
            details={"sessions_revoked": revoked},
        )
        print(f"Password '{user.username}' diganti. {revoked} sesi dicabut.")


def cmd_unlock(args: argparse.Namespace) -> None:
    with get_session_factory()() as db:
        user = _find(db, args.username)
        user.failed_login_count = 0
        user.locked_until = None
        db.commit()
        record_event(
            action="auth.unlock",
            outcome="success",
            actor_type="system",
            actor_label="cli",
            resource_type="user",
            resource_id=user.id,
        )
        print(f"Akun '{user.username}' dibuka kuncinya.")


DEFAULT_USERNAME = "admin"
DEFAULT_EMAIL = "admin@example.com"
#: File login awal di root repository (di-.gitignore, izin 600). Hapus setelah password diganti.
CREDENTIALS_FILE = Path(__file__).resolve().parents[2] / "manager-login.txt"


def generate_password() -> str:
    """Password acak mudah diketik: 4 blok × 5 karakter (±95 bit), tanpa huruf yang mirip (0/O, 1/l)."""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(4))


def _create_default_manager() -> None:
    password = generate_password()
    os.environ["AICOS_PASSWORD"] = password
    try:
        cmd_create_manager(
            argparse.Namespace(username=DEFAULT_USERNAME, email=DEFAULT_EMAIL, full_name="Human Manager")
        )
    finally:
        os.environ.pop("AICOS_PASSWORD", None)
    CREDENTIALS_FILE.write_text(
        "AI Company OS — login Manager awal (dibuat otomatis oleh setup)\n"
        f"Username: {DEFAULT_USERNAME}\nPassword: {password}\n\n"
        "Segera ganti password di dashboard (menu Akun > Ganti password), lalu hapus file ini.\n",
        encoding="utf-8",
    )
    try:
        CREDENTIALS_FILE.chmod(0o600)
    except OSError:  # Windows: izin POSIX tidak berlaku
        pass
    line = "=" * 60
    print(f"\n{line}\n  LOGIN MANAGER (dibuat otomatis)\n  Username : {DEFAULT_USERNAME}")
    print(f"  Password : {password}\n  Disimpan juga di: {CREDENTIALS_FILE.name}")
    print(f"  Ganti password setelah login pertama, lalu hapus file itu.\n{line}\n")


def cmd_setup_manager(args: argparse.Namespace) -> None:
    """Buat akun Manager pertama bila belum ada user sama sekali.

    Bawaan: otomatis (``admin`` + password acak, bukan password tetap). ``--interactive``: tanya data.
    """
    with get_session_factory()() as db:
        if db.scalar(select(func.count()).select_from(User)):
            print("Akun sudah ada, langkah pembuatan Manager dilewati.")
            return
    if not getattr(args, "interactive", False):
        _create_default_manager()
        return
    if not sys.stdin.isatty():
        print("Belum ada akun Manager. Buat dengan perintah create-manager (lihat dokumentasi).")
        return
    print("Belum ada akun. Buat akun Human Manager pertama:")
    username = input("  Username: ").strip()
    email = input("  Email: ").strip()
    full_name = input("  Nama lengkap (opsional): ").strip()
    cmd_create_manager(argparse.Namespace(username=username, email=email, full_name=full_name))


def cmd_list_users(_: argparse.Namespace) -> None:
    with get_session_factory()() as db:
        users = list(db.scalars(select(User).order_by(User.created_at)))
        if not users:
            print("Belum ada user. Buat dengan: create-manager")
        for u in users:
            state = "aktif" if u.is_active else "nonaktif"
            print(f"{u.username:<20} {u.email:<32} {','.join(u.role_names):<20} {state}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="aicos", description="Administrasi AI Company OS")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("create-manager", help="Buat akun Human Manager")
    p.add_argument("--username", required=True)
    p.add_argument("--email", required=True)
    p.add_argument("--full-name", default="")
    p.set_defaults(func=cmd_create_manager)

    p = sub.add_parser("reset-password", help="Ganti password user & cabut semua sesinya")
    p.add_argument("--username", required=True)
    p.set_defaults(func=cmd_reset_password)

    p = sub.add_parser("unlock", help="Buka akun yang terkunci karena salah password")
    p.add_argument("--username", required=True)
    p.set_defaults(func=cmd_unlock)

    p = sub.add_parser("setup-manager", help="Buat Manager pertama bila belum ada user (otomatis)")
    p.add_argument("--interactive", action="store_true", help="Tanya username/email/password")
    p.set_defaults(func=cmd_setup_manager)

    p = sub.add_parser("list-users", help="Tampilkan semua user")
    p.set_defaults(func=cmd_list_users)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
