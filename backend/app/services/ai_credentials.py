"""Kredensial provider AI yang diisi Manager dari Settings (alternatif `.env`).

- API key disimpan TERENKRIPSI (Fernet, kunci dari `ENCRYPTION_KEY`) di `system_settings`, hanya di backend.
  API tidak pernah mengembalikan key: dashboard hanya melihat "tersimpan" + 4 karakter terakhir.
- Nilai dari Settings mengalahkan `.env`; menghapusnya dari Settings membuat `.env` berlaku lagi.
- Harga Gemini per model juga bisa diisi di sini (digabung dengan `GEMINI_PRICES`, Settings menang).
- Hasil "Test & deteksi model" (daftar model, bukan rahasia) disimpan untuk pilihan di form karyawan.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import SystemSetting
from backend.app.security.crypto import decrypt_json, encrypt_json
from backend.app.services.audit import RequestContext, record_event
from backend.app.services.errors import ValidationFailed
from backend.app.services.policy import PolicyActor

STORE_KEY = "ai_provider_credentials"
KEY_PROVIDERS = ("anthropic", "gemini")
PROVIDERS = ("anthropic", "gemini", "ollama")
_CACHE_TTL_SECONDS = 10.0


@dataclass(frozen=True)
class Overrides:
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    gemini_prices: dict[str, tuple[float, float]] = field(default_factory=dict)
    ollama_base_url: str = ""


EMPTY = Overrides()

_cache_lock = threading.Lock()
_cache: tuple[float, Overrides] | None = None


def invalidate_cache() -> None:
    global _cache
    with _cache_lock:
        _cache = None


def _row_value(db: Session) -> dict[str, Any]:
    row = db.get(SystemSetting, STORE_KEY)
    return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


def _secrets(settings: Settings, value: dict[str, Any]) -> dict[str, str]:
    token = value.get("secret") or ""
    return {k: str(v) for k, v in decrypt_json(settings, token).items()} if token else {}


def _prices(value: dict[str, Any]) -> dict[str, tuple[float, float]]:
    raw = value.get("gemini_prices") or {}
    return {str(m): (float(p[0]), float(p[1])) for m, p in raw.items()}


def read_overrides(db: Session, settings: Settings) -> Overrides:
    value = _row_value(db)
    if not value:
        return EMPTY
    secrets = _secrets(settings, value)
    return Overrides(
        anthropic_api_key=secrets.get("anthropic_api_key", ""),
        gemini_api_key=secrets.get("gemini_api_key", ""),
        gemini_prices=_prices(value),
        ollama_base_url=str(value.get("ollama_base_url") or ""),
    )


def load_overrides(settings: Settings) -> Overrides:
    """Dipakai saat membuat chat model (API & worker). Cache singkat; database mati → `.env` saja."""
    global _cache
    now = time.monotonic()
    with _cache_lock:
        if _cache is not None and now - _cache[0] < _CACHE_TTL_SECONDS:
            return _cache[1]
    try:
        from backend.app.database.session import get_session_factory

        with get_session_factory()() as db:
            overrides = read_overrides(db, settings)
    except Exception:  # noqa: BLE001 — tanpa database/kunci rusak: tetap jalan dengan nilai .env
        overrides = EMPTY
    with _cache_lock:
        _cache = (now, overrides)
    return overrides


def _hint(key: str) -> str:
    return f"…{key[-4:]}" if len(key) >= 12 else "…"


def view(db: Session, settings: Settings) -> dict[str, Any]:
    """Status untuk dashboard. TIDAK PERNAH berisi key."""
    value = _row_value(db)
    secrets = _secrets(settings, value) if value else {}
    env_keys = {"anthropic": settings.effective_anthropic_key, "gemini": settings.effective_gemini_key}
    out: dict[str, Any] = {}
    for provider in PROVIDERS:
        item: dict[str, Any] = {"models": (value.get("models") or {}).get(provider, [])}
        item["tested_at"] = (value.get("tested_at") or {}).get(provider)
        if provider in KEY_PROVIDERS:
            ui_key = secrets.get(f"{provider}_api_key", "")
            source = "settings" if ui_key else ("env" if env_keys[provider] else None)
            item.update(
                has_key=bool(source),
                key_source=source,
                key_hint=_hint(ui_key or env_keys[provider]) if source else None,
            )
        if provider == "gemini":
            env_prices = {m: list(p) for m, p in settings.gemini_prices.items()}
            item["prices"] = {**env_prices, **{m: list(p) for m, p in _prices(value).items()}}
            item["prices_from_settings"] = sorted(_prices(value))
        if provider == "ollama":
            item["base_url"] = str(value.get("ollama_base_url") or "") or settings.ollama_base_url
            item["base_url_source"] = "settings" if value.get("ollama_base_url") else "env"
        out[provider] = item
    return out


def _validate_key(provider: str, key: str) -> str:
    key = key.strip()
    if len(key) < 12 or len(key) > 512 or any(c.isspace() for c in key):
        raise ValidationFailed(f"API key {provider} tidak valid (12–512 karakter, tanpa spasi).")
    return key


def _validate_prices(prices: dict[str, Any]) -> dict[str, list[float]]:
    clean: dict[str, list[float]] = {}
    for model, pair in prices.items():
        name = str(model).strip()
        if not name or len(name) > 128:
            raise ValidationFailed("Nama model harga tidak valid.")
        try:
            price_in, price_out = (float(pair[0]), float(pair[1]))
        except (TypeError, ValueError, IndexError):
            raise ValidationFailed(f"Harga model '{name}' harus [input, output].") from None
        if price_in < 0 or price_out < 0 or price_in > 10_000 or price_out > 10_000:
            raise ValidationFailed(
                f"Harga model '{name}' di luar batas wajar (0–10000 USD per 1 juta token)."
            )
        clean[name] = [price_in, price_out]
    return clean


def update(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    provider: str,
    *,
    api_key: str | None = None,
    clear_key: bool = False,
    gemini_prices: dict[str, Any] | None = None,
    ollama_base_url: str | None = None,
    context: RequestContext | None = None,
) -> dict[str, Any]:
    if provider not in PROVIDERS:
        raise ValidationFailed(f"Provider '{provider}' tidak dikenal. Pilihan: {', '.join(PROVIDERS)}.")
    value = _row_value(db)
    secrets = _secrets(settings, value) if value else {}
    changed: list[str] = []
    if provider in KEY_PROVIDERS:
        if clear_key:
            secrets.pop(f"{provider}_api_key", None)
            changed.append("api_key_removed")
        elif api_key:
            secrets[f"{provider}_api_key"] = _validate_key(provider, api_key)
            changed.append("api_key_set")
    if provider == "gemini" and gemini_prices is not None:
        value["gemini_prices"] = _validate_prices(gemini_prices)
        changed.append("prices")
    if provider == "ollama" and ollama_base_url is not None:
        url = ollama_base_url.strip()
        if url and not url.startswith(("http://", "https://")):
            raise ValidationFailed("URL Ollama harus diawali http:// atau https://.")
        value["ollama_base_url"] = url
        changed.append("base_url")
    if not changed:
        raise ValidationFailed("Tidak ada perubahan.")
    value["secret"] = encrypt_json(settings, secrets) if secrets else ""
    row = db.get(SystemSetting, STORE_KEY)
    if row is None:
        db.add(SystemSetting(key=STORE_KEY, value=value, updated_by=actor.user_id))
    else:
        row.value = value
        row.updated_by = actor.user_id
    db.commit()
    invalidate_cache()
    record_event(
        action="settings.ai_provider",
        outcome="success",
        actor_type=actor.audit_type,
        actor_id=actor.user_id,
        actor_label=actor.label,
        resource_type="ai_provider",
        resource_id=provider,
        details={"changes": changed},  # tanpa key
        context=context,
    )
    return view(db, settings)


def save_detected_models(db: Session, provider: str, models: list[dict[str, Any]]) -> None:
    value = _row_value(db)
    value.setdefault("models", {})[provider] = models
    value.setdefault("tested_at", {})[provider] = datetime.now(UTC).isoformat()
    row = db.get(SystemSetting, STORE_KEY)
    if row is None:
        db.add(SystemSetting(key=STORE_KEY, value=value))
    else:
        row.value = value
    db.commit()
