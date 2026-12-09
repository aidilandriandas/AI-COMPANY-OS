"""Enkripsi kredensial at-rest (token OAuth platform) dengan Fernet (AES-128-CBC + HMAC-SHA256).

Kunci diturunkan dari `ENCRYPTION_KEY` (.env) dengan HKDF-SHA256, sehingga nilai acak apa pun di .env
dapat dipakai. Token tidak pernah dikirim ke frontend, ditulis ke log, maupun ke Brain.
"""

from __future__ import annotations

import base64
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from backend.app.core.config import Settings
from backend.app.services.errors import ConflictError

_INFO = b"aicos:credentials:v1"


class CredentialError(ConflictError):
    pass


def _fernet(settings: Settings) -> Fernet:
    secret = settings.encryption_key.get_secret_value()
    if len(secret) < 16:
        raise CredentialError(
            "ENCRYPTION_KEY di .env kosong/terlalu pendek — kredensial platform tidak dapat disimpan aman. "
            "Jalankan scripts/tools/ensure_secrets.py lalu restart backend."
        )
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_INFO).derive(secret.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_json(settings: Settings, data: dict[str, Any]) -> str:
    return _fernet(settings).encrypt(json.dumps(data).encode("utf-8")).decode("ascii")


def decrypt_json(settings: Settings, token: str) -> dict[str, Any]:
    if not token:
        return {}
    try:
        return json.loads(_fernet(settings).decrypt(token.encode("ascii")))
    except InvalidToken as exc:
        raise CredentialError(
            "Kredensial tersimpan tidak dapat dibuka (ENCRYPTION_KEY berubah?). "
            "Hubungkan ulang akun platform."
        ) from exc


def encrypt_text(settings: Settings, value: str) -> str:
    return encrypt_json(settings, {"v": value})


def decrypt_text(settings: Settings, token: str) -> str:
    return str(decrypt_json(settings, token).get("v", ""))
