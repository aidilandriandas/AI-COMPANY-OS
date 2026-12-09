"""Workflow Studio: lihat & ubah workflow aktif misi (tahap, agent per tahap, langkah, retry).

Batasan yang tidak dapat diubah dari studio:
* tingkat risiko tahap tidak boleh DITURUNKAN di bawah baseline (hanya boleh dinaikkan);
* tahap baseline berisiko R3+ (review/approval Manager, publish, deploy) tidak dapat dihapus.
  Baseline = workflow Mission Plan yang terakhir di-approve Manager (atau bawaan template bila belum ada);
* langkah wajib diawali `context` (baca Brain) dan diakhiri `handoff` (write-back).
Run yang sedang berjalan memakai salinan langkahnya sendiri; perubahan berlaku untuk run berikutnya.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.orchestrator.steps import (
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_STEPS,
    MAX_ATTEMPTS_LIMIT,
    STEP_LIBRARY,
    StepConfigError,
    validate_steps,
)
from ai_engine.workflows.builtin import BUILTIN_WORKFLOWS
from backend.app.core.config import Settings
from backend.app.models import AiEmployee, Mission, MissionPlan
from backend.app.policy.rules import RISK_LEVELS
from backend.app.realtime.events import emit
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.brain.service import BrainActor, BrainError, BrainNotFound, BrainService
from backend.app.services.errors import ConflictError, ValidationFailed
from backend.app.services.policy import PolicyActor
from backend.app.services.tasks import RISK_ORDER
from brain_engine.security.secret_scanner import scan_text

KEY_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_STAGES = 30


@dataclass
class WorkflowView:
    mission: Mission
    stages: list[dict[str, Any]]
    defaults: list[dict[str, Any]]
    locked: dict[str, str]
    roles: list[str]


def baseline(db: Session, mission: Mission) -> list[dict[str, Any]]:
    plan = db.scalar(
        select(MissionPlan)
        .where(MissionPlan.mission_id == mission.id, MissionPlan.status == "approved")
        .order_by(MissionPlan.version.desc())
    )
    if plan is not None and isinstance(plan.plan.get("workflow"), list):
        return list(plan.plan["workflow"])
    template = mission.template
    if template is None:
        return []
    return list(template.workflow or BUILTIN_WORKFLOWS.get(template.key, []))


def locked_stages(stages: list[dict[str, Any]]) -> dict[str, str]:
    """key → risiko minimum, untuk tahap baseline R3+ yang tidak boleh dihapus."""
    return {
        s["key"]: s.get("risk_level", "R1")
        for s in stages
        if RISK_ORDER.get(s.get("risk_level", "R1"), 0) >= RISK_ORDER["R3"]
    }


def _normalized(stage: dict[str, Any]) -> dict[str, Any]:
    return {
        "key": stage.get("key", ""),
        "name": stage.get("name", ""),
        "roles": list(stage.get("roles", [])),
        "risk_level": stage.get("risk_level", "R1"),
        "note": stage.get("note", ""),
        "max_attempts": int(stage.get("max_attempts", DEFAULT_MAX_ATTEMPTS)),
        "steps": list(stage.get("steps") or DEFAULT_STEPS),
    }


def view(db: Session, mission: Mission) -> WorkflowView:
    roles = sorted(
        {
            e.template.key
            for e in db.scalars(select(AiEmployee).where(AiEmployee.mission_id == mission.id))
            if e.template is not None
        }
    )
    base = baseline(db, mission)
    return WorkflowView(
        mission=mission,
        stages=[_normalized(s) for s in mission.workflow or []],
        defaults=[_normalized(s) for s in base],
        locked=locked_stages(base),
        roles=roles,
    )


def step_library() -> list[dict[str, str]]:
    return [dict(s) for s in STEP_LIBRARY.values()]  # type: ignore[arg-type]


def update_workflow(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    mission: Mission,
    stages: list[dict[str, Any]],
    *,
    base_version: int,
    context: RequestContext | None = None,
) -> WorkflowView:
    require_human(
        actor,
        "missions:manage",
        "workflow.update",
        resource_type="mission",
        resource_id=mission.id,
        context=context,
    )
    if mission.status in ("completed", "archived"):
        raise ConflictError(f"Workflow misi berstatus '{mission.status}' tidak dapat diubah.")
    if base_version != mission.workflow_version:
        raise ConflictError(
            "Workflow sudah diubah di tempat lain. Muat ulang sebelum menyimpan.",
            current_version=mission.workflow_version,
        )
    if not stages:
        raise ValidationFailed("Workflow minimal punya satu tahap.")
    if len(stages) > MAX_STAGES:
        raise ValidationFailed(f"Maksimal {MAX_STAGES} tahap.")
    base = baseline(db, mission)
    defaults = {s["key"]: s for s in base}
    locked = locked_stages(base)
    known_roles = set(view(db, mission).roles)
    clean: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in stages:
        key = str(raw.get("key", "")).strip().lower()
        name = str(raw.get("name", "")).strip()
        if not KEY_RE.match(key) or len(key) > 64:
            raise ValidationFailed(f"Kunci tahap tidak valid: '{key}' (huruf kecil, angka, tanda hubung).")
        if key in seen:
            raise ValidationFailed(f"Kunci tahap '{key}' dipakai lebih dari sekali.")
        seen.add(key)
        if not name:
            raise ValidationFailed(f"Nama tahap '{key}' wajib diisi.")
        risk = str(raw.get("risk_level", "R1"))
        if risk not in RISK_LEVELS:
            raise ValidationFailed(f"Tingkat risiko tidak dikenal pada tahap '{key}': {risk}.")
        floor = defaults.get(key, {}).get("risk_level")
        if floor and RISK_ORDER[risk] < RISK_ORDER[floor]:
            raise ValidationFailed(
                f"Risiko tahap '{name}' tidak boleh diturunkan di bawah {floor} (bawaan template).",
                stage=key,
            )
        roles = [str(r) for r in raw.get("roles", [])]
        unknown = [r for r in roles if r not in known_roles]
        if unknown:
            raise ValidationFailed(
                f"Peran tanpa AI Employee di misi ini pada tahap '{name}': {', '.join(unknown)}.", stage=key
            )
        try:
            steps = validate_steps([str(s) for s in raw.get("steps") or DEFAULT_STEPS])
        except StepConfigError as exc:
            raise ValidationFailed(f"Tahap '{name}': {exc}", stage=key) from exc
        try:
            attempts = int(raw.get("max_attempts", DEFAULT_MAX_ATTEMPTS))
        except (TypeError, ValueError) as exc:
            raise ValidationFailed(f"Jumlah percobaan tahap '{name}' harus angka.") from exc
        if not 1 <= attempts <= MAX_ATTEMPTS_LIMIT:
            raise ValidationFailed(f"Jumlah percobaan tahap '{name}' harus 1–{MAX_ATTEMPTS_LIMIT}.")
        note = str(raw.get("note", "")).strip()[:500]
        clean.append(
            {
                "key": key,
                "name": name[:128],
                "roles": roles,
                "risk_level": risk,
                "note": note,
                "max_attempts": attempts,
                "steps": steps,
            }
        )
    missing = [k for k in locked if k not in seen]
    if missing:
        raise ValidationFailed(
            "Tahap wajib tidak dapat dihapus: " + ", ".join(defaults[k]["name"] for k in missing) + ".",
            locked=missing,
        )
    blob = "\n".join(f"{s['name']}\n{s['note']}" for s in clean)
    if scan_text(blob, settings.secret_values()):
        raise ValidationFailed("Workflow tampak berisi rahasia (API key/token).")
    before = len(mission.workflow or [])
    mission.workflow = clean
    mission.workflow_version += 1
    db.commit()
    note_path = _write_note(db, settings, actor, mission, context)
    audit(
        actor,
        "workflow.update",
        resource_type="mission",
        resource_id=mission.id,
        details={
            "version": mission.workflow_version,
            "stages_before": before,
            "stages_after": len(clean),
            "brain_note": note_path,
        },
        context=context,
    )
    emit(
        db,
        "workflow.updated",
        f"Workflow '{mission.name}' diperbarui ke versi {mission.workflow_version} ({len(clean)} tahap).",
        mission_id=mission.id,
        actor_label=actor.label,
        data={"version": mission.workflow_version},
    )
    return view(db, mission)


def _write_note(
    db: Session, settings: Settings, actor: PolicyActor, mission: Mission, context: RequestContext | None
) -> str:
    path = f"01-missions/{mission.slug}/workflow.md"
    rows = "\n".join(
        f"| {i + 1} | {s['name']} | {s['risk_level']} | {', '.join(s['roles']) or '— (Manager)'} | "
        f"{' → '.join(s['steps'])} | {s['max_attempts']} |"
        for i, s in enumerate(mission.workflow)
    )
    content = f"""---
type: mission
mission: {mission.slug}
tags: [workflow]
---

# Workflow {mission.name} — versi {mission.workflow_version}

Diubah {actor.label} lewat Workflow Studio. Status runtime ada di Production Monitor.

| # | Tahap | Risiko | Peran | Langkah | Maks. percobaan |
|---|---|---|---|---|---|
{rows}
"""
    brain = BrainService(settings)
    try:
        try:
            base: str | None = brain.read_note(db, path).content_hash
        except BrainNotFound:
            base = None
        brain.write_note(
            db,
            BrainActor(kind="human", label=actor.label, user_id=actor.user_id),
            path,
            content,
            base_hash=base,
            message=f"workflow {mission.slug} v{mission.workflow_version}",
            context=context,
        )
        return path
    except BrainError:
        return "failed"
