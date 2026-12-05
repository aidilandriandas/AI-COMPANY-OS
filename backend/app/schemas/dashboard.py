from __future__ import annotations

from pydantic import BaseModel


class Metric(BaseModel):
    """Angka dashboard. `value` bernilai null bila fiturnya belum dibangun (bukan angka palsu)."""

    key: str
    label: str
    value: int | None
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


class DashboardSummary(BaseModel):
    app: str
    environment: str
    phase: int
    language: str
    timezone: str
    daily_video_target: int
    max_concurrent_workers: int
    max_concurrent_render_jobs: int
    metrics: list[Metric]
    safety: SafetyStatus
