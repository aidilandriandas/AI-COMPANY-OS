"""Secret scanner Brain.

Rahasia (API key, token, password, private key) DILARANG masuk ke Brain. Setiap penulisan
lewat aplikasi dipindai dulu; bila ada temuan, penulisan ditolak. Temuan hanya berisi jenis
dan nomor baris — nilai rahasianya tidak pernah dikembalikan atau dicatat.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class SecretFinding:
    kind: str
    line: int

    def as_dict(self) -> dict[str, object]:
        return {"kind": self.kind, "line": self.line}


# (jenis, pola). Pola dibuat spesifik agar teks biasa tidak salah terdeteksi.
_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")),
    ("anthropic_api_key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,}")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("gitlab_token", re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("google_oauth_secret", re.compile(r"\bGOCSPX-[A-Za-z0-9_\-]{20,}")),
    ("slack_token", re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{10,}")),
    ("stripe_key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{20,}")),
    ("huggingface_token", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),
    ("telegram_bot_token", re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_\-]{33}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_\-\.=]{24,}")),
    (
        "credential_in_url",
        re.compile(r"(?i)\b[a-z][a-z0-9+\-.]*://[^\s/:@]+:[^\s/@]{3,}@[^\s]+"),
    ),
    (
        "assigned_secret",
        re.compile(
            r"(?i)\b[A-Za-z0-9_\-]*(?:api[_\-]?key|secret|token|passw(?:or)?d|pwd|client[_\-]?secret|access[_\-]?key)"
            r"[A-Za-z0-9_\-]*\s*[:=]\s*[\"']?(?P<value>[^\s\"'`,;]{8,})"
        ),
    ),
)

# Nilai yang jelas placeholder, bukan rahasia asli
_PLACEHOLDER_RE = re.compile(
    r"(?i)^(?:x{3,}|\*{3,}|\.{3,}|<[^>]+>|\$\{[^}]+\}|\{\{[^}]+\}\}|your[_\-]|changeme|placeholder|example|redacted|dummy|"
    r"\*\*\*redacted\*\*\*|none|null|true|false|-+)"
)


def _is_placeholder(value: str) -> bool:
    return bool(_PLACEHOLDER_RE.match(value.strip()))


def scan_text(text: str, known_secrets: Iterable[str] = ()) -> list[SecretFinding]:
    """Memindai teks. `known_secrets` = nilai rahasia aplikasi saat ini (mis. AI_API_KEY)."""
    findings: list[SecretFinding] = []
    seen: set[tuple[str, int]] = set()
    secrets = [s for s in known_secrets if s and len(s) >= 8]
    for number, line in enumerate(text.splitlines(), start=1):
        for secret in secrets:
            if secret in line and ("known_secret", number) not in seen:
                seen.add(("known_secret", number))
                findings.append(SecretFinding("known_secret", number))
        for kind, pattern in _PATTERNS:
            for match in pattern.finditer(line):
                if kind == "assigned_secret" and _is_placeholder(match.group("value")):
                    continue
                if (kind, number) in seen:
                    continue
                seen.add((kind, number))
                findings.append(SecretFinding(kind, number))
    return findings
