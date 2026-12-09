"""Finance & Budget API (Phase 10): buku besar biaya, ringkasan, dan batas anggaran.

Baca = `missions:read`; ubah batas = `budget:manage` (hanya manusia). Batas global memakai Settings runtime
(`daily_budget_limit`, `monthly_budget_limit`, `output_budget_limit`).
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.mission_routes import actor_of
from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import AiEmployee, Mission
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import budget
from backend.app.services.audit import RequestContext
from backend.app.services.errors import NotFoundError
from backend.app.services.runtime_settings import update_settings

router = APIRouter(prefix="/api/v1/finance", tags=["finance"])
READ = require_permission("missions:read")
MANAGE = require_permission("budget:manage")


class GlobalLimitsIn(BaseModel):
    daily: float | None = Field(default=None, ge=0)
    monthly: float | None = Field(default=None, ge=0)
    output: float | None = Field(default=None, ge=0)


class MissionLimitsIn(BaseModel):
    daily: float | None = Field(default=None, ge=0)
    monthly: float | None = Field(default=None, ge=0)
    total: float | None = Field(default=None, ge=0)


class EmployeeLimitsIn(BaseModel):
    daily: float | None = Field(default=None, ge=0)
    monthly: float | None = Field(default=None, ge=0)


@router.get("/report")
def report(
    period: Literal["daily", "monthly", "all"] = "monthly",
    mission_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> dict[str, Any]:
    return budget.report(db, settings, period=period, mission_id=mission_id)


@router.get("/records")
def records(
    mission_id: uuid.UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[dict[str, Any]]:
    return budget.recent_records(db, mission_id=mission_id, limit=limit)


@router.get("/employees")
def employee_limits(
    mission_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> list[dict[str, Any]]:
    from sqlalchemy import select  # noqa: PLC0415

    query = select(AiEmployee).where(AiEmployee.status != "disabled").order_by(AiEmployee.name)
    if mission_id is not None:
        query = query.where(AiEmployee.mission_id == mission_id)
    since_day = budget.period_start(settings, "daily")
    since_month = budget.period_start(settings, "monthly")
    return [
        {
            "id": str(e.id),
            "name": e.name,
            "title": e.title,
            "mission_id": str(e.mission_id) if e.mission_id else None,
            "provider": e.provider,
            "model": e.model,
            "mock": budget.is_mock("llm", e.provider),
            "budget_daily": float(e.budget_daily) if e.budget_daily is not None else None,
            "budget_monthly": float(e.budget_monthly) if e.budget_monthly is not None else None,
            "spent_today": float(budget.spent(db, since=since_day, employee_id=e.id)),
            "spent_month": float(budget.spent(db, since=since_month, employee_id=e.id)),
        }
        for e in db.scalars(query)
    ]


@router.put("/limits/global")
def set_global(
    body: GlobalLimitsIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    update_settings(
        db,
        settings,
        actor_of(current),
        {
            "daily_budget_limit": body.daily,
            "monthly_budget_limit": body.monthly,
            "output_budget_limit": body.output,
        },
        context=RequestContext.from_request(request),
    )
    return {k: (float(v) if v is not None else None) for k, v in budget.global_limits(db, settings).items()}


@router.put("/limits/missions/{mission_id}")
def set_mission(
    mission_id: uuid.UUID,
    body: MissionLimitsIn,
    request: Request,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise NotFoundError("Misi tidak ditemukan.")
    budget.set_mission_limits(
        db,
        actor_of(current),
        mission,
        daily=body.daily,
        monthly=body.monthly,
        total=body.total,
        context=RequestContext.from_request(request),
    )
    return {"daily": body.daily, "monthly": body.monthly, "total": body.total}


@router.put("/limits/employees/{employee_id}")
def set_employee(
    employee_id: uuid.UUID,
    body: EmployeeLimitsIn,
    request: Request,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    employee = db.get(AiEmployee, employee_id)
    if employee is None:
        raise NotFoundError("AI Employee tidak ditemukan.")
    budget.set_employee_limits(
        db,
        actor_of(current),
        employee,
        daily=body.daily,
        monthly=body.monthly,
        context=RequestContext.from_request(request),
    )
    return {"daily": body.daily, "monthly": body.monthly}
