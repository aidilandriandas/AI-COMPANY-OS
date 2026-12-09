from __future__ import annotations

import uuid

from pydantic import BaseModel

from backend.app.schemas.mission import KillSwitchOut


class Metric(BaseModel):
    """Angka dashboard. `value` bernilai null bila fiturnya belum dibangun (bukan angka palsu)."""

    key: str
    label: str
    value: float | None
    available: bool
    available_in_phase: int | None = None
    note: str = ""


class SafetyStatus(BaseModel):
    manager_review_required: bool
    manager_review_locked: bool
    allow_unapproved_publish: bool
    publishing_enabled: bool
    auto_upload_after_approval: bool
    approval_expiry_days: int
    kill_switch: bool
    autonomy_mode: str


class MissionDigest(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    status: str
    kill_switch: bool
    kpi_total: int
    kpi_measured: int
    pending_requests: int


class KpiDigest(BaseModel):
    mission_id: uuid.UUID
    mission_name: str
    name: str
    target_value: float
    current_value: float | None
    unit: str
    period: str


class DashboardScope(BaseModel):
    mission_id: uuid.UUID | None
    mission_name: str | None
    mission_status: str | None


class DashboardSummary(BaseModel):
    app: str
    environment: str
    phase: int
    language: str
    timezone: str
    daily_video_target: int
    max_concurrent_workers: int
    max_concurrent_render_jobs: int
    scope: DashboardScope
    metrics: list[Metric]
    mission_status_counts: dict[str, int]
    missions: list[MissionDigest]
    kpis: list[KpiDigest]
    kill_switch: KillSwitchOut
    safety: SafetyStatus
