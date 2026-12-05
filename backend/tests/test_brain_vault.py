from __future__ import annotations

from pathlib import Path

from brain_engine.vault.structure import VAULT_FOLDERS, initialize_vault, inspect_vault


def test_initialize_creates_structure(tmp_path: Path) -> None:
    vault = tmp_path / "brain"
    created = initialize_vault(vault)
    assert created
    for folder in VAULT_FOLDERS:
        assert (vault / folder).is_dir()
    readme = (vault / "00-company" / "README.md").read_text(encoding="utf-8")
    assert readme.startswith("---\n")
    assert "locked: true" in readme
    assert "Obsidian" in readme


def test_initialize_is_idempotent_and_never_overwrites(tmp_path: Path) -> None:
    vault = tmp_path / "brain"
    initialize_vault(vault)
    readme = vault / "00-company" / "README.md"
    readme.write_text("catatan manager", encoding="utf-8")
    (vault / "03-knowledge" / "piramida.md").write_text("# Piramida", encoding="utf-8")

    assert initialize_vault(vault) == []
    assert readme.read_text(encoding="utf-8") == "catatan manager"
    assert (vault / "03-knowledge" / "piramida.md").exists()


def test_inspect_counts_notes_and_ignores_hidden_folders(tmp_path: Path) -> None:
    vault = tmp_path / "brain"
    initialize_vault(vault)
    (vault / ".obsidian").mkdir()
    (vault / ".obsidian" / "workspace.md").write_text("x", encoding="utf-8")
    (vault / "07-daily" / "2026-12-05.md").write_text("# Hari ini", encoding="utf-8")

    status = inspect_vault(vault)
    assert status.healthy
    assert status.note_count == 2  # README + daily
    assert status.size_bytes > 0


def test_inspect_reports_missing_vault_and_folders(tmp_path: Path) -> None:
    missing = inspect_vault(tmp_path / "tidak-ada")
    assert not missing.exists and not missing.healthy

    vault = tmp_path / "brain"
    initialize_vault(vault)
    (vault / "_inbox" / ".gitkeep").unlink()
    (vault / "_inbox").rmdir()
    status = inspect_vault(vault)
    assert status.missing_folders == ["_inbox"]
    assert not status.healthy
