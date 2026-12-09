"""Mission Builder: AI CEO menyusun Mission Plan → Manager mengedit → approve/reject.

Alur status misi: draft → (generate) waiting_approval → (approve) running | (reject) draft.
Misi yang sudah running/paused dapat direncanakan ulang; approve lalu hanya MENAMBAH employee yang belum
ada. Approve dilakukan manusia ber-permission `missions:manage` — AI CEO tidak pernah meng-approve
rencananya sendiri. Planner masih MOCK (lihat ai_engine/agents/planner.py).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.agent_templates.builtin import MISSION_TEMPLATE_ROLES
from ai_engine.agents.planner import MockMissionPlanner, PlannerInput, TemplateInfo
from ai_engine.workflows.builtin import BUILTIN_WORKFLOWS
from backend.app.core.config import Settings
from backend.app.models import AgentTemplate, AiEmployee, Mission, MissionPlan
from backend.app.services import employees as employee_service
from backend.app.services import policy as policy_service
from backend.app.services import tasks as task_service
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.brain.context import build_context
from backend.app.services.brain.service import BrainActor, BrainError, BrainNotFound, BrainService
from backend.app.services.errors import ConflictError, NotFoundError, ValidationFailed
from backend.app.services.missions import slugify
from brain_engine.security.secret_scanner import scan_text

PLANNABLE = frozenset({"draft", "waiting_approval", "running", "paused"})
MAX_DEPARTMENTS = 12
MAX_EMPLOYEES = 40
MAX_TASKS = 30


def list_plans(db: Session, mission_id: uuid.UUID) -> list[MissionPlan]:
    return list(
        db.scalars(
            select(MissionPlan)
            .where(MissionPlan.mission_id == mission_id)
            .order_by(MissionPlan.version.desc())
        )
    )


def get_plan(db: Session, plan_id: uuid.UUID) -> MissionPlan:
    plan = db.get(MissionPlan, plan_id)
    if plan is None:
        raise NotFoundError("Mission Plan tidak ditemukan.")
    return plan


def _catalog(db: Session) -> dict[str, TemplateInfo]:
    return {
        t.key: TemplateInfo(t.key, t.title, t.department, list(t.tools), t.max_risk_level)
        for t in db.scalars(select(AgentTemplate))
    }


def _role_groups(mission: Mission) -> tuple[list[tuple[str, list[str]]], list[dict[str, Any]]]:
    template = mission.template
    if template is None or template.key == "blank":
        return [], BUILTIN_WORKFLOWS["blank"]
    groups = MISSION_TEMPLATE_ROLES.get(template.key)
    workflow = list(template.workflow or BUILTIN_WORKFLOWS.get(template.key, []))
    if groups is None:
        # template impor: kelompokkan peran workflow menurut departemen di katalog (diisi planner)
        roles = [r for stage in workflow for r in stage.get("roles", [])]
        groups = [("Tim Misi", list(dict.fromkeys(roles)))] if roles else []
    return groups, workflow


def generate_plan(
    db: Session,
    settings: Settings,
    actor: policy_service.PolicyActor,
    mission: Mission,
    *,
    context: RequestContext | None = None,
) -> MissionPlan:
    """Manager meminta AI CEO menyusun rencana. Rencana lama yang masih `proposed` di-supersede."""
    require_human(
        actor,
        "missions:manage",
        "mission_plan.generate",
        resource_type="mission",
        resource_id=mission.id,
        context=context,
    )
    if mission.status not in PLANNABLE:
        raise ConflictError(
            f"Misi berstatus '{mission.status}' tidak dapat direncanakan.", status=mission.status
        )
    decision = policy_service.evaluate(db, settings, risk_level_code="R1", mission=mission)
    if decision.outcome == "blocked":
        raise ConflictError(f"AI CEO tidak dapat menyusun rencana: {decision.reason_text}")
    ceo = employee_service.executive(db, "ceo")
    ceo_label = ceo.title if ceo else "AI CEO"

    built = build_context(
        db,
        settings,
        agent="ai-ceo",
        mission=mission.slug,
        query=mission.goal[:500],
        record=True,
        purpose="mission_plan",
        created_by=actor.user_id,
        provider="mock",
        model=MockMissionPlanner.model,
    )
    notes = [item.path for section in built.sections for item in section.items]
    groups, workflow = _role_groups(mission)
    modes = {p.code: p.effective_mode for p in policy_service.policy_matrix(db, mission.id)}
    planner = MockMissionPlanner()
    content = planner.plan(
        PlannerInput(
            mission_name=mission.name,
            mission_slug=mission.slug,
            goal=mission.goal,
            currency=mission.currency,
            template_key=mission.template.key if mission.template else None,
            template_name=mission.template.name if mission.template else None,
            kpis=[
                {"name": k.name, "target_value": float(k.target_value), "unit": k.unit, "period": k.period}
                for k in mission.kpis
            ],
            has_budget=any(
                v is not None for v in (mission.budget_daily, mission.budget_monthly, mission.budget_total)
            ),
            role_groups=groups,
            workflow=workflow,
            catalog=_catalog(db),
            policy_modes=modes,
            context_notes=notes,
            context_tokens=built.token_estimate,
            context_snapshot_id=str(built.snapshot_id) if built.snapshot_id else None,
        )
    )
    for old in db.scalars(
        select(MissionPlan).where(MissionPlan.mission_id == mission.id, MissionPlan.status == "proposed")
    ):
        old.status = "superseded"
    version = (
        db.scalar(select(func.max(MissionPlan.version)).where(MissionPlan.mission_id == mission.id)) or 0
    ) + 1
    plan = MissionPlan(
        mission_id=mission.id,
        version=version,
        status="proposed",
        summary=content["summary"],
        plan=content,
        author_label=ceo_label,
        provider=planner.provider,
        model=planner.model,
        context_snapshot_id=built.snapshot_id,
    )
    db.add(plan)
    previous_status = mission.status
    if mission.status == "draft":
        mission.status = "waiting_approval"
    if ceo is not None:
        ceo.status_message = f"Menyusun Mission Plan v{version} untuk {mission.slug} (MOCK)."
    db.commit()
    audit(
        actor,
        "mission_plan.generate",
        resource_type="mission_plan",
        resource_id=plan.id,
        details={
            "mission": mission.slug,
            "version": version,
            "planner": f"{planner.provider}/{planner.model}",
            "mission_status": {"from": previous_status, "to": mission.status},
            "context_snapshot": str(built.snapshot_id) if built.snapshot_id else None,
        },
        context=context,
    )
    return plan


# ---------------------------------------------------------------------------- edit


@dataclass
class PlanEdit:
    summary: str
    departments: list[dict[str, Any]]
    initial_tasks: list[dict[str, Any]]


def update_plan(
    db: Session,
    settings: Settings,
    actor: policy_service.PolicyActor,
    plan: MissionPlan,
    data: PlanEdit,
    *,
    context: RequestContext | None = None,
) -> MissionPlan:
    require_human(
        actor,
        "missions:manage",
        "mission_plan.update",
        resource_type="mission_plan",
        resource_id=plan.id,
        context=context,
    )
    if plan.status != "proposed":
        raise ConflictError(f"Rencana berstatus '{plan.status}' tidak dapat diubah.")
    catalog = _catalog(db)
    if len(data.departments) > MAX_DEPARTMENTS:
        raise ValidationFailed(f"Maksimal {MAX_DEPARTMENTS} departemen.")
    departments: list[dict[str, Any]] = []
    hired: set[str] = set()
    total = 0
    for dept in data.departments:
        name = str(dept.get("name", "")).strip()[:128]
        if not name:
            raise ValidationFailed("Nama departemen wajib diisi.")
        if name.lower() in {d["name"].lower() for d in departments}:
            raise ValidationFailed(f"Departemen '{name}' ganda.")
        employees = []
        for emp in dept.get("employees", []):
            key = str(emp.get("template_key", ""))
            if key not in catalog:
                raise ValidationFailed(f"Agent template '{key}' tidak ditemukan.")
            employees.append(
                {
                    "template_key": key,
                    "title": catalog[key].title,
                    "max_risk_level": catalog[key].max_risk_level,
                }
            )
            hired.add(key)
        total += len(employees)
        departments.append({"name": name, "employees": employees})
    if total == 0:
        raise ValidationFailed("Rencana harus punya minimal satu AI Employee.")
    if total > MAX_EMPLOYEES:
        raise ValidationFailed(f"Maksimal {MAX_EMPLOYEES} AI Employee per rencana.")
    if len(data.initial_tasks) > MAX_TASKS:
        raise ValidationFailed(f"Maksimal {MAX_TASKS} tugas awal.")
    tasks = []
    for item in data.initial_tasks:
        title = str(item.get("title", "")).strip()[:200]
        role = item.get("role") or None
        risk = str(item.get("risk_level", "R1"))
        if not title:
            raise ValidationFailed("Judul tugas wajib diisi.")
        if role is not None and role not in hired:
            raise ValidationFailed(f"Tugas '{title}' ditugaskan ke peran '{role}' yang tidak ada di rencana.")
        if risk not in task_service.RISK_ORDER:
            raise ValidationFailed(f"Tingkat risiko tidak dikenal: {risk}.")
        if role and task_service.RISK_ORDER[risk] > task_service.RISK_ORDER[catalog[role].max_risk_level]:
            raise ValidationFailed(f"Tugas '{title}' ({risk}) melebihi batas risiko {catalog[role].title}.")
        try:
            priority = int(item.get("priority", 3))
        except (TypeError, ValueError) as exc:
            raise ValidationFailed("Prioritas harus angka 1–5.") from exc
        if not 1 <= priority <= 5:
            raise ValidationFailed("Prioritas harus 1–5.")
        tasks.append(
            {
                "title": title,
                "role": role,
                "risk_level": risk,
                "priority": priority,
                "stage": str(item.get("stage", ""))[:64],
                "description": str(item.get("description", ""))[:4000],
            }
        )
    blob = "\n".join(
        [
            data.summary,
            *(t["title"] + "\n" + t["description"] for t in tasks),
            *(d["name"] for d in departments),
        ]
    )
    if scan_text(blob, settings.secret_values()):
        raise ValidationFailed("Rencana tampak berisi rahasia (API key/token).")
    content = dict(plan.plan)
    content.update(
        departments=departments,
        initial_tasks=tasks,
        tools=sorted({t for k in hired for t in catalog[k].tools}),
        edited=True,
    )
    content["workflow"] = [
        {**s, "roles": [r for r in s.get("roles", []) if r in hired]} for s in content.get("workflow", [])
    ]
    plan.plan = content
    plan.summary = data.summary.strip()[:4000] or plan.summary
    plan.edited_by = actor.user_id
    db.commit()
    audit(
        actor,
        "mission_plan.update",
        resource_type="mission_plan",
        resource_id=plan.id,
        details={"departments": len(departments), "employees": total, "tasks": len(tasks)},
        context=context,
    )
    return plan


# ---------------------------------------------------------------------------- decide


def plan_note(mission: Mission, plan: MissionPlan) -> str:
    content = plan.plan
    depts = (
        "\n".join(
            f"- **{d['name']}**: " + ", ".join(e["title"] for e in d["employees"])
            for d in content.get("departments", [])
        )
        or "-"
    )
    stages = (
        "\n".join(
            f"{i + 1}. {s['name']} ({s['risk_level']})" + (f" — {s['note']}" if s.get("note") else "")
            for i, s in enumerate(content.get("workflow", []))
        )
        or "-"
    )
    risks = "\n".join(f"- {r}" for r in content.get("risks", [])) or "-"
    mock = "\n> ⚠️ Disusun oleh planner MOCK (tanpa LLM).\n" if content.get("mock") else ""
    return f"""---
type: mission
mission: {mission.slug}
tags: [mission, plan]
---

# Mission Plan v{plan.version} — {mission.name}
{mock}
Disusun {plan.author_label}, di-approve Manager pada {plan.decided_at:%Y-%m-%d %H:%M} UTC.

## Ringkasan

{plan.summary}

## Organisasi

{depts}

## Workflow

{stages}

## Risiko

{risks}
"""


def _write_plan_note(
    db: Session,
    settings: Settings,
    actor: policy_service.PolicyActor,
    mission: Mission,
    plan: MissionPlan,
    context: RequestContext | None,
) -> str:
    brain = BrainService(settings)
    path = f"01-missions/{mission.slug}/plan.md"
    brain_actor = BrainActor(kind="human", label=actor.label, user_id=actor.user_id)
    try:
        try:
            base = brain.read_note(db, path).content_hash
        except BrainNotFound:
            base = None
        brain.write_note(
            db,
            brain_actor,
            path,
            plan_note(mission, plan),
            base_hash=base,
            message=f"mission plan v{plan.version}",
            context=context,
        )
        return "written"
    except BrainError:
        return "failed"


def approve_plan(
    db: Session,
    settings: Settings,
    actor: policy_service.PolicyActor,
    plan: MissionPlan,
    *,
    note: str = "",
    context: RequestContext | None = None,
) -> dict[str, Any]:
    require_human(
        actor,
        "missions:manage",
        "mission_plan.approve",
        resource_type="mission_plan",
        resource_id=plan.id,
        context=context,
        message="Hanya Manager yang boleh meng-approve Mission Plan.",
    )
    if plan.status != "proposed":
        raise ConflictError(f"Rencana berstatus '{plan.status}' tidak dapat di-approve.")
    mission = db.get(Mission, plan.mission_id)
    if mission is None or mission.status not in PLANNABLE:
        raise ConflictError("Misi tidak dapat menerima rencana pada status sekarang.")
    templates = {t.key: t for t in db.scalars(select(AgentTemplate))}
    existing = {
        (e.department.key if e.department else "", e.template.key if e.template else "")
        for e in db.scalars(select(AiEmployee).where(AiEmployee.mission_id == mission.id))
    }
    hired: list[AiEmployee] = []
    by_role: dict[str, AiEmployee] = {}
    for e in db.scalars(
        select(AiEmployee).where(AiEmployee.mission_id == mission.id, AiEmployee.status != "disabled")
    ):
        if e.template is not None:
            by_role.setdefault(e.template.key, e)
    for order, dept in enumerate(plan.plan.get("departments", []), start=1):
        dept_key = slugify(dept["name"], max_length=60)
        for emp in dept.get("employees", []):
            key = emp["template_key"]
            template = templates.get(key)
            if template is None:
                raise ValidationFailed(f"Agent template '{key}' sudah tidak ada. Edit rencana dulu.")
            if (dept_key, key) in existing:
                continue
            employee = employee_service.hire(
                db,
                settings,
                actor,
                mission,
                template,
                department_name=dept["name"],
                context=context,
                commit=False,
                write_note=False,
            )
            employee.department.sort_order = order  # type: ignore[union-attr]
            existing.add((dept_key, key))
            hired.append(employee)
            by_role.setdefault(key, employee)
    created: list[Any] = []
    ceo = employee_service.executive(db, "ceo")
    for item in plan.plan.get("initial_tasks", []):
        assignee = by_role.get(item.get("role") or "")
        task = task_service.create_task(
            db,
            settings,
            actor,
            mission,
            task_service.TaskInput(
                title=item["title"],
                description=item.get("description", ""),
                priority=int(item.get("priority", 3)),
                risk_level=item.get("risk_level", "R1"),
                stage=item.get("stage", ""),
                assignee_id=assignee.id if assignee else None,
            ),
            created_by_label=ceo.title if ceo else "AI CEO",
            context=context,
            commit=False,
            write_note=False,
        )
        created.append(task)
    created_tasks = len(created)
    now = datetime.now(UTC)
    plan.status = "approved"
    plan.decided_by = actor.user_id
    plan.decided_at = now
    plan.decision_note = note.strip()[:2000]
    previous = mission.status
    # workflow aktif misi = workflow rencana yang di-approve (dijalankan runtime, diubah di Workflow Studio)
    mission.workflow = [dict(s) for s in plan.plan.get("workflow", [])]
    mission.workflow_version = (mission.workflow_version or 0) + 1
    if mission.status in ("draft", "waiting_approval"):
        mission.status = "running"
        mission.started_at = mission.started_at or now
    if ceo is not None:
        ceo.status_message = f"Mission Plan v{plan.version} untuk {mission.slug} di-approve Manager."
    db.commit()
    # Catatan Brain ditulis SETELAH commit DB (write_note meng-commit sesi sendiri), atas nama Manager.
    notes_failed = 0
    for employee in hired:
        if (
            employee_service.write_identity_note(db, settings, actor, employee, mission, context=context)
            == "failed"
        ):
            notes_failed += 1
    for task in created:
        if task_service.write_task_note(db, settings, actor, task, context=context) == "failed":
            notes_failed += 1
    # catatan identitas eksekutif yang belum ada ditulis sekalian (atas nama Manager)
    for role in ("ceo", "operations", "brain_keeper"):
        exec_emp = employee_service.executive(db, role)
        if exec_emp and not employee_service.brain_note_exists(settings, exec_emp):
            employee_service.write_identity_note(db, settings, actor, exec_emp, None, context=context)
    brain_note = _write_plan_note(db, settings, actor, mission, plan, context)
    audit(
        actor,
        "mission_plan.approve",
        resource_type="mission_plan",
        resource_id=plan.id,
        details={
            "mission": mission.slug,
            "version": plan.version,
            "hired": [e.code for e in hired],
            "tasks": created_tasks,
            "mission_status": {"from": previous, "to": mission.status},
            "brain_note": brain_note,
            "brain_notes_failed": notes_failed,
        },
        context=context,
    )
    return {"plan": plan, "hired": hired, "tasks_created": created_tasks, "mission": mission}


def reject_plan(
    db: Session,
    actor: policy_service.PolicyActor,
    plan: MissionPlan,
    *,
    note: str = "",
    context: RequestContext | None = None,
) -> MissionPlan:
    require_human(
        actor,
        "missions:manage",
        "mission_plan.reject",
        resource_type="mission_plan",
        resource_id=plan.id,
        context=context,
    )
    if plan.status != "proposed":
        raise ConflictError(f"Rencana berstatus '{plan.status}' tidak dapat ditolak.")
    mission = db.get(Mission, plan.mission_id)
    plan.status = "rejected"
    plan.decided_by = actor.user_id
    plan.decided_at = datetime.now(UTC)
    plan.decision_note = note.strip()[:2000]
    if mission is not None and mission.status == "waiting_approval":
        mission.status = "draft"
    db.commit()
    audit(
        actor,
        "mission_plan.reject",
        resource_type="mission_plan",
        resource_id=plan.id,
        details={"mission": mission.slug if mission else None, "version": plan.version},
        context=context,
    )
    return plan
