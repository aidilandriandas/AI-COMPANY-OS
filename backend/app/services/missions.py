"""Mission Core: membuat, mengubah, dan mengelola siklus hidup misi.

Status (MASTER PROMPT §4.2): draft → planning → waiting_approval → running ⇄ paused → completed → archived.
`planning` & `waiting_approval` diisi Mission Builder / AI CEO (Phase 5). Di Phase 4 Manager dapat
menjalankan misi langsung; status `running` belum menjalankan agent apa pun (orchestration Phase 6).
Setiap misi punya folder sendiri di Brain: `01-missions/<slug>/mission.md`.
"""

from __future__ import annotations

import logging
import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import Mission, MissionKpi, MissionTemplate
from backend.app.services.audit import RequestContext, record_event
from backend.app.services.brain.service import BrainActor, BrainConflict, BrainError, BrainService
from backend.app.services.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailed
from backend.app.services.policy import PolicyActor
from brain_engine.security.secret_scanner import scan_text

logger = logging.getLogger(__name__)

StatusAction = Literal["start", "pause", "complete", "archive"]

TRANSITIONS: dict[str, tuple[frozenset[str], str]] = {
    "start": (frozenset({"draft", "waiting_approval", "paused"}), "running"),
    "pause": (frozenset({"running"}), "paused"),
    "complete": (frozenset({"running", "paused"}), "completed"),
    "archive": (frozenset({"draft", "planning", "waiting_approval", "paused", "completed"}), "archived"),
}
ACTION_LABELS = {
    "start": "menjalankan",
    "pause": "menjeda",
    "complete": "menyelesaikan",
    "archive": "mengarsipkan",
}
_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


@dataclass
class KpiInput:
    name: str
    target_value: Decimal
    unit: str = ""
    period: str = "total"


@dataclass
class MissionInput:
    name: str
    goal: str
    kpis: list[KpiInput]
    budget_daily: Decimal | None = None
    budget_monthly: Decimal | None = None
    budget_total: Decimal | None = None


def slugify(text: str, max_length: int = 48) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug[:max_length].strip("-") or "misi"


def _unique_slug(db: Session, base: str) -> str:
    taken = set(db.scalars(select(Mission.slug).where(Mission.slug.like(f"{base}%"))))
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


def _require(
    actor: PolicyActor, permission: str, action: str, resource_id: Any, context: RequestContext | None
) -> None:
    if actor.is_human_with(permission):
        return
    record_event(
        action=action,
        outcome="denied",
        actor_type=actor.audit_type,
        actor_id=actor.user_id,
        actor_label=actor.label,
        resource_type="mission",
        resource_id=resource_id,
        context=context,
        details={"missing_permissions": [permission], "actor_kind": actor.kind},
    )
    raise ForbiddenError("Hanya Manager yang boleh mengelola misi.")


def _validate(data: MissionInput, settings: Settings) -> None:
    if not data.name.strip():
        raise ValidationFailed("Nama misi wajib diisi.")
    if not data.goal.strip():
        raise ValidationFailed("Tujuan misi wajib diisi.")
    text = "\n".join([data.name, data.goal, *(k.name for k in data.kpis)])
    findings = scan_text(text, settings.secret_values())
    if findings:
        raise ValidationFailed(
            "Teks misi tampak berisi rahasia (API key/token). "
            "Rahasia tidak boleh disimpan di misi atau Brain.",
            findings=[{"kind": f.kind, "line": f.line} for f in findings],
        )
    names = [k.name.strip().lower() for k in data.kpis]
    if len(names) != len(set(names)):
        raise ValidationFailed("Nama KPI tidak boleh ganda.")


def _apply(mission: Mission, data: MissionInput) -> None:
    mission.name = data.name.strip()
    mission.goal = data.goal.strip()
    mission.budget_daily = data.budget_daily
    mission.budget_monthly = data.budget_monthly
    mission.budget_total = data.budget_total
    previous = {k.name.strip().lower(): k for k in mission.kpis}
    new_kpis: list[MissionKpi] = []
    for order, item in enumerate(data.kpis):
        old = previous.get(item.name.strip().lower())
        kpi = old or MissionKpi()
        kpi.name = item.name.strip()
        kpi.target_value = item.target_value
        kpi.unit = item.unit.strip()
        kpi.period = item.period
        kpi.sort_order = order
        new_kpis.append(kpi)
    mission.kpis = new_kpis


def _money(value: Decimal | None) -> str:
    return "tanpa batas" if value is None else f"{value} USD"


def mission_note(mission: Mission, template: MissionTemplate | None) -> str:
    kpi_lines = (
        "\n".join(f"- {k.name}: {k.target_value.normalize():f} {k.unit} ({k.period})" for k in mission.kpis)
        or "- (belum ada KPI)"
    )
    departments = ""
    if template and template.departments:
        rows = "\n".join(f"- **{d['name']}**: {', '.join(d.get('roles', []))}" for d in template.departments)
        departments = f"\n## Struktur dari template (dibuat mulai Phase 5)\n\n{rows}\n"
    return f"""---
type: mission
mission: {mission.slug}
tags: [mission]
---

# {mission.name}

> Catatan misi dibuat otomatis oleh Mission Center. Status & KPI terkini ada di dashboard
> (database); catatan ini konteks permanen untuk AI CEO dan AI Employees.

## Tujuan

{mission.goal}

## KPI

{kpi_lines}

## Anggaran

- Harian: {_money(mission.budget_daily)}
- Bulanan: {_money(mission.budget_monthly)}
- Total: {_money(mission.budget_total)}

## Template

{template.name if template else "Tanpa template"}
{departments}"""


def get_mission(db: Session, mission_id: uuid.UUID) -> Mission:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise NotFoundError("Misi tidak ditemukan.")
    return mission


def list_missions(db: Session, *, status: str | None = None, include_archived: bool = False) -> list[Mission]:
    stmt = select(Mission).order_by(Mission.created_at.desc())
    if status:
        stmt = stmt.where(Mission.status == status)
    elif not include_archived:
        stmt = stmt.where(Mission.status != "archived")
    return list(db.scalars(stmt))


def create_mission(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    data: MissionInput,
    *,
    template_key: str | None = None,
    slug: str | None = None,
    context: RequestContext | None = None,
) -> tuple[Mission, str]:
    """Membuat misi + catatan Brain. Mengembalikan (misi, status catatan Brain)."""
    _require(actor, "missions:manage", "mission.create", None, context)
    _validate(data, settings)
    template = None
    if template_key:
        template = db.scalar(select(MissionTemplate).where(MissionTemplate.key == template_key))
        if template is None:
            raise ValidationFailed(f"Template '{template_key}' tidak ditemukan.")
    if slug:
        if not _SLUG_RE.match(slug) or len(slug) > 64:
            raise ValidationFailed("Slug hanya boleh huruf kecil, angka, dan tanda hubung (maks 64).")
        if db.scalar(select(func.count()).where(Mission.slug == slug)):
            raise ConflictError(f"Slug '{slug}' sudah dipakai misi lain.")
    else:
        slug = _unique_slug(db, slugify(data.name))
    mission = Mission(
        slug=slug,
        status="draft",
        template=template,
        created_by=actor.user_id,
        brain_path=f"01-missions/{slug}/mission.md",
        kpis=[],
    )
    _apply(mission, data)
    db.add(mission)
    db.flush()

    brain = BrainService(settings)
    brain_actor = BrainActor(kind="human", label=actor.label, user_id=actor.user_id)
    brain_status = "created"
    try:
        brain.write_note(
            db,
            brain_actor,
            mission.brain_path,
            mission_note(mission, template),
            base_hash=None,
            message=f"misi baru {slug}",
            context=context,
        )
    except BrainConflict:
        # Catatan sudah ada (mis. dibuat manual di Obsidian): jangan ditimpa diam-diam.
        brain_status = "existing"
    except BrainError as exc:
        db.rollback()
        raise ValidationFailed(f"Catatan Brain misi gagal dibuat: {exc.message}") from exc
    db.commit()
    record_event(
        action="mission.create",
        outcome="success",
        actor_type=actor.audit_type,
        actor_id=actor.user_id,
        actor_label=actor.label,
        resource_type="mission",
        resource_id=mission.id,
        context=context,
        details={"slug": slug, "template": template_key, "brain_note": brain_status},
    )
    return mission, brain_status


def update_mission(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    mission: Mission,
    data: MissionInput,
    *,
    context: RequestContext | None = None,
) -> Mission:
    _require(actor, "missions:manage", "mission.update", mission.id, context)
    if mission.status == "archived":
        raise ConflictError("Misi yang sudah diarsipkan tidak dapat diubah.")
    _validate(data, settings)
    before = {"name": mission.name, "goal": mission.goal, "kpis": len(mission.kpis)}
    _apply(mission, data)
    db.commit()
    record_event(
        action="mission.update",
        outcome="success",
        actor_type=actor.audit_type,
        actor_id=actor.user_id,
        actor_label=actor.label,
        resource_type="mission",
        resource_id=mission.id,
        context=context,
        details={"slug": mission.slug, "before": before, "kpis": len(mission.kpis)},
    )
    return mission


def change_status(
    db: Session,
    actor: PolicyActor,
    mission: Mission,
    action: StatusAction,
    *,
    context: RequestContext | None = None,
) -> Mission:
    _require(actor, "missions:manage", f"mission.{action}", mission.id, context)
    if action not in TRANSITIONS:
        raise ValidationFailed(f"Aksi tidak dikenal: {action}")
    allowed_from, target = TRANSITIONS[action]
    if mission.status not in allowed_from:
        raise ConflictError(
            f"Tidak dapat {ACTION_LABELS[action]} misi berstatus '{mission.status}'.",
            status=mission.status,
        )
    previous = mission.status
    now = datetime.now(UTC)
    mission.status = target
    if target == "running":
        mission.started_at = mission.started_at or now
        mission.paused_at = None
    elif target == "paused":
        mission.paused_at = now
    elif target == "completed":
        mission.completed_at = now
    elif target == "archived":
        mission.archived_at = now
    if target in ("archived", "completed"):
        from backend.app.services import content  # impor lokal: content sudah mengimpor modul ini

        content.close_for_mission(
            db,
            mission,
            reason="Dibatalkan: misi " + ("diarsipkan." if target == "archived" else "diselesaikan."),
        )
    db.commit()
    record_event(
        action=f"mission.{action}",
        outcome="success",
        actor_type=actor.audit_type,
        actor_id=actor.user_id,
        actor_label=actor.label,
        resource_type="mission",
        resource_id=mission.id,
        context=context,
        details={"slug": mission.slug, "from": previous, "to": target},
    )
    return mission
