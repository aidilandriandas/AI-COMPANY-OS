"""Policy Engine: evaluasi tindakan R0–R5, override policy, Kill Switch, keputusan Manager.

Aturan keamanan yang ditegakkan di sini (bukan di frontend):

1. Kill Switch (global dari `.env`/dashboard, atau per misi) memblokir R2–R5 seketika dan
   membatalkan permintaan R2–R5 yang masih menunggu.
2. R3 dan R5 tidak pernah otomatis, apa pun isi database (lihat `policy.rules`).
3. Hanya akun manusia dengan permission yang tepat yang boleh mengubah policy, mematikan
   Kill Switch, atau memberi keputusan. AI Employee / sistem tidak pernah bisa.
4. Setiap perubahan & keputusan dicatat di audit log.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import ActionRequest, AutonomyPolicy, Mission, SystemSetting
from backend.app.policy.rules import (
    MODE_TO_OUTCOME,
    RISK_LEVELS,
    Outcome,
    PolicyRuleError,
    enforce_floor,
    risk_level,
    validate_mode_change,
)
from backend.app.services.audit import RequestContext, record_event, sanitize_details
from backend.app.services.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailed

KILL_SWITCH_KEY = "kill_switch"
INACTIVE_MISSION_STATUSES = frozenset({"paused", "completed", "archived"})
KILL_SWITCH_LEVELS = frozenset(code for code, d in RISK_LEVELS.items() if d.stopped_by_kill_switch)


@dataclass(frozen=True)
class PolicyActor:
    """Pelaku tindakan. AI Employee memakai kind="agent" dan TIDAK punya permission manusia."""

    kind: Literal["human", "agent", "system"]
    label: str
    user_id: uuid.UUID | None = None
    permissions: frozenset[str] = field(default_factory=frozenset)

    @property
    def audit_type(self) -> Literal["user", "agent", "system"]:
        return "user" if self.kind == "human" else self.kind

    def is_human_with(self, permission: str) -> bool:
        return self.kind == "human" and self.user_id is not None and permission in self.permissions


def _now() -> datetime:
    return datetime.now(UTC)


def _audit(
    actor: PolicyActor,
    action: str,
    outcome: Literal["success", "failure", "denied"],
    *,
    resource_type: str,
    resource_id: str | uuid.UUID | None,
    details: dict[str, Any],
    context: RequestContext | None,
) -> None:
    record_event(
        action=action,
        outcome=outcome,
        actor_type=actor.audit_type,
        actor_id=actor.user_id,
        actor_label=actor.label,
        resource_type=resource_type,
        resource_id=resource_id,
        context=context,
        details=details,
    )


def _deny(
    actor: PolicyActor,
    action: str,
    message: str,
    *,
    resource_type: str,
    resource_id: str | uuid.UUID | None,
    context: RequestContext | None,
) -> ForbiddenError:
    _audit(
        actor,
        action,
        "denied",
        resource_type=resource_type,
        resource_id=resource_id,
        details={"reason": message, "actor_kind": actor.kind},
        context=context,
    )
    return ForbiddenError(message)


# ---------------------------------------------------------------------------- kill switch


@dataclass(frozen=True)
class KillSwitchState:
    active: bool
    env_forced: bool
    reason: str
    changed_at: str | None
    changed_by: str | None


def kill_switch_state(db: Session, settings: Settings) -> KillSwitchState:
    row = db.get(SystemSetting, KILL_SWITCH_KEY)
    value: dict[str, Any] = row.value if row and isinstance(row.value, dict) else {}
    stored = bool(value.get("active", False))
    return KillSwitchState(
        active=settings.kill_switch or stored,
        env_forced=settings.kill_switch,
        reason="KILL_SWITCH=true di .env"
        if settings.kill_switch and not stored
        else str(value.get("reason", "")),
        changed_at=value.get("changed_at"),
        changed_by=value.get("changed_by"),
    )


def _cancel_pending(db: Session, mission_id: uuid.UUID | None, reason: str) -> int:
    stmt = (
        update(ActionRequest)
        .where(ActionRequest.status == "pending", ActionRequest.risk_level.in_(KILL_SWITCH_LEVELS))
        .values(status="cancelled", decision_note=reason, decided_at=_now(), updated_at=_now())
    )
    if mission_id is not None:
        stmt = stmt.where(ActionRequest.mission_id == mission_id)
    return db.execute(stmt).rowcount or 0  # type: ignore[attr-defined]


def _check_kill_switch_permission(
    actor: PolicyActor,
    active: bool,
    resource_type: str,
    resource_id: str | uuid.UUID | None,
    context: RequestContext | None,
) -> None:
    if active:
        # Mengaktifkan = tindakan pengaman: Manager, atau sistem (mis. Budget Engine) boleh.
        if actor.kind == "agent":
            # AI Employee tidak mengendalikan Kill Switch sama sekali (cegah penyalahgunaan/DoS).
            raise _deny(
                actor,
                "kill_switch.activate",
                "AI Employee tidak boleh mengendalikan Kill Switch.",
                resource_type=resource_type,
                resource_id=resource_id,
                context=context,
            )
        if actor.kind == "human" and not actor.is_human_with("kill_switch:toggle"):
            raise _deny(
                actor,
                "kill_switch.activate",
                "Anda tidak memiliki izin Kill Switch.",
                resource_type=resource_type,
                resource_id=resource_id,
                context=context,
            )
        return
    if not actor.is_human_with("kill_switch:toggle"):
        raise _deny(
            actor,
            "kill_switch.deactivate",
            "Hanya Manager (manusia) yang boleh mematikan Kill Switch.",
            resource_type=resource_type,
            resource_id=resource_id,
            context=context,
        )


def set_global_kill_switch(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    *,
    active: bool,
    reason: str,
    context: RequestContext | None = None,
) -> KillSwitchState:
    reason = reason.strip()
    _check_kill_switch_permission(actor, active, "kill_switch", "global", context)
    if not active and settings.kill_switch:
        raise ConflictError(
            "Kill Switch dikunci ON oleh KILL_SWITCH=true di .env. "
            "Ubah .env lalu restart backend untuk mematikannya."
        )
    if active and not reason:
        raise ValidationFailed("Tulis alasan mengaktifkan Kill Switch.")
    previous = kill_switch_state(db, settings)
    value = {"active": active, "reason": reason, "changed_at": _now().isoformat(), "changed_by": actor.label}
    row = db.get(SystemSetting, KILL_SWITCH_KEY)
    if row is None:
        db.add(SystemSetting(key=KILL_SWITCH_KEY, value=value, updated_by=actor.user_id))
    else:
        row.value = value
        row.updated_by = actor.user_id
    cancelled = _cancel_pending(db, None, f"Dibatalkan Kill Switch global: {reason}") if active else 0
    db.commit()
    _audit(
        actor,
        "kill_switch.activate" if active else "kill_switch.deactivate",
        "success",
        resource_type="kill_switch",
        resource_id="global",
        details={"reason": reason, "was_active": previous.active, "cancelled_requests": cancelled},
        context=context,
    )
    return kill_switch_state(db, settings)


def set_mission_kill_switch(
    db: Session,
    actor: PolicyActor,
    mission: Mission,
    *,
    active: bool,
    reason: str,
    context: RequestContext | None = None,
) -> Mission:
    reason = reason.strip()
    _check_kill_switch_permission(actor, active, "mission", mission.id, context)
    if active and not reason:
        raise ValidationFailed("Tulis alasan mengaktifkan Kill Switch misi.")
    was = mission.kill_switch
    mission.kill_switch = active
    mission.kill_switch_reason = reason if active else ""
    mission.kill_switch_changed_at = _now()
    cancelled = (
        _cancel_pending(db, mission.id, f"Dibatalkan Kill Switch misi {mission.slug}: {reason}")
        if active
        else 0
    )
    db.commit()
    _audit(
        actor,
        "mission.kill_switch.activate" if active else "mission.kill_switch.deactivate",
        "success",
        resource_type="mission",
        resource_id=mission.id,
        details={"slug": mission.slug, "reason": reason, "was_active": was, "cancelled_requests": cancelled},
        context=context,
    )
    return mission


# ---------------------------------------------------------------------------- policies


@dataclass(frozen=True)
class LevelPolicy:
    code: str
    name: str
    examples: str
    default_mode: str
    global_mode: str | None
    mission_mode: str | None
    effective_mode: str
    source: Literal["default", "global", "mission"]
    locked: bool
    locked_reason: str
    stopped_by_kill_switch: bool


def _overrides(db: Session, mission_id: uuid.UUID | None) -> tuple[dict[str, str], dict[str, str]]:
    rows = db.scalars(
        select(AutonomyPolicy).where(
            (AutonomyPolicy.mission_id.is_(None)) | (AutonomyPolicy.mission_id == mission_id)
            if mission_id is not None
            else AutonomyPolicy.mission_id.is_(None)
        )
    )
    global_modes: dict[str, str] = {}
    mission_modes: dict[str, str] = {}
    for row in rows:
        (global_modes if row.mission_id is None else mission_modes)[row.risk_level] = row.mode
    return global_modes, mission_modes


def policy_matrix(db: Session, mission_id: uuid.UUID | None = None) -> list[LevelPolicy]:
    global_modes, mission_modes = _overrides(db, mission_id)
    result: list[LevelPolicy] = []
    for code, level in RISK_LEVELS.items():
        source: Literal["default", "global", "mission"] = "default"
        mode = level.default_mode
        if code in global_modes:
            mode, source = global_modes[code], "global"
        if code in mission_modes:
            mode, source = mission_modes[code], "mission"
        result.append(
            LevelPolicy(
                code=code,
                name=level.name,
                examples=level.examples,
                default_mode=level.default_mode,
                global_mode=global_modes.get(code),
                mission_mode=mission_modes.get(code),
                effective_mode=enforce_floor(level, mode),
                source=source,
                locked=level.locked,
                locked_reason=level.locked_reason,
                stopped_by_kill_switch=level.stopped_by_kill_switch,
            )
        )
    return result


def update_policy(
    db: Session,
    actor: PolicyActor,
    *,
    risk_level_code: str,
    mode: str | None,
    mission: Mission | None = None,
    note: str = "",
    context: RequestContext | None = None,
) -> list[LevelPolicy]:
    """Ubah (atau reset bila `mode=None`) override policy global / per misi."""
    resource_id = f"{mission.slug if mission else 'global'}:{risk_level_code}"[:64]
    if not actor.is_human_with("settings:manage"):
        # AI CEO / agent mana pun tidak dapat mengubah Policy Engine.
        raise _deny(
            actor,
            "policy.update",
            "Hanya Manager (manusia) yang boleh mengubah Policy Engine.",
            resource_type="policy",
            resource_id=resource_id,
            context=context,
        )
    try:
        level = risk_level(risk_level_code)
        if mode is not None:
            validate_mode_change(level, mode)
    except PolicyRuleError as exc:
        _audit(
            actor,
            "policy.update",
            "denied",
            resource_type="policy",
            resource_id=resource_id,
            details={"reason": str(exc), "requested_mode": mode},
            context=context,
        )
        raise ValidationFailed(str(exc)) from exc
    if mission is not None and mission.status == "archived":
        raise ConflictError("Misi yang sudah diarsipkan tidak dapat diubah.")
    mission_id = mission.id if mission else None
    existing = db.scalar(
        select(AutonomyPolicy).where(
            AutonomyPolicy.risk_level == level.code,
            AutonomyPolicy.mission_id.is_(None)
            if mission_id is None
            else AutonomyPolicy.mission_id == mission_id,
        )
    )
    before = existing.mode if existing else None
    if mode is None:
        if existing is not None:
            db.delete(existing)
    elif existing is None:
        db.add(
            AutonomyPolicy(
                mission_id=mission_id,
                risk_level=level.code,
                mode=mode,
                note=note.strip(),
                updated_by=actor.user_id,
            )
        )
    else:
        existing.mode = mode
        existing.note = note.strip()
        existing.updated_by = actor.user_id
    db.commit()
    _audit(
        actor,
        "policy.update",
        "success",
        resource_type="policy",
        resource_id=resource_id,
        details={"risk_level": level.code, "from": before, "to": mode, "note": note.strip()[:300]},
        context=context,
    )
    return policy_matrix(db, mission_id)


# ---------------------------------------------------------------------------- evaluation


@dataclass(frozen=True)
class PolicyDecision:
    outcome: Outcome
    risk_level: str
    effective_mode: str
    source: str
    reasons: list[str]
    kill_switch_active: bool

    @property
    def reason_text(self) -> str:
        return " ".join(self.reasons)


def evaluate(
    db: Session,
    settings: Settings,
    *,
    risk_level_code: str,
    mission: Mission | None = None,
) -> PolicyDecision:
    try:
        level = risk_level(risk_level_code)
    except PolicyRuleError as exc:
        raise ValidationFailed(str(exc)) from exc
    entry = next(p for p in policy_matrix(db, mission.id if mission else None) if p.code == level.code)
    reasons: list[str] = []
    outcome: Outcome = MODE_TO_OUTCOME[entry.effective_mode]
    if entry.locked:
        reasons.append(f"{level.code} terkunci minimal '{level.floor}': {level.locked_reason}")
    reasons.append(f"Mode {entry.effective_mode} (sumber: {entry.source}).")

    global_ks = kill_switch_state(db, settings)
    kill_active = global_ks.active or bool(mission and mission.kill_switch)
    if level.stopped_by_kill_switch and kill_active:
        outcome = "blocked"
        where = "global" if global_ks.active else f"misi {mission.slug if mission else ''}"
        reasons.insert(0, f"Kill Switch {where} aktif: tindakan R2–R5 dihentikan.")
    if mission is not None and level.code != "R0" and mission.status in INACTIVE_MISSION_STATUSES:
        outcome = "blocked"
        reasons.insert(0, f"Misi berstatus {mission.status}: hanya tindakan baca (R0) yang diizinkan.")
    return PolicyDecision(
        outcome=outcome,
        risk_level=level.code,
        effective_mode=entry.effective_mode,
        source=entry.source,
        reasons=reasons,
        kill_switch_active=kill_active,
    )


_OUTCOME_TO_STATUS = {"allowed": "allowed", "requires_approval": "pending", "blocked": "blocked"}


def request_action(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    *,
    risk_level_code: str,
    action_type: str,
    summary: str,
    mission: Mission | None = None,
    payload: dict[str, Any] | None = None,
    context: RequestContext | None = None,
) -> ActionRequest:
    """Titik masuk untuk AI Employee / workflow (Phase 5–6): evaluasi + catat keputusan."""
    decision = evaluate(db, settings, risk_level_code=risk_level_code, mission=mission)
    request = ActionRequest(
        mission_id=mission.id if mission else None,
        risk_level=decision.risk_level,
        action_type=action_type.strip()[:64] or "unknown",
        summary=summary.strip()[:2000],
        payload=sanitize_details(payload),
        requested_by_type="user" if actor.kind == "human" else actor.kind,
        requested_by_label=actor.label[:128],
        status=_OUTCOME_TO_STATUS[decision.outcome],
        policy_reason=decision.reason_text[:2000],
    )
    db.add(request)
    db.commit()
    _audit(
        actor,
        "policy.evaluate",
        "denied" if decision.outcome == "blocked" else "success",
        resource_type="action_request",
        resource_id=request.id,
        details={
            "risk_level": decision.risk_level,
            "action_type": request.action_type,
            "status": request.status,
            "mission": mission.slug if mission else None,
        },
        context=context,
    )
    return request


def decide(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    request_id: uuid.UUID,
    *,
    approve: bool,
    note: str = "",
    context: RequestContext | None = None,
) -> ActionRequest:
    action = "action_request.approve" if approve else "action_request.reject"
    if not actor.is_human_with("approval:decide"):
        # AI CEO / AI Employee mana pun tidak dapat menyetujui tindakan.
        raise _deny(
            actor,
            action,
            "Hanya Manager (manusia) yang boleh memberi keputusan approval.",
            resource_type="action_request",
            resource_id=request_id,
            context=context,
        )
    request = db.scalar(select(ActionRequest).where(ActionRequest.id == request_id).with_for_update())
    if request is None:
        raise NotFoundError("Permintaan tindakan tidak ditemukan.")
    if request.status != "pending":
        raise ConflictError(f"Permintaan ini sudah berstatus '{request.status}'.")
    if request.risk_level == "R3" and approve:
        raise ConflictError(
            "Tindakan R3 (publikasi) hanya dapat di-approve lewat Approval Center dengan Review Package "
            "lengkap (Phase 8)."
        )
    mission = db.get(Mission, request.mission_id) if request.mission_id else None
    if approve:
        current = evaluate(db, settings, risk_level_code=request.risk_level, mission=mission)
        if current.outcome == "blocked":
            raise ConflictError("Tidak dapat di-approve saat ini: " + current.reason_text)
    request.status = "approved" if approve else "rejected"
    request.decided_by = actor.user_id
    request.decided_at = _now()
    request.decision_note = note.strip()[:2000]
    db.commit()
    _audit(
        actor,
        action,
        "success",
        resource_type="action_request",
        resource_id=request.id,
        details={"risk_level": request.risk_level, "action_type": request.action_type, "note": note[:300]},
        context=context,
    )
    return request
