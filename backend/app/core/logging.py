"""Logging terstruktur (JSON) dengan penyensoran rahasia.

- Log ke stdout dan ke file berotasi (logs/app.log, maks 5 MB x 5 file).
- Setiap rahasia yang dikenal (API key, JWT secret, encryption key) dan pola token umum
  disensor menjadi "***REDACTED***" sebelum ditulis.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Iterable
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

REDACTED = "***REDACTED***"

# Pola umum token/API key yang tidak boleh masuk log.
_GENERIC_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{16,}"),
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[=:]\s*)([^\s,;\"']+)"),
    re.compile(r"(postgres(?:ql)?(?:\+\w+)?://[^:/\s]+:)([^@\s]+)(@)"),
    re.compile(r"(redis://[^:/\s]*:)([^@\s]+)(@)"),
]


class SecretRedactor:
    def __init__(self, secrets: Iterable[str] = ()) -> None:
        self._secrets = sorted({s for s in secrets if s}, key=len, reverse=True)

    def redact(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, REDACTED)
        for pattern in _GENERIC_SECRET_PATTERNS:
            if pattern.groups >= 3:
                text = pattern.sub(lambda m: f"{m.group(1)}{REDACTED}{m.group(3)}", text)
            elif pattern.groups == 2:
                text = pattern.sub(lambda m: f"{m.group(1)}{REDACTED}", text)
            else:
                text = pattern.sub(REDACTED, text)
        return text


class RedactingFilter(logging.Filter):
    def __init__(self, redactor: SecretRedactor) -> None:
        super().__init__()
        self.redactor = redactor

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        record.msg = self.redactor.redact(message)
        record.args = None
        if record.exc_info:
            formatted = logging.Formatter().formatException(record.exc_info)
            record.exc_text = self.redactor.redact(formatted)
            record.exc_info = None
        return True


class JsonFormatter(logging.Formatter):
    _EXTRA_KEYS = ("request_id", "method", "path", "status_code", "duration_ms", "component")

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in self._EXTRA_KEYS:
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_text:
            payload["exc"] = record.exc_text
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str, log_dir: Path, secrets: Iterable[str] = ()) -> None:
    redactor = SecretRedactor(secrets)
    formatter = JsonFormatter()
    redacting_filter = RedactingFilter(redactor)

    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_aicos", False):
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level.upper())

    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(
                log_dir / "app.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
            )
        )
    except OSError as exc:  # direktori log tidak dapat ditulis: tetap log ke stdout
        sys.stderr.write(f"Tidak dapat membuat file log di {log_dir}: {exc}\n")

    for handler in handlers:
        handler.setFormatter(formatter)
        handler.addFilter(redacting_filter)
        handler._aicos = True  # type: ignore[attr-defined]
        root.addHandler(handler)

    # Uvicorn memakai handler sendiri; arahkan ke root agar ikut tersensor & berformat JSON.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True
