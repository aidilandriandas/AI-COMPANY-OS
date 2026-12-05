"""Membuat .env dari .env.example (bila belum ada) dan mengisi JWT_SECRET / ENCRYPTION_KEY yang kosong.

Lintas platform (Windows, Linux, macOS), hanya memakai standard library.
Nilai rahasia tidak pernah dicetak ke layar.
"""

from __future__ import annotations

import re
import secrets
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / ".env"
EXAMPLE = ROOT / ".env.example"
KEYS = ("JWT_SECRET", "ENCRYPTION_KEY")


def main() -> int:
    if not ENV.exists():
        shutil.copyfile(EXAMPLE, ENV)
        print("File .env dibuat dari .env.example")
    text = ENV.read_text(encoding="utf-8")
    changed = []
    for key in KEYS:
        pattern = re.compile(rf"^{key}=\s*$", re.MULTILINE)
        if pattern.search(text):
            text = pattern.sub(f"{key}={secrets.token_urlsafe(48)}", text, count=1)
            changed.append(key)
        elif not re.search(rf"^{key}=", text, re.MULTILINE):
            text = text.rstrip("\n") + f"\n{key}={secrets.token_urlsafe(48)}\n"
            changed.append(key)
    if changed:
        ENV.write_text(text, encoding="utf-8")
        try:
            ENV.chmod(0o600)  # hanya pemilik yang bisa membaca (Linux/macOS)
        except OSError:
            pass
        print(f"Rahasia acak dibuat di .env: {', '.join(changed)}")
    else:
        print("Rahasia di .env sudah terisi, tidak diubah.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
