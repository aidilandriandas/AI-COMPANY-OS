"""Ringkasan Executive Dashboard dari data nyata.

Angka yang fiturnya belum dibangun dikembalikan sebagai `null` dengan keterangan fase,
bukan angka palsu.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import CURRENT_PHASE, Settings
from backend.app.models import ActionRequest, AiEmployee, Artifact, Mission, MissionPlan, TaskRun
from backend.app.models.mission import MISSION_STATUSES
from backend.app.models.orchestration import ACTIVE_RUN_STATUSES
from backend.app.schemas.dashboard import (
    DashboardScope,
    DashboardSummary,
    KpiDigest,
    Metric,
    MissionDigest,
    SafetyStatus,
)
from backend.app.schemas.mission import KillSwitchOut
from backend.app.services import budget
from backend.app.services.policy import KILL_SWITCH_LEVELS, kill_switch_state
from backend.app.services.runtime_settings import effective_settings

# Semua metrik dashboard sudah punya sumber data nyata sejak Phase 10.
_PENDING_METRICS: tuple[tuple[str, str, int, str], ...] = ()


def build_dashboard_summary(
    db: Session, settings: Settings, mission: Mission | None = None
) -> DashboardSummary:
    effective = {key: item.value for key, item in effective_settings(db, settings).items()}
    ks = kill_switch_state(db, settings)

    mission_filter = Mission.id == mission.id if mission else Mission.status != "archived"
    missions = list(db.scalars(select(Mission).where(mission_filter).order_by(Mission.created_at.desc())))
    status_counts = {status: 0 for status in MISSION_STATUSES}
    count_stmt = select(Mission.status, func.count()).group_by(Mission.status)
    if mission:
        count_stmt = count_stmt.where(Mission.id == mission.id)
    for status, count in db.execute(count_stmt):
        status_counts[status] = count

    pending_stmt = (
        select(ActionRequest.mission_id, func.count())
        .where(ActionRequest.status == "pending")
        .group_by(ActionRequest.mission_id)
    )
    pending = {mission_id: count for mission_id, count in db.execute(pending_stmt)}
    pending_total = pending.get(mission.id, 0) if mission else sum(pending.values())
    plans_stmt = (
        select(func.count())
        .select_from(MissionPlan)
        .join(Mission, Mission.id == MissionPlan.mission_id)
        .where(MissionPlan.status == "proposed", Mission.status != "archived")
    )
    if mission:
        plans_stmt = plans_stmt.where(MissionPlan.mission_id == mission.id)
    plans_waiting = db.scalar(plans_stmt) or 0

    employee_stmt = select(func.count()).select_from(AiEmployee).where(AiEmployee.status != "disabled")
    if mission:
        employee_stmt = employee_stmt.where(
            (AiEmployee.mission_id == mission.id) | AiEmployee.executive_role.is_not(None)
        )
    employee_total = db.scalar(employee_stmt) or 0

    jobs_stmt = select(func.count()).select_from(TaskRun).where(TaskRun.status.in_(ACTIVE_RUN_STATUSES))
    if mission:
        jobs_stmt = jobs_stmt.where(TaskRun.mission_id == mission.id)
    jobs_active = db.scalar(jobs_stmt) or 0

    videos_stmt = select(func.count()).select_from(Artifact).where(Artifact.status == "ready_for_review")
    if mission:
        videos_stmt = videos_stmt.where(Artifact.mission_id == mission.id)
    videos_ready = db.scalar(videos_stmt) or 0

    active = sum(c for s, c in status_counts.items() if s != "archived")
    cost_today = budget.spent(
        db, since=budget.period_start(settings, "daily"), mission_id=mission.id if mission else None
    )
    metrics = [
        Metric(
            key="missions",
            label="Misi Aktif" if not mission else "Misi",
            value=active,
            available=True,
            note="Semua misi kecuali yang diarsipkan.",
        ),
        Metric(key="missions_running", label="Misi Berjalan", value=status_counts["running"], available=True),
        Metric(
            key="approval_queue",
            label="Menunggu Keputusan",
            value=pending_total + plans_waiting,
            available=True,
            note=(
                f"{pending_total} tindakan R2–R5 + {plans_waiting} Mission Plan menunggu Manager. "
                "Review konten upload: Approval Center (Phase 8)."
            ),
        ),
        Metric(
            key="ai_employees",
            label="AI Employees",
            value=employee_total,
            available=True,
            note="Employee aktif (tidak nonaktif), termasuk Executive Layer.",
        ),
        Metric(
            key="production_jobs",
            label="Production Jobs",
            value=jobs_active,
            available=True,
            note="Task run aktif (antre, berjalan, dijeda, menunggu approval). Detail: Production Monitor.",
        ),
        Metric(
            key="videos_ready",
            label="Video Siap Review",
            value=videos_ready,
            available=True,
            note="Lolos QC (≥ 85, tanpa hard-fail). Tonton di Content & Asset Library; approval di Phase 8.",
        ),
        Metric(
            key="cost_today",
            label="Biaya Hari Ini (USD)",
            value=round(float(cost_today), 4),
            available=True,
            note="Dari buku besar biaya (Finance & Budget). Provider MOCK/lokal tercatat dengan biaya 0.",
        ),
    ] + [
        Metric(key=key, label=label, value=None, available=False, available_in_phase=phase, note=note)
        for key, label, phase, note in _PENDING_METRICS
    ]

    digests = [
        MissionDigest(
            id=m.id,
            slug=m.slug,
            name=m.name,
            status=m.status,
            kill_switch=m.kill_switch,
            kpi_total=len(m.kpis),
            kpi_measured=sum(1 for k in m.kpis if k.current_value is not None),
            pending_requests=pending.get(m.id, 0),
        )
        for m in missions
    ]
    kpis = [
        KpiDigest(
            mission_id=m.id,
            mission_name=m.name,
            name=k.name,
            target_value=float(k.target_value),
            current_value=float(k.current_value) if k.current_value is not None else None,
            unit=k.unit,
            period=k.period,
        )
        for m in missions
        if m.status in {"running", "paused"} or mission is not None
        for k in m.kpis
    ]
    return DashboardSummary(
        app=settings.app_name,
        environment=settings.app_env,
        phase=CURRENT_PHASE,
        language=settings.app_language,
        timezone=settings.app_timezone,
        daily_video_target=int(effective["daily_video_target"] or 0),
        max_concurrent_workers=int(effective["max_concurrent_workers"] or 1),
        max_concurrent_render_jobs=int(effective["max_concurrent_render_jobs"] or 1),
        scope=DashboardScope(
            mission_id=mission.id if mission else None,
            mission_name=mission.name if mission else None,
            mission_status=mission.status if mission else None,
        ),
        metrics=metrics,
        mission_status_counts=status_counts,
        missions=digests,
        kpis=kpis,
        kill_switch=KillSwitchOut(
            active=ks.active,
            env_forced=ks.env_forced,
            reason=ks.reason,
            changed_at=ks.changed_at,
            changed_by=ks.changed_by,
            stopped_levels=sorted(KILL_SWITCH_LEVELS),
        ),
        safety=SafetyStatus(
            manager_review_required=settings.require_manager_review_before_upload,
            manager_review_locked=True,
            allow_unapproved_publish=settings.allow_unapproved_publish,
            publishing_enabled=settings.publishing_enabled,
            auto_upload_after_approval=settings.auto_upload_after_approval,
            approval_expiry_days=int(effective["approval_expiry_days"] or settings.approval_expiry_days),
            kill_switch=ks.active or bool(mission and mission.kill_switch),
            autonomy_mode=settings.autonomy_default_mode,
        ),
    )
