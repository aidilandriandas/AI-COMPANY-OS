"""Monitoring, storage, backup, housekeeping, dan Integrations & Tools (Phase 10).

Baca monitoring = `system:read`; aksi (bersihkan temp, retensi, backup, unduh backup) = `settings:manage`.
Integrations & Tools = `missions:read`.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.mission_routes import actor_of
from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import backups, housekeeping, integrations, storage
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext

router = APIRouter(prefix="/api/v1", tags=["system"])
SYSTEM_READ = require_permission("system:read")
MANAGE = require_permission("settings:manage")
MISSIONS_READ = require_permission("missions:read")


class RetentionIn(BaseModel):
    version_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


@router.get("/system/monitor")
def monitor(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(SYSTEM_READ),
) -> dict[str, Any]:
    last = backups.last_success(db)
    return {
        "storage": storage.usage(db, settings),
        "housekeeping": housekeeping.status(db, settings),
        "housekeeping_interval_seconds": settings.housekeeping_interval_seconds,
        "backup": {
            "interval_hours": settings.backup_interval_hours,
            "keep": settings.backup_keep,
            "last_success": backups.backup_out(last, settings) if last else None,
        },
    }


@router.post("/system/storage/cleanup-temp")
def cleanup_temp(
    request: Request,
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, int]:
    context = RequestContext.from_request(request)
    actor = actor_of(current)
    require_human(actor, "settings:manage", "storage.cleanup", resource_type="storage", context=context)
    result = storage.cleanup_temp(settings)
    audit(actor, "storage.cleanup", resource_type="storage", details=result, context=context)
    return result


@router.get("/system/storage/retention")
def retention_candidates(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(SYSTEM_READ),
) -> dict[str, Any]:
    return {"days": settings.storage_retention_days, "candidates": storage.retention_candidates(db, settings)}


@router.post("/system/storage/retention")
def apply_retention(
    body: RetentionIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    return storage.apply_retention(
        db, settings, actor_of(current), body.version_ids, RequestContext.from_request(request)
    )


@router.get("/system/backups")
def list_backups(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(SYSTEM_READ),
) -> list[dict[str, Any]]:
    return [backups.backup_out(r, settings) for r in backups.list_backups(db)]


@router.post("/system/backups", status_code=201)
def run_backup(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    record = backups.run_backup(
        db, settings, actor=actor_of(current), context=RequestContext.from_request(request)
    )
    return backups.backup_out(record, settings)


@router.get("/system/backups/{backup_id}/download")
def download_backup(
    backup_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> FileResponse:
    path = backups.backup_file(
        db, settings, actor_of(current), backup_id, RequestContext.from_request(request)
    )
    return FileResponse(path, media_type="application/gzip", filename=path.name)


@router.post("/system/housekeeping/run")
def run_housekeeping(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    """Jalankan tugas yang SUDAH jatuh tempo sekarang (tidak memaksa tugas harian berjalan dua kali)."""
    actor = actor_of(current)
    context = RequestContext.from_request(request)
    require_human(actor, "settings:manage", "housekeeping.run", resource_type="housekeeping", context=context)
    ran = housekeeping.tick(db, settings)
    audit(
        actor, "housekeeping.run", resource_type="housekeeping", details={"ran": list(ran)}, context=context
    )
    return {"ran": ran, "status": housekeeping.status(db, settings)}


@router.get("/integrations")
def integrations_overview(
    mission_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(MISSIONS_READ),
) -> dict[str, Any]:
    return {
        "connections": integrations.connections(db, settings),
        "tools": integrations.tools_registry(db, mission_id),
    }
