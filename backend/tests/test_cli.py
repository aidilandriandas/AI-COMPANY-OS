"""Tes CLI: akun Manager pertama dibuat otomatis oleh setup (password acak, bukan password tetap)."""

from __future__ import annotations

import argparse
import re
import stat
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import cli
from backend.tests.conftest import login


def test_generated_password_is_random_and_strong() -> None:
    passwords = {cli.generate_password() for _ in range(50)}
    assert len(passwords) == 50
    for pw in passwords:
        assert re.fullmatch(r"[A-Za-z2-9]{5}(-[A-Za-z2-9]{5}){3}", pw)


def test_setup_manager_creates_default_account_once(
    db_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    creds = tmp_path / "manager-login.txt"
    monkeypatch.setattr(cli, "CREDENTIALS_FILE", creds)

    cli.cmd_setup_manager(argparse.Namespace(interactive=False))
    out = capsys.readouterr().out
    password = re.search(r"Password : (\S+)", out).group(1)  # type: ignore[union-attr]

    assert f"Password: {password}" in creds.read_text(encoding="utf-8")
    assert stat.S_IMODE(creds.stat().st_mode) == 0o600
    login(db_client, "admin", password)  # benar-benar bisa login sebagai Manager
    me = db_client.post("/api/v1/auth/login", json={"login": "admin", "password": password}).json()
    assert "manager" in me["user"]["roles"]

    # Dijalankan ulang: tidak membuat akun baru dan tidak menimpa file
    cli.cmd_setup_manager(argparse.Namespace(interactive=False))
    assert "dilewati" in capsys.readouterr().out
    assert f"Password: {password}" in creds.read_text(encoding="utf-8")
