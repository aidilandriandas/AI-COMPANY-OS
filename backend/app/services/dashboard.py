"""Ringkasan dashboard awal.

Angka yang fiturnya belum dibangun dikembalikan sebagai `null` dengan keterangan fase,
bukan angka palsu. Nilai akan diisi dari tabel database mulai fase terkait.
"""

from __future__ import annotations

from backend.app.core.config import CURRENT_PHASE, Settings
from backend.app.schemas.dashboard import DashboardSummary, Metric, SafetyStatus

_PENDING_METRICS: tuple[tuple[str, str, int, str], ...] = (
    ("missions", "Total Missions", 4, "Mission Center & Mission Builder dibangun di Phase 4."),
    ("ai_employees", "Total AI Employees", 5, "Employee Center & Agent Template dibangun di Phase 5."),
    ("production_jobs", "Production Jobs", 6, "Antrean & orchestration dibangun di Phase 6."),
    ("approval_queue", "Approval Queue", 8, "Approval Center dibangun di Phase 8."),
)


def build_dashboard_summary(settings: Settings) -> DashboardSummary:
    metrics = [
        Metric(key=key, label=label, value=None, available=False, available_in_phase=phase, note=note)
        for key, label, phase, note in _PENDING_METRICS
    ]
    return DashboardSummary(
        app=settings.app_name,
        environment=settings.app_env,
        phase=CURRENT_PHASE,
        language=settings.app_language,
        timezone=settings.app_timezone,
        daily_video_target=settings.daily_video_target,
        max_concurrent_workers=settings.max_concurrent_workers,
        max_concurrent_render_jobs=settings.max_concurrent_render_jobs,
        metrics=metrics,
        safety=SafetyStatus(
            manager_review_required=settings.require_manager_review_before_upload,
            manager_review_locked=True,
            allow_unapproved_publish=settings.allow_unapproved_publish,
            publishing_enabled=settings.publishing_enabled,
            auto_upload_after_approval=settings.auto_upload_after_approval,
            approval_expiry_days=settings.approval_expiry_days,
            kill_switch=settings.kill_switch,
            autonomy_mode=settings.autonomy_default_mode,
        ),
    )
