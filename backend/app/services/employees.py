"""AI Employees: Executive Layer, rekrut dari template, ubah profil, aktif/nonaktif.

Status employee (idle/working/...) mencerminkan pekerjaan NYATA. Sampai runtime agent ada (Phase 6),
employee yang aktif berstatus `idle` — tidak pernah dianimasikan "bekerja" tanpa job nyata.
Memori pribadi tiap employee ada di Brain `02-agents/<code>.md`; catatan itu ditulis atas nama Manager
(aktor manusia) karena proses sistem hanya boleh menulis ke `_inbox`.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.agent_templates.builtin import EXECUTIVE_TEMPLATES
from backend.app.core.config import Settings
from backend.app.models import AgentTemplate, AiEmployee, Department, Mission, Task
from backend.app.services.actors import audit, require_human
from backend.app.services.agent_templates import validate_profile
from backend.app.services.audit import RequestContext
from backend.app.services.brain.service import BrainActor, BrainConflict, BrainError, BrainService
from backend.app.services.errors import ConflictError, NotFoundError, ValidationFailed
from backend.app.services.missions import slugify
from backend.app.services.policy import PolicyActor
from integrations.llm.chat import DEFAULT_ANTHROPIC_MODEL
from integrations.llm.registry import SUPPORTED_PROVIDERS

logger = logging.getLogger(__name__)

EXECUTIVE_DEPARTMENT_KEY = "executive"
#: Nama panggilan orisinal untuk avatar kantor (bukan karakter dari game/merek mana pun).
PERSONA_NAMES = (
    "Ayu",
    "Bima",
    "Citra",
    "Dimas",
    "Eka",
    "Fajar",
    "Gita",
    "Hana",
    "Indra",
    "Joko",
    "Kirana",
    "Laras",
    "Mega",
    "Nanda",
    "Oki",
    "Putri",
    "Raka",
    "Sari",
    "Tegar",
    "Umi",
    "Wulan",
    "Yoga",
    "Zahra",
    "Bayu",
    "Dewi",
    "Galih",
    "Intan",
    "Rizky",
    "Sekar",
    "Wira",
)
EXECUTIVE_NAMES = {"ceo": "Arsa", "operations": "Lintang", "brain_keeper": "Nara"}
MUTABLE_STATUSES = {"active", "idle", "working", "waiting", "error"}


@dataclass
class ProfileInput:
    name: str
    title: str
    description: str
    system_prompt: str
    skills: list[str]
    tools: list[str]
    max_risk_level: str
    provider: str
    model: str


def persona_name(seed: str, taken: set[str]) -> str:
    start = int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(PERSONA_NAMES)
    for i in range(len(PERSONA_NAMES)):
        name = PERSONA_NAMES[(start + i) % len(PERSONA_NAMES)]
        if name not in taken:
            return name
    return PERSONA_NAMES[start]


def _employee_from_template(
    template: AgentTemplate, *, code: str, name: str, mission: Mission | None, department: Department | None
) -> AiEmployee:
    return AiEmployee(
        code=code,
        name=name,
        title=template.title,
        mission_id=mission.id if mission else None,
        department=department,
        template=template,
        description=template.description,
        system_prompt=template.system_prompt,
        skills=list(template.skills),
        tools=list(template.tools),
        max_risk_level=template.max_risk_level,
        provider="mock",
        model="mock-default",
        status="idle",
        brain_path=f"02-agents/{code}.md",
    )


def ensure_executive_layer(db: Session) -> int:
    """Membuat departemen Executive + AI CEO, AI Operations Manager, AI Brain Keeper (idempoten)."""
    dept = db.scalar(
        select(Department).where(Department.mission_id.is_(None), Department.key == EXECUTIVE_DEPARTMENT_KEY)
    )
    if dept is None:
        dept = Department(mission_id=None, key=EXECUTIVE_DEPARTMENT_KEY, name="Executive", sort_order=0)
        db.add(dept)
        db.flush()
    created = 0
    for role, (template_key, _title) in EXECUTIVE_TEMPLATES.items():
        if db.scalar(select(AiEmployee).where(AiEmployee.executive_role == role)) is not None:
            continue
        template = db.scalar(select(AgentTemplate).where(AgentTemplate.key == template_key))
        if template is None:
            logger.warning("Template eksekutif %s belum tersinkron.", template_key)
            continue
        employee = _employee_from_template(
            template, code=template_key, name=EXECUTIVE_NAMES[role], mission=None, department=dept
        )
        employee.executive_role = role
        db.add(employee)
        created += 1
    db.commit()
    return created


def executive(db: Session, role: str) -> AiEmployee | None:
    return db.scalar(select(AiEmployee).where(AiEmployee.executive_role == role))


def list_employees(
    db: Session,
    *,
    mission_id: uuid.UUID | None = None,
    include_executive: bool = True,
    include_disabled: bool = True,
) -> list[AiEmployee]:
    stmt = select(AiEmployee)
    if mission_id is not None:
        cond = AiEmployee.mission_id == mission_id
        stmt = (
            stmt.where(cond | AiEmployee.executive_role.is_not(None))
            if include_executive
            else stmt.where(cond)
        )
    elif not include_executive:
        stmt = stmt.where(AiEmployee.executive_role.is_(None))
    if not include_disabled:
        stmt = stmt.where(AiEmployee.status != "disabled")
    rows = list(db.scalars(stmt))
    exec_order = {"ceo": 0, "operations": 1, "brain_keeper": 2}
    rows.sort(
        key=lambda e: (
            e.executive_role is None,
            exec_order.get(e.executive_role or "", 9),
            e.department.sort_order if e.department else 99,
            e.department.name if e.department else "",
            e.title,
            e.code,
        )
    )
    return rows


def get_employee(db: Session, employee_id: uuid.UUID) -> AiEmployee:
    row = db.get(AiEmployee, employee_id)
    if row is None:
        raise NotFoundError("AI Employee tidak ditemukan.")
    return row


def count_employees(db: Session, mission_id: uuid.UUID | None = None) -> dict[str, int]:
    stmt = select(AiEmployee.status, func.count()).group_by(AiEmployee.status)
    if mission_id is not None:
        stmt = stmt.where((AiEmployee.mission_id == mission_id) | AiEmployee.executive_role.is_not(None))
    return {status: n for status, n in db.execute(stmt)}


# ---------------------------------------------------------------------------- brain identity note


def identity_note(employee: AiEmployee, mission: Mission | None) -> str:
    skills = ", ".join(employee.skills) or "-"
    tools = ", ".join(employee.tools) or "-"
    where = (
        f"Misi **{mission.name}** (`{mission.slug}`)" if mission else "Executive Layer (seluruh perusahaan)"
    )
    dept = employee.department.name if employee.department else "-"
    return f"""---
type: agent
agent: {employee.code}
tags: [agent]
---

# {employee.name} — {employee.title}

> Memori pribadi AI Employee `{employee.code}`. Tetap dipakai walaupun provider/model diganti.
> Profil teknis (prompt, tools, provider) ada di database; catatan ini untuk pengalaman & pelajaran.

- Penempatan: {where}
- Departemen: {dept}
- Skill: {skills}
- Tools: {tools}
- Risiko maksimum yang boleh diajukan: {employee.max_risk_level} (tetap dievaluasi Policy Engine)

## Tanggung jawab

{employee.description or "-"}

## Catatan kerja & pelajaran

_Belum ada. Diisi saat employee mulai bekerja (runtime agent Phase 6)._
"""


def write_identity_note(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    employee: AiEmployee,
    mission: Mission | None,
    *,
    context: RequestContext | None = None,
) -> str:
    """Tulis `02-agents/<code>.md` bila belum ada. Mengembalikan created|existing|failed."""
    brain = BrainService(settings)
    brain_actor = BrainActor(kind="human", label=actor.label, user_id=actor.user_id)
    try:
        brain.write_note(
            db,
            brain_actor,
            employee.brain_path,
            identity_note(employee, mission),
            base_hash=None,
            message=f"profil AI Employee {employee.code}",
            context=context,
        )
        return "created"
    except BrainConflict:
        return "existing"
    except BrainError as exc:
        logger.warning("Catatan Brain %s gagal ditulis: %s", employee.brain_path, exc.message)
        return "failed"


def brain_note_exists(settings: Settings, employee: AiEmployee) -> bool:
    return (settings.brain_path / employee.brain_path).is_file()


def ensure_brain_note(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    employee: AiEmployee,
    *,
    context: RequestContext | None = None,
) -> str:
    require_human(
        actor,
        "missions:manage",
        "employee.brain_note",
        resource_type="ai_employee",
        resource_id=employee.id,
        context=context,
    )
    mission = db.get(Mission, employee.mission_id) if employee.mission_id else None
    result = write_identity_note(db, settings, actor, employee, mission, context=context)
    audit(
        actor,
        "employee.brain_note",
        resource_type="ai_employee",
        resource_id=employee.id,
        details={"code": employee.code, "brain_note": result},
        context=context,
    )
    return result


# ---------------------------------------------------------------------------- hire & edit


def unique_code(db: Session, base: str) -> str:
    base = base[:56].strip("-") or "agent"
    taken = set(db.scalars(select(AiEmployee.code).where(AiEmployee.code.like(f"{base}%"))))
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


def ensure_department(db: Session, mission: Mission, name: str, sort_order: int) -> Department:
    key = slugify(name, max_length=60)
    dept = db.scalar(select(Department).where(Department.mission_id == mission.id, Department.key == key))
    if dept is None:
        dept = Department(mission_id=mission.id, key=key, name=name.strip()[:128], sort_order=sort_order)
        db.add(dept)
        db.flush()
    return dept


def hire(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    mission: Mission,
    template: AgentTemplate,
    *,
    department_name: str | None = None,
    name: str | None = None,
    context: RequestContext | None = None,
    commit: bool = True,
    write_note: bool = True,
) -> AiEmployee:
    require_human(actor, "missions:manage", "employee.create", resource_type="ai_employee", context=context)
    if mission.status == "archived" or mission.status == "completed":
        raise ConflictError(f"Tidak dapat merekrut untuk misi berstatus '{mission.status}'.")
    dept_name = (department_name or template.department or "Umum").strip()
    existing_depts = db.scalar(select(func.count()).where(Department.mission_id == mission.id)) or 0
    dept = ensure_department(db, mission, dept_name, existing_depts + 1)
    taken = set(db.scalars(select(AiEmployee.name).where(AiEmployee.mission_id == mission.id)))
    code = unique_code(db, f"{mission.slug[:28]}-{template.key}")
    display = (name or "").strip()[:128] or persona_name(code, taken)
    employee = _employee_from_template(template, code=code, name=display, mission=mission, department=dept)
    db.add(employee)
    db.flush()
    note = (
        write_identity_note(db, settings, actor, employee, mission, context=context)
        if write_note
        else "skipped"
    )
    if commit:
        db.commit()
        audit(
            actor,
            "employee.create",
            resource_type="ai_employee",
            resource_id=employee.id,
            details={"code": code, "template": template.key, "mission": mission.slug, "brain_note": note},
            context=context,
        )
    return employee


def update_profile(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    employee: AiEmployee,
    data: ProfileInput,
    *,
    context: RequestContext | None = None,
) -> AiEmployee:
    require_human(
        actor,
        "missions:manage",
        "employee.update",
        resource_type="ai_employee",
        resource_id=employee.id,
        context=context,
    )
    skills, tools = validate_profile(
        settings,
        title=data.title,
        system_prompt=data.system_prompt,
        skills=data.skills,
        tools=data.tools,
        max_risk=data.max_risk_level,
    )
    if not data.name.strip():
        raise ValidationFailed("Nama wajib diisi.")
    provider = data.provider.strip().lower()
    if provider not in SUPPORTED_PROVIDERS["ai"]:
        raise ValidationFailed(
            f"Provider '{provider}' belum tersedia. Pilihan: mock, mock-alt (MOCK, gratis), "
            "anthropic (Claude, berbayar), gemini (Google, berbayar), ollama (lokal).",
            supported=sorted(SUPPORTED_PROVIDERS["ai"]),
        )
    defaults = {"anthropic": DEFAULT_ANTHROPIC_MODEL, "ollama": "", "gemini": ""}
    model = data.model.strip()[:128] or defaults.get(provider, "mock-default")
    if provider in ("ollama", "gemini") and not model:
        raise ValidationFailed(f"Model wajib diisi untuk provider '{provider}'.")
    changed = [
        f
        for f, old, new in (
            ("name", employee.name, data.name.strip()),
            ("title", employee.title, data.title.strip()),
            ("description", employee.description, data.description.strip()),
            ("system_prompt", employee.system_prompt, data.system_prompt.strip()),
            ("skills", employee.skills, skills),
            ("tools", employee.tools, tools),
            ("max_risk_level", employee.max_risk_level, data.max_risk_level),
            ("provider", employee.provider, provider),
            ("model", employee.model, model),
        )
        if old != new
    ]
    employee.name = data.name.strip()[:128]
    employee.title = data.title.strip()[:128]
    employee.description = data.description.strip()[:2000]
    employee.system_prompt = data.system_prompt.strip()
    employee.skills = skills
    employee.tools = tools
    employee.max_risk_level = data.max_risk_level
    employee.provider = provider
    employee.model = model
    db.commit()
    audit(
        actor,
        "employee.update",
        resource_type="ai_employee",
        resource_id=employee.id,
        details={"code": employee.code, "fields": changed},
        context=context,
    )
    return employee


def set_enabled(
    db: Session,
    actor: PolicyActor,
    employee: AiEmployee,
    enabled: bool,
    *,
    context: RequestContext | None = None,
) -> AiEmployee:
    action = "employee.enable" if enabled else "employee.disable"
    require_human(
        actor,
        "missions:manage",
        action,
        resource_type="ai_employee",
        resource_id=employee.id,
        context=context,
    )
    if not enabled and employee.executive_role:
        raise ConflictError(
            "Executive Layer (AI CEO, Operations Manager, Brain Keeper) tidak dapat dinonaktifkan."
        )
    if enabled:
        if employee.status != "disabled":
            return employee
        employee.status = "idle"
        employee.disabled_at = None
        employee.status_message = ""
    else:
        if employee.status == "disabled":
            return employee
        employee.status = "disabled"
        employee.disabled_at = datetime.now(UTC)
        employee.status_message = "Dinonaktifkan Manager."
        for task in db.scalars(
            select(Task).where(Task.assignee_id == employee.id, Task.status.in_(("assigned", "todo")))
        ):
            task.assignee_id = None
            task.status = "todo"
    db.commit()
    audit(
        actor,
        action,
        resource_type="ai_employee",
        resource_id=employee.id,
        details={"code": employee.code},
        context=context,
    )
    return employee
