"""Health check seluruh komponen.

Setiap pemeriksaan berjalan paralel di thread terpisah dengan batas waktu, sehingga satu
komponen yang lambat/mati tidak membuat endpoint health menggantung.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import time
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text

from backend.app.core.config import APP_VERSION, CURRENT_PHASE, Settings
from backend.app.database.engine import get_engine
from backend.app.database.redis_client import get_redis
from backend.app.schemas.health import ComponentHealth, HealthReport
from backend.app.services.llm import ai_status
from brain_engine.vault.structure import inspect_vault
from brain_engine.versioning.git_vault import git_available
from integrations.llm.registry import provider_status

logger = logging.getLogger(__name__)

GB = 1024**3
CRITICAL_COMPONENTS = ("backend", "database", "redis")


def check_database() -> ComponentHealth:
    start = time.perf_counter()
    try:
        with get_engine().connect() as conn:
            version = conn.execute(text("SHOW server_version")).scalar_one()
            vector_version = conn.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            ).scalar_one_or_none()
            vector_available = conn.execute(
                text("SELECT default_version FROM pg_available_extensions WHERE name = 'vector'")
            ).scalar_one_or_none()
    except Exception as exc:  # noqa: BLE001 — dilaporkan sebagai status, bukan crash
        logger.warning("Database health check gagal: %s", exc.__class__.__name__)
        return ComponentHealth(
            name="PostgreSQL",
            status="down",
            message=f"Tidak dapat terhubung ke database ({exc.__class__.__name__}).",
        )
    latency = round((time.perf_counter() - start) * 1000, 1)
    details = {
        "server_version": version,
        "pgvector_installed": vector_version is not None,
        "pgvector_version": vector_version,
        "pgvector_available": vector_available is not None,
    }
    if vector_version is None:
        hint = (
            "Jalankan migrasi: alembic upgrade head."
            if vector_available
            else "Ekstensi pgvector tidak tersedia di server. Gunakan image pgvector/pgvector:pg16."
        )
        return ComponentHealth(
            name="PostgreSQL",
            status="degraded",
            message=f"Terhubung, tetapi pgvector belum aktif. {hint}",
            latency_ms=latency,
            details=details,
        )
    return ComponentHealth(
        name="PostgreSQL",
        status="ok",
        message=f"Terhubung (PostgreSQL {version}, pgvector {vector_version}).",
        latency_ms=latency,
        details=details,
    )


def check_redis() -> ComponentHealth:
    start = time.perf_counter()
    try:
        client = get_redis()
        client.ping()
        info = client.info("server")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Redis health check gagal: %s", exc.__class__.__name__)
        return ComponentHealth(
            name="Redis", status="down", message=f"Tidak dapat terhubung ke Redis ({exc.__class__.__name__})."
        )
    latency = round((time.perf_counter() - start) * 1000, 1)
    version = info.get("redis_version", "?")
    return ComponentHealth(
        name="Redis",
        status="ok",
        message=f"Terhubung (Redis {version}).",
        latency_ms=latency,
        details={"redis_version": version},
    )


def check_ai_provider(settings: Settings) -> ComponentHealth:
    status = ai_status(settings, settings.ai_provider)
    others = {
        kind: provider_status(kind, getattr(settings, f"{kind}_provider")).state
        for kind in ("embedding", "search", "tts", "image", "video")
    }
    component_state = {
        "MOCK": "mock",
        "LOCAL": "ok",
        "CONFIGURED": "ok",
        "NOT_CONFIGURED": "degraded",
        "NOT_IMPLEMENTED": "degraded",
    }[
        status.state
    ]
    return ComponentHealth(
        name="AI Provider",
        status=component_state,  # type: ignore[arg-type]
        message=status.detail,
        details={
            "provider": status.provider,
            "state": status.state,
            "model": settings.ai_model or None,
            "other_providers": others,
        },
    )


def check_storage(settings: Settings) -> ComponentHealth:
    root = settings.storage_root
    try:
        root.mkdir(parents=True, exist_ok=True)
        disk = shutil.disk_usage(root)
        used_by_app = _directory_size(root)
        probe = root / "temp" / ".write-probe"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as exc:
        return ComponentHealth(
            name="Storage", status="down", message=f"Storage tidak dapat diakses ({exc.__class__.__name__})."
        )

    free_gb = disk.free / GB
    details = {
        "provider": settings.storage_provider,
        "path": str(root),
        "disk_total_gb": round(disk.total / GB, 1),
        "disk_free_gb": round(free_gb, 1),
        "app_used_gb": round(used_by_app / GB, 3),
        "app_quota_gb": settings.storage_max_gb,
    }
    if settings.storage_max_gb is not None and used_by_app / GB >= settings.storage_max_gb:
        return ComponentHealth(
            name="Storage", status="degraded", message="Kuota storage aplikasi terlampaui.", details=details
        )
    if free_gb < settings.storage_warning_free_gb:
        return ComponentHealth(
            name="Storage",
            status="degraded",
            message=f"Ruang disk tersisa {free_gb:.1f} GB (di bawah batas peringatan).",
            details=details,
        )
    return ComponentHealth(
        name="Storage",
        status="ok",
        message=f"Lokal, dapat ditulis. Ruang kosong {free_gb:.1f} GB.",
        details=details,
    )


def check_brain(settings: Settings) -> ComponentHealth:
    status = inspect_vault(settings.brain_path)
    details = {
        "path": status.path,
        "exists": status.exists,
        "writable": status.writable,
        "note_count": status.note_count,
        "size_kb": round(status.size_bytes / 1024, 1),
        "missing_folders": status.missing_folders,
        "git_versioning": settings.brain_git_versioning,
        "git_available": git_available(),
    }
    if not status.exists:
        return ComponentHealth(
            name="Brain", status="down", message="Vault Brain belum dibuat.", details=details
        )
    if not status.writable:
        return ComponentHealth(
            name="Brain", status="down", message="Vault Brain tidak dapat ditulis.", details=details
        )
    if status.missing_folders:
        return ComponentHealth(
            name="Brain",
            status="degraded",
            message=f"Folder vault tidak lengkap: {', '.join(status.missing_folders)}.",
            details=details,
        )
    if settings.brain_git_versioning and not git_available():
        return ComponentHealth(
            name="Brain",
            status="degraded",
            message=(
                f"Vault siap ({status.note_count} catatan), tetapi git tidak ditemukan: "
                "riwayat versi nonaktif."
            ),
            details=details,
        )
    return ComponentHealth(
        name="Brain",
        status="ok",
        message=f"Vault siap ({status.note_count} catatan, versi Git aktif)."
        if settings.brain_git_versioning
        else f"Vault siap ({status.note_count} catatan).",
        details=details,
    )


def _directory_size(path) -> int:  # type: ignore[no-untyped-def]
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            continue
    return total


async def _run_with_timeout(
    name: str, func: Callable[[], ComponentHealth], timeout: float
) -> ComponentHealth:
    try:
        return await asyncio.wait_for(asyncio.to_thread(func), timeout=timeout)
    except TimeoutError:
        return ComponentHealth(
            name=name, status="down", message=f"Pemeriksaan melebihi batas waktu {timeout:.0f} detik."
        )


def overall_status(components: dict[str, ComponentHealth]) -> str:
    if any(components[key].status == "down" for key in CRITICAL_COMPONENTS if key in components):
        return "down"
    if any(c.status in {"down", "degraded"} for c in components.values()):
        return "degraded"
    return "ok"


async def build_health_report(settings: Settings) -> HealthReport:
    timeout = settings.health_check_timeout_seconds + 2
    checks: dict[str, tuple[str, Callable[[], ComponentHealth]]] = {
        "database": ("PostgreSQL", check_database),
        "redis": ("Redis", check_redis),
        "ai_provider": ("AI Provider", lambda: check_ai_provider(settings)),
        "storage": ("Storage", lambda: check_storage(settings)),
        "brain": ("Brain", lambda: check_brain(settings)),
    }
    results = await asyncio.gather(
        *(_run_with_timeout(label, func, timeout) for label, func in checks.values())
    )
    components = {"backend": ComponentHealth(name="Backend API", status="ok", message="FastAPI berjalan.")}
    components.update(dict(zip(checks.keys(), results, strict=True)))
    return HealthReport(
        status=overall_status(components),  # type: ignore[arg-type]
        app=settings.app_name,
        version=APP_VERSION,
        environment=settings.app_env,
        phase=CURRENT_PHASE,
        checked_at=datetime.now(ZoneInfo(settings.app_timezone)).isoformat(timespec="seconds"),
        components=components,
    )
