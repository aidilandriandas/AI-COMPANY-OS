from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.app.core.config import APP_VERSION, CURRENT_PHASE, Settings, get_settings
from backend.app.database.session import get_db
from backend.app.schemas.dashboard import DashboardSummary
from backend.app.schemas.health import HealthReport
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services.dashboard import build_dashboard_summary
from backend.app.services.health import build_health_report
from backend.app.services.missions import get_mission

router = APIRouter(prefix="/api/v1")


@router.get("/health/live", tags=["health"], summary="Liveness: proses backend hidup")
async def health_live() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/health", response_model=HealthReport, tags=["health"], summary="Status seluruh komponen (login)"
)
async def health(
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(require_permission("system:read")),
) -> HealthReport:
    return await build_health_report(settings)


@router.get(
    "/health/ready",
    tags=["health"],
    summary="Readiness publik untuk monitoring: 503 bila database/redis mati (tanpa detail)",
)
async def health_ready(settings: Settings = Depends(get_settings)) -> JSONResponse:
    report = await build_health_report(settings)
    code = 503 if report.status == "down" else 200
    return JSONResponse(
        status_code=code,
        content={"status": report.status, "components": {k: c.status for k, c in report.components.items()}},
    )


@router.get("/system/info", tags=["system"], summary="Informasi aplikasi (tanpa rahasia)")
async def system_info(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    return {
        "app": settings.app_name,
        "version": APP_VERSION,
        "phase": CURRENT_PHASE,
        "environment": settings.app_env,
        "language": settings.app_language,
        "timezone": settings.app_timezone,
    }


@router.get("/dashboard/summary", response_model=DashboardSummary, tags=["dashboard"])
def dashboard_summary(
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(require_permission("dashboard:read")),
    db: Session = Depends(get_db),
    mission_id: uuid.UUID | None = None,
) -> DashboardSummary:
    """Ringkasan semua misi, atau satu misi bila `mission_id` diisi (Mission Switcher)."""
    mission = get_mission(db, mission_id) if mission_id else None
    return build_dashboard_summary(db, settings, mission)
