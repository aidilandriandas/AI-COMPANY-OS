"""Storage management (Phase 10, MASTER_PROMPT §9).

* Monitor pemakaian: per kategori folder, per misi, folder temp, vault Brain, arsip backup, ruang disk.
* Kuota: global (`STORAGE_MAX_GB`), temp (`STORAGE_MAX_TEMP_GB`), per misi (`STORAGE_MAX_MISSION_GB`).
  Produksi baru ditolak bila kuota habis (pekerjaan berjalan tidak diganggu).
* Pembersihan otomatis HANYA untuk `storage/temp` (file lebih tua dari `STORAGE_TEMP_RETENTION_HOURS`).
* Retensi: versi non-final yang lebih tua dari `STORAGE_RETENTION_DAYS` menjadi *kandidat*. Kandidat tidak
  pernah dihapus otomatis — Manager meninjau lalu mengonfirmasi. Artefak final (approved/published), versi
  yang sedang diproses/menunggu review, dan catatan Brain tidak pernah menjadi kandidat.
"""

from __future__ import annotations

import logging
import os
import shutil
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import Artifact, ArtifactVersion, Mission
from backend.app.realtime.events import emit
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.errors import ConflictError, ValidationFailed
from backend.app.services.policy import PolicyActor

log = logging.getLogger("aicos.storage")

GB = 1024**3
MISSION_DIRS = ("videos", "websites", "startups")
#: status versi yang boleh menjadi kandidat retensi (bukan final, tidak sedang diproses)
DISPOSABLE_STATUSES = ("rejected", "failed", "cancelled", "superseded", "qc_failed")


def dir_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).lstat().st_size
            except OSError:
                continue
    return total


def _gb(value: int) -> float:
    return round(value / GB, 4)


def mission_bytes(settings: Settings, slug: str) -> int:
    root = settings.storage_root
    return sum(dir_size(root / category / slug) for category in MISSION_DIRS)


def usage(db: Session, settings: Settings) -> dict[str, Any]:
    root = settings.storage_root
    root.mkdir(parents=True, exist_ok=True)
    categories = {p.name: dir_size(p) for p in sorted(root.iterdir()) if p.is_dir()}
    loose = sum(p.stat().st_size for p in root.iterdir() if p.is_file())
    total = sum(categories.values()) + loose
    vault = settings.brain_path
    vault_git = dir_size(vault / ".git")
    vault_total = dir_size(vault)
    backups = dir_size(settings.backup_root)
    disk = shutil.disk_usage(root)

    missions = []
    for m in db.scalars(select(Mission).order_by(Mission.created_at)):
        size = mission_bytes(settings, m.slug)
        if size:
            missions.append(
                {
                    "mission_id": str(m.id),
                    "name": m.name,
                    "slug": m.slug,
                    "status": m.status,
                    "bytes": size,
                    "gb": _gb(size),
                }
            )
    missions.sort(key=lambda r: -r["bytes"])

    warnings: list[dict[str, str]] = []

    def warn(level: str, message: str) -> None:
        warnings.append({"level": level, "message": message})

    free_gb = disk.free / GB
    quota = settings.storage_max_gb
    if quota is not None and total / GB >= quota:
        warn("critical", f"Kuota storage aplikasi ({quota} GB) terlampaui: produksi baru ditolak.")
    elif quota is not None and total / GB >= 0.8 * quota:
        warn("warning", "Pemakaian storage di atas 80% kuota.")
    if free_gb < settings.storage_warning_free_gb:
        warn("warning", f"Ruang disk tersisa {free_gb:.1f} GB (batas {settings.storage_warning_free_gb} GB).")
    temp = categories.get("temp", 0)
    if settings.storage_max_temp_gb is not None and temp / GB >= settings.storage_max_temp_gb:
        warn("warning", "Folder temp melebihi kuota; jalankan pembersihan.")
    per_mission = settings.storage_max_mission_gb
    if per_mission is not None:
        for m in missions:
            if m["bytes"] / GB >= per_mission:
                warn("critical", f"Misi '{m['name']}' melebihi kuota per misi ({per_mission} GB).")
    return {
        "provider": settings.storage_provider,
        "total_bytes": total,
        "total_gb": _gb(total),
        "categories": [{"name": k, "bytes": v, "gb": _gb(v)} for k, v in categories.items()],
        "missions": missions,
        "vault": {"bytes": vault_total, "git_bytes": vault_git, "notes_bytes": vault_total - vault_git},
        "backups_bytes": backups,
        "disk": {"total_gb": round(disk.total / GB, 1), "free_gb": round(free_gb, 1)},
        "quota": {
            "max_gb": settings.storage_max_gb,
            "max_temp_gb": settings.storage_max_temp_gb,
            "max_mission_gb": settings.storage_max_mission_gb,
            "warning_free_gb": settings.storage_warning_free_gb,
            "temp_retention_hours": settings.storage_temp_retention_hours,
            "retention_days": settings.storage_retention_days,
        },
        "warnings": warnings,
    }


def ensure_quota(settings: Settings, mission: Mission) -> None:
    """Dipanggil sebelum produksi versi baru. Pekerjaan yang sudah berjalan tidak dihentikan."""
    if settings.storage_max_gb is not None:
        if dir_size(settings.storage_root) / GB >= settings.storage_max_gb:
            raise ConflictError(
                f"Kuota storage ({settings.storage_max_gb} GB) habis. Bersihkan di halaman Monitoring "
                "atau naikkan STORAGE_MAX_GB."
            )
    if settings.storage_max_mission_gb is not None:
        if mission_bytes(settings, mission.slug) / GB >= settings.storage_max_mission_gb:
            raise ConflictError(
                f"Kuota storage misi ({settings.storage_max_mission_gb} GB) habis. Tinjau kandidat retensi "
                "atau naikkan STORAGE_MAX_MISSION_GB."
            )


def cleanup_temp(settings: Settings, *, now: float | None = None, max_age_hours: int | None = None) -> dict:
    """Hapus file di storage/temp yang lebih tua dari batas. Tidak pernah menyentuh folder lain."""
    temp = settings.storage_root / "temp"
    if not temp.exists():
        return {"files": 0, "bytes": 0}
    cutoff = (now or time.time()) - 3600 * (max_age_hours or settings.storage_temp_retention_hours)
    files = removed = 0
    for path in sorted(temp.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        try:
            if path.is_symlink() or path.is_file():
                if path.name == ".gitkeep" or path.lstat().st_mtime >= cutoff:
                    continue
                size = path.lstat().st_size
                path.unlink()
                files += 1
                removed += size
            elif path.is_dir() and not any(path.iterdir()) and path.stat().st_mtime < cutoff:
                path.rmdir()
        except OSError:
            log.warning("Gagal menghapus file temp %s", path, exc_info=True)
    return {"files": files, "bytes": removed}


def _version_dir(settings: Settings, version: ArtifactVersion) -> Path | None:
    root = settings.storage_root.resolve()
    target = (root / version.storage_dir).resolve()
    if root not in target.parents:
        return None  # tidak pernah menghapus di luar storage
    return target


def retention_candidates(db: Session, settings: Settings, *, now: datetime | None = None) -> list[dict]:
    if settings.storage_retention_days is None:
        return []
    cutoff = (now or datetime.now(UTC)) - timedelta(days=settings.storage_retention_days)
    rows = db.execute(
        select(ArtifactVersion, Artifact, Mission)
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .join(Mission, Mission.id == Artifact.mission_id)
        .where(ArtifactVersion.status.in_(DISPOSABLE_STATUSES), ArtifactVersion.updated_at < cutoff)
        .order_by(ArtifactVersion.updated_at)
    ).all()
    out = []
    for version, artifact, mission in rows:
        path = _version_dir(settings, version)
        if path is None or not path.exists():
            continue
        size = dir_size(path)
        if size == 0:
            continue
        out.append(
            {
                "version_id": str(version.id),
                "artifact": artifact.title,
                "version": version.version,
                "status": version.status,
                "mission": mission.name,
                "storage_dir": version.storage_dir,
                "bytes": size,
                "updated_at": version.updated_at.isoformat(),
            }
        )
    return out


def apply_retention(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    version_ids: list[uuid.UUID],
    context: RequestContext | None = None,
) -> dict[str, Any]:
    """Hapus file versi kandidat yang DIKONFIRMASI Manager. Baris database & riwayat tetap ada."""
    require_human(actor, "settings:manage", "storage.retention", resource_type="storage", context=context)
    if not version_ids:
        raise ValidationFailed("Pilih minimal satu kandidat.")
    candidates = {c["version_id"]: c for c in retention_candidates(db, settings)}
    unknown = [str(v) for v in version_ids if str(v) not in candidates]
    if unknown:
        raise ConflictError("Sebagian versi bukan (lagi) kandidat retensi. Muat ulang daftar kandidat.")
    freed = 0
    for vid in version_ids:
        version = db.get(ArtifactVersion, vid)
        path = _version_dir(settings, version) if version else None
        if version is None or path is None:
            continue
        freed += dir_size(path)
        shutil.rmtree(path, ignore_errors=True)
        version.size_bytes = 0
    db.commit()
    audit(
        actor,
        "storage.retention",
        resource_type="storage",
        details={"versions": [str(v) for v in version_ids], "bytes": freed},
        context=context,
    )
    emit(
        db,
        "storage.retention",
        f"Retensi: {len(version_ids)} versi non-final dihapus ({_gb(freed)} GB)",
        actor_label=actor.label,
        data={"bytes": freed},
    )
    return {"deleted": len(version_ids), "bytes": freed}
