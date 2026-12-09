"""Versi Git untuk vault Brain (repository terpisah dari repository kode).

Memakai perintah `git` sistem (Git for Windows / git di Linux). Bila git tidak terpasang,
versioning dinonaktifkan dan dilaporkan di Brain Health — aplikasi tetap berjalan.
Hook git dan penandatanganan commit dimatikan agar commit otomatis tidak menjalankan kode luar.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
_SEP = "\x1f"
#: Percobaan ulang saat `index.lock` dipegang proses Git lain (API dan worker menulis vault yang sama)
LOCK_RETRIES = 5
LOCK_RETRY_SECONDS = 0.2
_GITIGNORE = """# Dibuat oleh AI Company OS — file lokal Obsidian & sementara
.obsidian/workspace*.json
.obsidian/cache
.trash/
.write-probe-*
*.tmp
"""


class VaultGitError(RuntimeError):
    pass


@dataclass(frozen=True)
class CommitInfo:
    commit: str
    short: str
    author: str
    date: str
    message: str


def git_available() -> bool:
    return shutil.which("git") is not None


def is_valid_commit(value: str) -> bool:
    return bool(_COMMIT_RE.match(value or ""))


class VaultGit:
    def __init__(self, vault: Path) -> None:
        self.vault = vault.resolve()

    # ------------------------------------------------------------------ util
    def _run(
        self, *args: str, check: bool = True, env_author: tuple[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        import os

        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8"}
        if env_author:
            name, email = env_author
            env.update(
                GIT_AUTHOR_NAME=name,
                GIT_AUTHOR_EMAIL=email,
                GIT_COMMITTER_NAME=name,
                GIT_COMMITTER_EMAIL=email,
            )
        cmd = [
            "git",
            "-c",
            f"safe.directory={self.vault.as_posix()}",
            "-c",
            "core.hooksPath=.git/aicos-no-hooks",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.quotepath=false",
            "-c",
            "core.autocrlf=false",
            *args,
        ]
        # API dan worker adalah proses terpisah yang sama-sama menulis vault: bila Git proses lain sedang
        # memegang `index.lock`, tunggu sebentar lalu coba lagi (bukan menghapus lock milik proses lain).
        for attempt in range(LOCK_RETRIES + 1):
            result = subprocess.run(  # noqa: S603 — argumen bukan dari shell
                cmd,
                cwd=self.vault,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=30,
                check=False,
            )
            if result.returncode == 0 or "index.lock" not in result.stderr or attempt == LOCK_RETRIES:
                break
            time.sleep(LOCK_RETRY_SECONDS * (attempt + 1))
        if check and result.returncode != 0:
            raise VaultGitError(result.stderr.strip() or f"git {args[0]} gagal")
        return result

    @property
    def initialized(self) -> bool:
        return (self.vault / ".git").is_dir()

    # ------------------------------------------------------------------ setup
    def init(self) -> bool:
        """Membuat repository vault bila belum ada + commit awal. True bila baru dibuat."""
        if self.initialized:
            return False
        self._run("init", "-q")
        self._run("symbolic-ref", "HEAD", "refs/heads/main")
        self._run("config", "user.name", "AI Company OS")
        self._run("config", "user.email", "brain@aicos.local")
        gitignore = self.vault / ".gitignore"
        if not gitignore.exists():
            gitignore.write_text(_GITIGNORE, encoding="utf-8")
        self.commit_all("brain: inisialisasi vault", ("AI Company OS", "brain@aicos.local"))
        return True

    # ------------------------------------------------------------------ write
    def commit_paths(self, paths: list[str], message: str, author: tuple[str, str]) -> str | None:
        """Commit perubahan pada path tertentu (termasuk penghapusan). None bila tidak ada perubahan."""
        if not paths:
            return None
        self._run("add", "-A", "--", *paths)
        return self._commit(message, author, paths)

    def commit_all(self, message: str, author: tuple[str, str]) -> str | None:
        self._run("add", "-A")
        return self._commit(message, author, None)

    def _commit(self, message: str, author: tuple[str, str], paths: list[str] | None) -> str | None:
        diff_args = ["diff", "--cached", "--quiet"]
        if paths:
            diff_args += ["--", *paths]
        has_head = self._run("rev-parse", "--verify", "-q", "HEAD", check=False).returncode == 0
        if has_head and self._run(*diff_args, check=False).returncode == 0:
            return None
        args = ["commit", "-q", "--no-verify", "-m", message[:500]]
        if not has_head:
            args.append("--allow-empty")
        if paths:
            args += ["--", *paths]
        self._run(*args, env_author=author)
        return self._run("rev-parse", "HEAD").stdout.strip()

    # ------------------------------------------------------------------ read
    def history(self, path: str, limit: int = 50) -> list[CommitInfo]:
        if not self.initialized:
            return []
        result = self._run(
            "log",
            f"-n{max(1, min(limit, 500))}",
            "--follow",
            f"--format=%H{_SEP}%h{_SEP}%an{_SEP}%aI{_SEP}%s",
            "--",
            path,
            check=False,
        )
        if result.returncode != 0:
            return []
        items: list[CommitInfo] = []
        for line in result.stdout.splitlines():
            parts = line.split(_SEP)
            if len(parts) == 5:
                items.append(CommitInfo(*parts))
        return items

    def show_file(self, commit: str, path: str) -> str | None:
        if not is_valid_commit(commit):
            raise VaultGitError("ID versi tidak valid.")
        result = self._run("show", f"{commit}:{path}", check=False)
        return result.stdout if result.returncode == 0 else None

    def diff_of_commit(self, commit: str, path: str) -> str:
        if not is_valid_commit(commit):
            raise VaultGitError("ID versi tidak valid.")
        result = self._run(
            "show", "--format=", "--no-color", "--no-ext-diff", commit, "--", path, check=False
        )
        return result.stdout

    def log_all(self, limit: int = 100, since: str | None = None) -> list[tuple[CommitInfo, list[str]]]:
        """Riwayat seluruh vault (Timeline): commit terbaru dulu, beserta file yang berubah."""
        if not self.initialized:
            return []
        args = ["log", f"-n{max(1, min(limit, 1000))}", "--name-only",
                f"--format={_SEP}%H{_SEP}%h{_SEP}%an{_SEP}%aI{_SEP}%s"]
        if since:
            args.append(f"--since={since}")
        result = self._run(*args, check=False)
        if result.returncode != 0:
            return []
        items: list[tuple[CommitInfo, list[str]]] = []
        for block in result.stdout.split("\n" + _SEP)[0:]:
            block = block.lstrip(_SEP).strip("\n")
            if not block:
                continue
            head, *files = block.split("\n")
            parts = head.split(_SEP)
            if len(parts) == 5:
                items.append((CommitInfo(*parts), [f for f in files if f.strip()]))
        return items

    def last_commit(self) -> CommitInfo | None:
        if not self.initialized:
            return None
        result = self._run("log", "-n1", f"--format=%H{_SEP}%h{_SEP}%an{_SEP}%aI{_SEP}%s", check=False)
        parts = result.stdout.strip().split(_SEP)
        return CommitInfo(*parts) if result.returncode == 0 and len(parts) == 5 else None

    def uncommitted_count(self) -> int:
        if not self.initialized:
            return 0
        result = self._run("status", "--porcelain", check=False)
        return len([line for line in result.stdout.splitlines() if line.strip()])
