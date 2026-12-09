"""Repository git lokal untuk kode MVP (Startup Builder). Tidak pernah push ke remote mana pun."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

AUTHOR = "AI Company OS <noreply@aicos.local>"
_ENV = {
    "GIT_AUTHOR_NAME": "AI Company OS",
    "GIT_AUTHOR_EMAIL": "noreply@aicos.local",
    "GIT_COMMITTER_NAME": "AI Company OS",
    "GIT_COMMITTER_EMAIL": "noreply@aicos.local",
    "GIT_CONFIG_NOSYSTEM": "1",
    "HOME": "/nonexistent",
}


class RepoError(RuntimeError):
    pass


def git_path() -> str | None:
    return shutil.which("git")


def _git(git: str, repo: Path, *args: str) -> str:
    import os

    env = {**{k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "TEMP", "TMP")}, **_ENV}
    run = subprocess.run(
        [git, "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    if run.returncode != 0:
        raise RepoError(f"git {args[0]} gagal: {run.stderr.strip()[:300]}")
    return run.stdout.strip()


def write_and_commit(repo: Path, files: dict[str, bytes], message: str) -> dict[str, str]:
    """Tulis ulang isi repo (selain `.git`) lalu commit. Mengembalikan {commit, branch} atau commit kosong
    bila git tidak terpasang (file tetap ditulis)."""
    repo.mkdir(parents=True, exist_ok=True)
    for child in repo.iterdir():
        if child.name == ".git":
            continue
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    for rel, data in files.items():
        target = (repo / rel).resolve()
        if repo.resolve() not in target.parents:
            raise RepoError(f"Path tidak aman: {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    git = git_path()
    if git is None:
        return {"commit": "", "branch": "", "note": "git tidak terpasang — file ditulis tanpa commit."}
    if not (repo / ".git").exists():
        _git(git, repo, "init", "-q", "-b", "main")
    _git(git, repo, "add", "-A")
    status = _git(git, repo, "status", "--porcelain")
    if status:
        _git(git, repo, "commit", "-q", "-m", message)
    commit = _git(git, repo, "rev-parse", "HEAD")
    return {
        "commit": commit,
        "branch": "main",
        "note": "" if status else "Tidak ada perubahan sejak commit terakhir.",
    }


def log(repo: Path, limit: int = 10) -> list[dict[str, str]]:
    git = git_path()
    if git is None or not (repo / ".git").exists():
        return []
    out = _git(git, repo, "log", f"-{limit}", "--format=%H%x1f%s%x1f%cI")
    return [
        dict(zip(("commit", "message", "date"), line.split("\x1f"), strict=False))
        for line in out.splitlines()
        if line
    ]
