"""Memastikan rahasia tidak pernah berada di kode/konfigurasi frontend."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "apps" / "web"
SECRET_WORDS = re.compile(r"(?i)(secret|api[_-]?key|token|password|encryption)")


def test_env_example_has_no_secret_vite_variables() -> None:
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        name = line.split("=", 1)[0].strip()
        if name.startswith("VITE_"):
            assert not SECRET_WORDS.search(name), f"Variabel frontend tidak boleh berisi rahasia: {name}"


def test_frontend_source_does_not_reference_secret_env() -> None:
    offenders = []
    for path in (WEB / "src").rglob("*.ts*"):
        for match in re.finditer(r"VITE_[A-Z0-9_]+", path.read_text(encoding="utf-8")):
            if SECRET_WORDS.search(match.group(0)):
                offenders.append(f"{path.name}: {match.group(0)}")
    assert offenders == []


def test_frontend_build_has_no_backend_secret_names() -> None:
    dist = WEB / "dist"
    if not dist.exists():
        return  # build belum dibuat; diperiksa lagi setelah `npm run build`
    for path in dist.rglob("*.js"):
        text = path.read_text(encoding="utf-8")
        for name in ("AI_API_KEY", "JWT_SECRET", "ENCRYPTION_KEY", "DATABASE_URL"):
            assert name not in text, f"{name} ditemukan di bundle frontend {path.name}"
