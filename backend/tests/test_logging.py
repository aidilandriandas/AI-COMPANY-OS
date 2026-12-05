from __future__ import annotations

import json
import logging
from pathlib import Path

from backend.app.core.logging import REDACTED, SecretRedactor, configure_logging


def test_redactor_masks_known_and_generic_secrets() -> None:
    redactor = SecretRedactor(["my-very-secret-jwt"])
    text = (
        "jwt=my-very-secret-jwt key sk-abcdefghijklmnopqrstuvwx "
        "Authorization: Bearer abcdefghijklmnop1234 api_key=hunter22 "
        "postgresql+psycopg://user:pa55word@db:5432/x redis://:redispass@host:6379/0"
    )
    out = redactor.redact(text)
    for secret in [
        "my-very-secret-jwt",
        "sk-abcdefghijklmnopqrstuvwx",
        "abcdefghijklmnop1234",
        "hunter22",
        "pa55word",
        "redispass",
    ]:
        assert secret not in out
    assert REDACTED in out
    assert "user:" in out and "@db:5432" in out


def test_log_file_never_contains_api_key(tmp_path: Path) -> None:
    secret = "sk-live-0123456789abcdefghij"
    configure_logging("INFO", tmp_path, [secret])
    logger = logging.getLogger("test.secret")
    logger.info("Memanggil provider dengan key %s", secret)
    try:
        raise ValueError(f"gagal dengan {secret}")
    except ValueError:
        logger.exception("Error provider")
    for handler in logging.getLogger().handlers:
        handler.flush()

    content = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert secret not in content
    lines = [json.loads(line) for line in content.splitlines() if line.strip()]
    assert any(REDACTED in line["msg"] for line in lines)
    assert any("exc" in line and REDACTED in line["exc"] for line in lines)
