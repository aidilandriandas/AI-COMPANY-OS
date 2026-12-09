"""Backup database + vault Brain (Phase 10, MASTER_PROMPT §5 "Backup vault terjadwal" & §7 "Backup").

Satu arsip `aicos-backup-<waktu>.tar.gz` di `BACKUP_PATH` berisi:
* `database.dump` — `pg_dump --format=custom` (pulihkan dengan `pg_restore`). Bila `pg_dump` tidak ada di
  host, dipakai `docker exec <BACKUP_PG_DOCKER_CONTAINER> pg_dump`. Tanpa keduanya backup GAGAL dengan pesan
  jelas — tidak ada "backup" yang diam-diam tanpa database.
* `brain/` — seluruh vault termasuk riwayat Git-nya.
* `manifest.json` — versi aplikasi, waktu, metode, ukuran & SHA-256 dump.

Password database dikirim lewat variabel lingkungan `PGPASSWORD` (bukan argumen baris perintah) dan tidak
pernah ditulis ke manifest atau log. Arsip lama dirotasi sesuai `BACKUP_KEEP`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import tarfile
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from backend.app.core.config import APP_VERSION, Settings
from backend.app.models import BackupRecord
from backend.app.realtime.events import emit
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.errors import ConflictError, NotFoundError
from backend.app.services.policy import PolicyActor

log = logging.getLogger("aicos.backup")
DUMP_TIMEOUT_SECONDS = 1800


class BackupError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _pg_command(settings: Settings) -> tuple[list[str], dict[str, str], str]:
    url = make_url(settings.database_url)
    env = {**os.environ, "PGPASSWORD": url.password or ""}
    args = ["--format=custom", "--no-owner", "--username", url.username or "postgres", url.database or ""]
    local = shutil.which("pg_dump")
    if local:
        host = ["--host", url.host or "127.0.0.1", "--port", str(url.port or 5432)]
        return [local, *host, *args], env, "pg_dump"
    docker = shutil.which("docker")
    container = settings.backup_pg_docker_container.strip()
    if docker and container:
        return [docker, "exec", "-e", "PGPASSWORD", container, "pg_dump", *args], env, f"docker:{container}"
    raise BackupError(
        "pg_dump tidak ditemukan dan Docker tidak tersedia. Pasang PostgreSQL client tools "
        "(pg_dump) atau isi BACKUP_PG_DOCKER_CONTAINER."
    )


def _dump_database(settings: Settings, target: Path) -> str:
    command, env, method = _pg_command(settings)
    with target.open("wb") as out:
        result = subprocess.run(  # noqa: S603 — argumen tetap, tanpa shell
            command, stdout=out, stderr=subprocess.PIPE, env=env, timeout=DUMP_TIMEOUT_SECONDS, check=False
        )
    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip().splitlines()[-1:] or ["(tanpa pesan)"]
        raise BackupError(f"pg_dump gagal ({method}): {message[0][:300]}")
    if target.stat().st_size == 0:
        raise BackupError(f"pg_dump ({method}) menghasilkan file kosong.")
    return method


def run_backup(
    db: Session,
    settings: Settings,
    *,
    trigger: str = "manual",
    actor: PolicyActor | None = None,
    context: RequestContext | None = None,
) -> BackupRecord:
    if actor is not None:
        require_human(actor, "settings:manage", "backup.run", resource_type="backup", context=context)
    running = db.scalar(select(BackupRecord).where(BackupRecord.status == "running"))
    if running is not None and running.created_at > datetime.now(UTC) - timedelta(hours=1):
        raise ConflictError("Backup lain sedang berjalan.")
    record = BackupRecord(
        status="running",
        trigger=trigger,
        created_by_label=actor.label if actor else "Penjadwal backup",
        created_by_user_id=actor.user_id if actor else None,
    )
    db.add(record)
    db.commit()
    root = settings.backup_root
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    name = f"aicos-backup-{stamp}-{str(record.id)[:6]}.tar.gz"
    final = root / name
    try:
        with tempfile.TemporaryDirectory(prefix="aicos-backup-") as tmp:
            dump = Path(tmp) / "database.dump"
            method = _dump_database(settings, dump)
            vault_files = sum(1 for p in settings.brain_path.rglob("*") if p.is_file())
            manifest = {
                "app_version": APP_VERSION,
                "created_at": datetime.now(UTC).isoformat(),
                "trigger": trigger,
                "database": {
                    "method": method,
                    "format": "pg_dump custom",
                    "bytes": dump.stat().st_size,
                    "sha256": _sha256(dump),
                },
                "vault": {
                    "files": vault_files,
                    "includes_git_history": (settings.brain_path / ".git").exists(),
                },
                "restore": "Lihat docs/BACKUP_RESTORE.md",
            }
            (Path(tmp) / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            partial = root / f".{name}.partial"
            with tarfile.open(partial, "w:gz") as tar:
                tar.add(Path(tmp) / "manifest.json", arcname="manifest.json")
                tar.add(dump, arcname="database.dump")
                tar.add(settings.brain_path, arcname="brain")
            partial.replace(final)
        record.status = "succeeded"
        record.file_name = name
        record.size_bytes = final.stat().st_size
        record.sha256 = _sha256(final)
        record.detail = json.dumps(
            {"method": method, "vault_files": vault_files, "database_bytes": manifest["database"]["bytes"]}
        )
    except Exception as exc:  # noqa: BLE001 — kegagalan dicatat sebagai status backup
        log.warning("Backup gagal: %s", exc)
        record.status = "failed"
        message = str(exc) if isinstance(exc, BackupError) else f"{type(exc).__name__}: {exc}"
        record.error = message[:2000]
        for leftover in root.glob(f".{name}.partial"):
            leftover.unlink(missing_ok=True)
    record.finished_at = datetime.now(UTC)
    db.commit()
    if record.status == "succeeded":
        prune(db, settings)
    if actor is not None:
        audit(
            actor,
            "backup.run",
            "success" if record.status == "succeeded" else "failure",
            resource_type="backup",
            resource_id=record.id,
            details={"file": record.file_name},
            context=context,
        )
    emit(
        db,
        f"backup.{record.status}",
        f"Backup {'berhasil' if record.status == 'succeeded' else 'gagal'}"
        + (f": {record.file_name}" if record.file_name else f": {record.error[:160]}"),
        level="info" if record.status == "succeeded" else "error",
        actor_label=record.created_by_label,
    )
    return record


def prune(db: Session, settings: Settings) -> int:
    """Rotasi: simpan `BACKUP_KEEP` arsip berhasil terbaru; file yang lebih lama dihapus (catatan tetap)."""
    query = (
        select(BackupRecord)
        .where(BackupRecord.status == "succeeded", BackupRecord.file_name != "")
        .order_by(BackupRecord.created_at.desc())
    )
    rows = list(db.scalars(query))
    removed = 0
    for record in rows[settings.backup_keep :]:
        path = settings.backup_root / record.file_name
        path.unlink(missing_ok=True)
        detail = json.loads(record.detail or "{}")
        detail["rotated_at"] = datetime.now(UTC).isoformat()
        record.detail = json.dumps(detail)
        record.file_name = ""
        removed += 1
    db.commit()
    return removed


def backup_out(record: BackupRecord, settings: Settings) -> dict[str, Any]:
    detail = json.loads(record.detail or "{}")
    exists = bool(record.file_name) and (settings.backup_root / record.file_name).exists()
    return {
        "id": str(record.id),
        "status": record.status,
        "trigger": record.trigger,
        "created_at": record.created_at.isoformat(),
        "finished_at": record.finished_at.isoformat() if record.finished_at else None,
        "file_name": record.file_name,
        "available": exists,
        "size_bytes": record.size_bytes,
        "sha256": record.sha256,
        "method": detail.get("method", ""),
        "rotated": "rotated_at" in detail,
        "error": record.error,
        "created_by_label": record.created_by_label,
    }


def list_backups(db: Session, limit: int = 30) -> list[BackupRecord]:
    return list(db.scalars(select(BackupRecord).order_by(BackupRecord.created_at.desc()).limit(limit)))


def last_success(db: Session) -> BackupRecord | None:
    return db.scalar(
        select(BackupRecord)
        .where(BackupRecord.status == "succeeded")
        .order_by(BackupRecord.created_at.desc())
        .limit(1)
    )


def backup_file(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    backup_id: uuid.UUID,
    context: RequestContext | None = None,
) -> Path:
    require_human(
        actor,
        "settings:manage",
        "backup.download",
        resource_type="backup",
        resource_id=backup_id,
        context=context,
    )
    record = db.get(BackupRecord, backup_id)
    if record is None or not record.file_name:
        raise NotFoundError("Arsip backup tidak tersedia.")
    path = (settings.backup_root / record.file_name).resolve()
    if settings.backup_root.resolve() not in path.parents or not path.exists():
        raise NotFoundError("Arsip backup tidak tersedia.")
    audit(actor, "backup.download", resource_type="backup", resource_id=record.id, context=context)
    return path
