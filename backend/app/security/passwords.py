"""Hashing password dengan Argon2id."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# Parameter moderat agar login tetap cepat di PC 16 GB (≈ 64 MB RAM per hash).
_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=2)
# Hash dummy untuk menyamakan waktu respons ketika username tidak ditemukan.
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing-equalization")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy(password: str) -> None:
    verify_password(_DUMMY_HASH, password)


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def validate_password_strength(
    password: str, min_length: int, *, username: str = "", email: str = ""
) -> list[str]:
    """Mengembalikan daftar masalah (kosong = password diterima)."""
    problems: list[str] = []
    if len(password) < min_length:
        problems.append(f"Password minimal {min_length} karakter.")
    if len(password) > 256:
        problems.append("Password maksimal 256 karakter.")
    classes = sum(
        [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
    )
    if classes < 3:
        problems.append("Gunakan minimal 3 dari: huruf kecil, huruf besar, angka, simbol.")
    lowered = password.lower()
    for value in (username, email.split("@")[0] if email else ""):
        if value and len(value) >= 3 and value.lower() in lowered:
            problems.append("Password tidak boleh memuat username/email.")
            break
    return problems
