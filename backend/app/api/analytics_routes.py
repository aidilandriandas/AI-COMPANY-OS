"""Analytics Center API (Phase 10). Baca = `missions:read`; laporan + catatan Brain = `missions:manage`."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.mission_routes import actor_of
from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import analytics
from backend.app.services.audit import RequestContext

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])
READ = require_permission("missions:read")
MANAGE = require_permission("missions:manage")


class ReportIn(BaseModel):
    days: int = Field(default=7, ge=1, le=analytics.MAX_DAYS)
    mission_id: uuid.UUID | None = None


@router.get("/overview")
def overview(
    days: int = Query(default=30, ge=1, le=analytics.MAX_DAYS),
    mission_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> dict[str, Any]:
    metrics = analytics.compute(db, settings, days=days, mission_id=mission_id)
    metrics["recommendations"] = analytics.recommend(metrics)
    metrics["method"] = analytics.METHOD
    metrics["method_label"] = analytics.METHOD_LABEL
    return metrics


@router.get("/reports")
def reports(
    mission_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[dict[str, Any]]:
    return [analytics.report_out(r) for r in analytics.list_reports(db, mission_id=mission_id)]


@router.post("/reports", status_code=201)
def create_report(
    body: ReportIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    report = analytics.generate_report(
        db,
        settings,
        actor_of(current),
        days=body.days,
        mission_id=body.mission_id,
        context=RequestContext.from_request(request),
    )
    return analytics.report_out(report)


@router.get("/snapshots")
def snapshots(
    scope: str = Query(default="all", max_length=40),
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[dict[str, Any]]:
    return analytics.snapshots(db, scope=scope, days=days)
