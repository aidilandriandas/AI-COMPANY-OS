"""Kode sumber tidak boleh ikut ter-ignore oleh pola .gitignore yang ditujukan untuk data lokal."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from backend.app.core.config import PROJECT_ROOT

SOURCE_PATHS = [
    "backend/app/services/brain/service.py",
    "backend/app/models/brain.py",
    "brain_engine/vault/notes.py",
    "apps/web/src/components/brain/Markdown.tsx",
    "apps/web/src/pages/BrainPage.tsx",
]
LOCAL_DATA_PATHS = ["brain/00-company/README.md", "logs/app.log", ".env", "storage/videos/a.mp4"]


def _ignored(paths: list[str]) -> set[str]:
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", *paths],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return set(result.stdout.split())


@pytest.mark.skipif(
    shutil.which("git") is None or not (PROJECT_ROOT / ".git").exists(), reason="bukan repository git"
)
def test_gitignore_keeps_source_and_ignores_local_data() -> None:
    assert _ignored(SOURCE_PATHS) == set()
    assert _ignored(LOCAL_DATA_PATHS) == set(LOCAL_DATA_PATHS)
