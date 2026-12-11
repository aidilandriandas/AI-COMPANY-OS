"""Mission Center, Policy Engine, Kill Switch, antrean keputusan, dan Settings."""

from __future__ import annotations

import uuid
from dataclasses import replace
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import ActionRequest, Mission, MissionTemplate
from backend.app.schemas.mission import (
    ActionDecisionIn,
    ActionRequestOut,
    KillSwitchIn,
    KillSwitchOut,
    KpiOut,
    LevelPolicyOut,
    MissionCreate,
    MissionCreated,
    MissionIn,
    MissionOut,
    MissionStatusChange,
    MissionTemplateOut,
    PolicyEvaluateIn,
    PolicyEvaluateOut,
    PolicyOut,
    PolicyUpdate,
    ReadOnlySetting,
    SettingOut,
    SettingsOut,
    SettingsUpdate,
)
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import ai_credentials, runtime_settings
from backend.app.services import missions as mission_service
from backend.app.services import policy as policy_service
from backend.app.services.audit import RequestContext
from backend.app.services.errors import ValidationFailed
from backend.app.services.llm import llm_config
from integrations.llm.chat import ProviderError
from integrations.llm.models import DETECTABLE_PROVIDERS, list_models
from integrations.llm.registry import provider_status

router = APIRouter(prefix="/api/v1")


def actor_of(current: CurrentUser) -> policy_service.PolicyActor:
    return policy_service.PolicyActor(
        kind="human",
        label=current.user.username,
        user_id=current.user.id,
        permissions=current.permissions,
    )


def _pending_counts(db: Session) -> dict[uuid.UUID | None, int]:
    rows = db.execute(
        select(ActionRequest.mission_id, func.count())
        .where(ActionRequest.status == "pending")
        .group_by(ActionRequest.mission_id)
    )
    return {mission_id: count for mission_id, count in rows}


def mission_out(mission: Mission, pending: int = 0) -> MissionOut:
    allowed = [
        action
        for action, (sources, _target) in mission_service.TRANSITIONS.items()
        if mission.status in sources
    ]
    return MissionOut(
        id=mission.id,
        slug=mission.slug,
        name=mission.name,
        goal=mission.goal,
        status=mission.status,  # type: ignore[arg-type]
        template_key=mission.template.key if mission.template else None,
        template_name=mission.template.name if mission.template else None,
        kill_switch=mission.kill_switch,
        kill_switch_reason=mission.kill_switch_reason,
        budget_daily=float(mission.budget_daily) if mission.budget_daily is not None else None,
        budget_monthly=float(mission.budget_monthly) if mission.budget_monthly is not None else None,
        budget_total=float(mission.budget_total) if mission.budget_total is not None else None,
        currency=mission.currency,
        brain_path=mission.brain_path,
        kpis=[
            KpiOut(
                id=k.id,
                name=k.name,
                target_value=float(k.target_value),
                unit=k.unit,
                period=k.period,
                current_value=float(k.current_value) if k.current_value is not None else None,
                measured=k.current_value is not None,
            )
            for k in mission.kpis
        ],
        allowed_actions=allowed,
        pending_requests=pending,
        created_at=mission.created_at,
        updated_at=mission.updated_at,
        started_at=mission.started_at,
        paused_at=mission.paused_at,
        completed_at=mission.completed_at,
        archived_at=mission.archived_at,
    )


def _input(body: MissionIn) -> mission_service.MissionInput:
    return mission_service.MissionInput(
        name=body.name,
        goal=body.goal,
        kpis=[
            mission_service.KpiInput(name=k.name, target_value=k.target_value, unit=k.unit, period=k.period)
            for k in body.kpis
        ],
        budget_daily=body.budget_daily,
        budget_monthly=body.budget_monthly,
        budget_total=body.budget_total,
    )


def kill_switch_out(state: policy_service.KillSwitchState) -> KillSwitchOut:
    return KillSwitchOut(
        active=state.active,
        env_forced=state.env_forced,
        reason=state.reason,
        changed_at=state.changed_at,
        changed_by=state.changed_by,
        stopped_levels=sorted(policy_service.KILL_SWITCH_LEVELS),
    )


# ---------------------------------------------------------------------------- templates & missions


@router.get("/mission-templates", response_model=list[MissionTemplateOut], tags=["missions"])
def list_templates(
    _: CurrentUser = Depends(require_permission("missions:read")), db: Session = Depends(get_db)
) -> list[MissionTemplateOut]:
    rows = db.scalars(
        select(MissionTemplate).order_by(MissionTemplate.is_builtin.desc(), MissionTemplate.name)
    )
    return [MissionTemplateOut.model_validate(r, from_attributes=True) for r in rows]


@router.get("/missions", response_model=list[MissionOut], tags=["missions"])
def list_missions(
    _: CurrentUser = Depends(require_permission("missions:read")),
    db: Session = Depends(get_db),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        pattern="^(draft|planning|waiting_approval|running|paused|completed|archived)$",
    ),
    include_archived: bool = False,
) -> list[MissionOut]:
    pending = _pending_counts(db)
    return [
        mission_out(m, pending.get(m.id, 0))
        for m in mission_service.list_missions(db, status=status_filter, include_archived=include_archived)
    ]


@router.post(
    "/missions", response_model=MissionCreated, status_code=status.HTTP_201_CREATED, tags=["missions"]
)
def create_mission(
    body: MissionCreate,
    request: Request,
    current: CurrentUser = Depends(require_permission("missions:manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MissionCreated:
    mission, brain_status = mission_service.create_mission(
        db,
        settings,
        actor_of(current),
        _input(body),
        template_key=body.template_key,
        slug=body.slug,
        context=RequestContext.from_request(request),
    )
    return MissionCreated(**mission_out(mission).model_dump(), brain_note=brain_status)  # type: ignore[arg-type]


@router.get("/missions/{mission_id}", response_model=MissionOut, tags=["missions"])
def get_mission(
    mission_id: uuid.UUID,
    _: CurrentUser = Depends(require_permission("missions:read")),
    db: Session = Depends(get_db),
) -> MissionOut:
    mission = mission_service.get_mission(db, mission_id)
    return mission_out(mission, _pending_counts(db).get(mission.id, 0))


@router.put("/missions/{mission_id}", response_model=MissionOut, tags=["missions"])
def update_mission(
    mission_id: uuid.UUID,
    body: MissionIn,
    request: Request,
    current: CurrentUser = Depends(require_permission("missions:manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MissionOut:
    mission = mission_service.get_mission(db, mission_id)
    mission_service.update_mission(
        db, settings, actor_of(current), mission, _input(body), context=RequestContext.from_request(request)
    )
    return mission_out(mission, _pending_counts(db).get(mission.id, 0))


@router.post("/missions/{mission_id}/status", response_model=MissionOut, tags=["missions"])
def change_mission_status(
    mission_id: uuid.UUID,
    body: MissionStatusChange,
    request: Request,
    current: CurrentUser = Depends(require_permission("missions:manage")),
    db: Session = Depends(get_db),
) -> MissionOut:
    mission = mission_service.get_mission(db, mission_id)
    mission_service.change_status(
        db, actor_of(current), mission, body.action, context=RequestContext.from_request(request)
    )
    return mission_out(mission, _pending_counts(db).get(mission.id, 0))


@router.post("/missions/{mission_id}/kill-switch", response_model=MissionOut, tags=["kill-switch"])
def mission_kill_switch(
    mission_id: uuid.UUID,
    body: KillSwitchIn,
    request: Request,
    current: CurrentUser = Depends(require_permission("kill_switch:toggle")),
    db: Session = Depends(get_db),
) -> MissionOut:
    mission = mission_service.get_mission(db, mission_id)
    policy_service.set_mission_kill_switch(
        db,
        actor_of(current),
        mission,
        active=body.active,
        reason=body.reason,
        context=RequestContext.from_request(request),
    )
    return mission_out(mission, _pending_counts(db).get(mission.id, 0))


# ---------------------------------------------------------------------------- kill switch global


@router.get("/kill-switch", response_model=KillSwitchOut, tags=["kill-switch"])
def get_kill_switch(
    _: CurrentUser = Depends(require_permission("dashboard:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> KillSwitchOut:
    return kill_switch_out(policy_service.kill_switch_state(db, settings))


@router.post("/kill-switch", response_model=KillSwitchOut, tags=["kill-switch"])
def set_kill_switch(
    body: KillSwitchIn,
    request: Request,
    current: CurrentUser = Depends(require_permission("kill_switch:toggle")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> KillSwitchOut:
    state = policy_service.set_global_kill_switch(
        db,
        settings,
        actor_of(current),
        active=body.active,
        reason=body.reason,
        context=RequestContext.from_request(request),
    )
    return kill_switch_out(state)


# ---------------------------------------------------------------------------- policy engine


def _policy_out(db: Session, settings: Settings, mission: Mission | None) -> PolicyOut:
    levels = policy_service.policy_matrix(db, mission.id if mission else None)
    return PolicyOut(
        mission_id=mission.id if mission else None,
        levels=[LevelPolicyOut.model_validate(level, from_attributes=True) for level in levels],
        kill_switch=kill_switch_out(policy_service.kill_switch_state(db, settings)),
        mission_kill_switch=mission.kill_switch if mission else None,
    )


@router.get("/policy", response_model=PolicyOut, tags=["policy"])
def get_policy(
    _: CurrentUser = Depends(require_permission("settings:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    mission_id: uuid.UUID | None = None,
) -> PolicyOut:
    mission = mission_service.get_mission(db, mission_id) if mission_id else None
    return _policy_out(db, settings, mission)


@router.put("/policy/{risk_level}", response_model=PolicyOut, tags=["policy"])
def update_policy(
    risk_level: Literal["R0", "R1", "R2", "R3", "R4", "R5"],
    body: PolicyUpdate,
    request: Request,
    current: CurrentUser = Depends(require_permission("settings:manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PolicyOut:
    mission = mission_service.get_mission(db, body.mission_id) if body.mission_id else None
    policy_service.update_policy(
        db,
        actor_of(current),
        risk_level_code=risk_level,
        mode=body.mode,
        mission=mission,
        note=body.note,
        context=RequestContext.from_request(request),
    )
    return _policy_out(db, settings, mission)


@router.post("/policy/evaluate", response_model=PolicyEvaluateOut, tags=["policy"])
def evaluate_policy(
    body: PolicyEvaluateIn,
    _: CurrentUser = Depends(require_permission("settings:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PolicyEvaluateOut:
    """Simulasi (dry-run): tidak mencatat permintaan tindakan apa pun."""
    mission = mission_service.get_mission(db, body.mission_id) if body.mission_id else None
    decision = policy_service.evaluate(db, settings, risk_level_code=body.risk_level, mission=mission)
    return PolicyEvaluateOut.model_validate(decision, from_attributes=True)


# ---------------------------------------------------------------------------- action requests


def _action_out(row: ActionRequest, names: dict[uuid.UUID, str]) -> ActionRequestOut:
    return ActionRequestOut(
        id=row.id,
        mission_id=row.mission_id,
        mission_name=names.get(row.mission_id) if row.mission_id else None,
        risk_level=row.risk_level,  # type: ignore[arg-type]
        action_type=row.action_type,
        summary=row.summary,
        requested_by_type=row.requested_by_type,
        requested_by_label=row.requested_by_label,
        status=row.status,  # type: ignore[arg-type]
        policy_reason=row.policy_reason,
        decided_at=row.decided_at,
        decision_note=row.decision_note,
        created_at=row.created_at,
    )


@router.get("/action-requests", response_model=list[ActionRequestOut], tags=["policy"])
def list_action_requests(
    _: CurrentUser = Depends(require_permission("missions:read")),
    db: Session = Depends(get_db),
    status_filter: str | None = Query(
        default=None, alias="status", pattern="^(allowed|pending|blocked|approved|rejected|cancelled)$"
    ),
    mission_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ActionRequestOut]:
    stmt = select(ActionRequest).order_by(ActionRequest.created_at.desc()).limit(limit)
    if status_filter:
        stmt = stmt.where(ActionRequest.status == status_filter)
    if mission_id:
        stmt = stmt.where(ActionRequest.mission_id == mission_id)
    rows = list(db.scalars(stmt))
    names = dict(db.execute(select(Mission.id, Mission.name)).all())
    return [_action_out(r, names) for r in rows]


@router.post("/action-requests/{request_id}/decision", response_model=ActionRequestOut, tags=["policy"])
def decide_action_request(
    request_id: uuid.UUID,
    body: ActionDecisionIn,
    request: Request,
    current: CurrentUser = Depends(require_permission("approval:decide")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ActionRequestOut:
    row = policy_service.decide(
        db,
        settings,
        actor_of(current),
        request_id,
        approve=body.decision == "approve",
        note=body.note,
        context=RequestContext.from_request(request),
    )
    # run yang menunggu approval ini dilanjutkan (approve) atau dibatalkan (reject)
    from backend.app.services.orchestration import on_action_decided

    on_action_decided(db, settings, row, actor_of(current))
    names = dict(db.execute(select(Mission.id, Mission.name)).all())
    return _action_out(row, names)


# ---------------------------------------------------------------------------- settings


def _settings_out(db: Session, settings: Settings, current: CurrentUser) -> SettingsOut:
    effective = runtime_settings.effective_settings(db, settings)
    editable = [
        SettingOut(
            key=key,
            label=item.definition.label,
            description=item.definition.description,
            kind=item.definition.kind,
            group=item.definition.group,
            value=item.value,
            env_value=item.env_value,
            source=item.source,
            minimum=item.definition.minimum,
            maximum=item.definition.maximum,
            nullable=item.definition.nullable,
            permission=item.definition.permission,
            can_edit=current.has(item.definition.permission),
        )
        for key, item in effective.items()
    ]
    locked = [
        ReadOnlySetting(
            key="require_manager_review_before_upload",
            label="Review Manager wajib sebelum upload",
            value=settings.require_manager_review_before_upload,
            note="Terkunci true. Aplikasi menolak start bila diubah.",
            locked=True,
        ),
        ReadOnlySetting(
            key="allow_unapproved_publish",
            label="Izinkan publikasi tanpa approval",
            value=settings.allow_unapproved_publish,
            note="Terkunci false. Aplikasi menolak start bila diubah.",
            locked=True,
        ),
        ReadOnlySetting(
            key="brain_require_review_for_policy_notes",
            label="Catatan aturan/policy Brain hanya diubah Manager",
            value=settings.brain_require_review_for_policy_notes,
            note="Terkunci true.",
            locked=True,
        ),
        ReadOnlySetting(
            key="r3_r5_floor",
            label="R3 (Publish) & R5 (Critical) selalu butuh approval Manager",
            value=True,
            note="Ditegakkan Policy Engine dan constraint database.",
            locked=True,
        ),
    ]
    environment = [
        ReadOnlySetting(
            key="publishing_enabled",
            label="Publishing",
            value=settings.publishing_enabled,
            note="Diatur di .env (PUBLISHING_ENABLED). Adapter platform dibangun di Phase 8.",
        ),
        ReadOnlySetting(
            key="auto_upload_after_approval",
            label="Auto upload setelah approval",
            value=settings.auto_upload_after_approval,
            note="Diatur di .env.",
        ),
        ReadOnlySetting(
            key="autonomy_default_mode", label="Mode otonomi bawaan", value=settings.autonomy_default_mode
        ),
        ReadOnlySetting(key="app_timezone", label="Zona waktu", value=settings.app_timezone),
        ReadOnlySetting(key="app_language", label="Bahasa", value=settings.app_language),
        ReadOnlySetting(key="brain_vault_path", label="Lokasi vault Brain", value=str(settings.brain_path)),
        ReadOnlySetting(
            key="brain_git_versioning", label="Versi Git vault Brain", value=settings.brain_git_versioning
        ),
        ReadOnlySetting(key="storage_path", label="Lokasi storage", value=str(settings.storage_root)),
    ]
    providers = [
        ReadOnlySetting(
            key=f"{name}_provider",
            label=label,
            value=getattr(settings, f"{name}_provider"),
            note="MOCK — tanpa biaya, tidak terhubung ke layanan nyata."
            if getattr(settings, f"{name}_provider") == "mock"
            else provider_status(name, getattr(settings, f"{name}_provider")).detail
            if name == "tts"
            else "Kredensial disimpan di backend, tidak pernah dikirim ke dashboard.",
        )
        for name, label in (
            ("ai", "AI / LLM"),
            ("embedding", "Embedding"),
            ("search", "Search"),
            ("tts", "Text-to-Speech"),
            ("image", "Image"),
            ("video", "Video"),
        )
    ]
    return SettingsOut(editable=editable, locked=locked, environment=environment, providers=providers)


@router.get("/settings", response_model=SettingsOut, tags=["settings"])
def get_settings_view(
    current: CurrentUser = Depends(require_permission("settings:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SettingsOut:
    return _settings_out(db, settings, current)


@router.patch("/settings", response_model=SettingsOut, tags=["settings"])
def update_settings(
    body: SettingsUpdate,
    request: Request,
    current: CurrentUser = Depends(require_permission("settings:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SettingsOut:
    """Permission per kunci diperiksa di service (settings:manage / budget:manage)."""
    runtime_settings.update_settings(
        db,
        settings,
        actor_of(current),
        body.values,
        reset=body.reset,
        context=RequestContext.from_request(request),
    )
    return _settings_out(db, settings, current)


# --- Provider AI (key diisi dari Settings, disimpan terenkripsi di backend) ---


class AIProviderUpdate(BaseModel):
    api_key: str | None = Field(default=None, max_length=512)
    clear_key: bool = False
    gemini_prices: dict[str, tuple[float, float]] | None = None
    ollama_base_url: str | None = Field(default=None, max_length=300)


class AIProviderTest(BaseModel):
    #: Key yang baru diketik (belum disimpan). Kosong = pakai key yang tersimpan / .env.
    api_key: str | None = Field(default=None, max_length=512)
    ollama_base_url: str | None = Field(default=None, max_length=300)


class DetectedModel(BaseModel):
    id: str
    label: str
    priced: bool | None


class AIProviderTestResult(BaseModel):
    ok: bool
    message: str
    models: list[DetectedModel] = []


@router.get("/settings/ai-providers", tags=["settings"])
def get_ai_providers(
    _: CurrentUser = Depends(require_permission("settings:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Status kredensial per provider. Key TIDAK PERNAH dikirim — hanya 'tersimpan' + 4 karakter terakhir."""
    return ai_credentials.view(db, settings)


@router.put("/settings/ai-providers/{provider}", tags=["settings"])
def update_ai_provider(
    provider: str,
    body: AIProviderUpdate,
    request: Request,
    current: CurrentUser = Depends(require_permission("settings:manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return ai_credentials.update(
        db,
        settings,
        actor_of(current),
        provider,
        api_key=body.api_key,
        clear_key=body.clear_key,
        gemini_prices=body.gemini_prices,
        ollama_base_url=body.ollama_base_url,
        context=RequestContext.from_request(request),
    )


@router.post("/settings/ai-providers/{provider}/test", response_model=AIProviderTestResult, tags=["settings"])
def test_ai_provider(
    provider: str,
    body: AIProviderTest,
    _: CurrentUser = Depends(require_permission("settings:manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AIProviderTestResult:
    """Uji key lewat DAFTAR MODEL (gratis, tanpa token). Hasilnya disimpan untuk form karyawan."""
    if provider not in DETECTABLE_PROVIDERS:
        raise ValidationFailed(f"Provider '{provider}' tidak mendukung test.")
    config = llm_config(settings, ai_credentials.read_overrides(db, settings))
    if body.api_key and body.api_key.strip():
        config = replace(config, **{f"{provider}_api_key": body.api_key.strip()})
    if provider == "ollama" and body.ollama_base_url and body.ollama_base_url.strip():
        config = replace(config, ollama_base_url=body.ollama_base_url.strip())
    try:
        models = list_models(provider, config)
    except ProviderError as exc:
        return AIProviderTestResult(ok=False, message=str(exc))
    detected = [DetectedModel(id=m.id, label=m.label, priced=m.priced) for m in models]
    ai_credentials.save_detected_models(db, provider, [d.model_dump() for d in detected])
    if not detected:
        message = "Terhubung, tetapi tidak ada model yang bisa dipakai."
        if provider == "ollama":
            message += " Unduh model dulu, mis.: ollama pull <nama-model>."
        return AIProviderTestResult(ok=True, message=message)
    return AIProviderTestResult(
        ok=True, message=f"Terhubung. {len(detected)} model terdeteksi.", models=detected
    )
