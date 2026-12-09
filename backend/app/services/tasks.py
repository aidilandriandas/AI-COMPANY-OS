"""Tugas misi: dibuat Manager atau dari Mission Plan yang di-approve, lalu ditugaskan ke AI Employee.

Runtime agent (Phase 6, services/orchestration.py) memindahkan tugas `assigned` → `in_progress` →
`done/failed` (atau `waiting` saat menunggu approval/dijeda). Manager dapat membuat, menugaskan ulang,
membatalkan, dan menjalankan tugas.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import AiEmployee, Mission, Task
from backend.app.policy.rules import RISK_LEVELS
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.brain.service import BrainActor, BrainConflict, BrainError, BrainService
from backend.app.services.errors import ConflictError, NotFoundError, ValidationFailed
from backend.app.services.policy import PolicyActor
from brain_engine.security.secret_scanner import scan_text

OPEN_STATUSES = ("todo", "assigned", "in_progress", "waiting")
CLOSED_MISSION_STATUSES = ("completed", "archived")
RISK_ORDER = {code: i for i, code in enumerate(sorted(RISK_LEVELS))}


@dataclass
class TaskInput:
    title: str
    description: str = ""
    priority: int = 3
    risk_level: str = "R1"
    stage: str = ""
    assignee_id: uuid.UUID | None = None


def list_tasks(
    db: Session,
    *,
    mission_id: uuid.UUID | None = None,
    assignee_id: uuid.UUID | None = None,
    status: str | None = None,
) -> list[Task]:
    stmt = select(Task).order_by(Task.priority, Task.created_at)
    if mission_id is not None:
        stmt = stmt.where(Task.mission_id == mission_id)
    if assignee_id is not None:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    if status:
        stmt = stmt.where(Task.status == status)
    return list(db.scalars(stmt))


def get_task(db: Session, task_id: uuid.UUID) -> Task:
    task = db.get(Task, task_id)
    if task is None:
        raise NotFoundError("Tugas tidak ditemukan.")
    return task


def open_task_counts(db: Session, mission_id: uuid.UUID | None = None) -> dict[uuid.UUID, int]:
    stmt = (
        select(Task.assignee_id, func.count())
        .where(Task.status.in_(OPEN_STATUSES), Task.assignee_id.is_not(None))
        .group_by(Task.assignee_id)
    )
    if mission_id is not None:
        stmt = stmt.where(Task.mission_id == mission_id)
    return {assignee: n for assignee, n in db.execute(stmt)}


def _check_assignee(
    db: Session, mission: Mission, assignee_id: uuid.UUID | None, risk: str
) -> AiEmployee | None:
    if assignee_id is None:
        return None
    employee = db.get(AiEmployee, assignee_id)
    if employee is None:
        raise ValidationFailed("AI Employee yang ditugaskan tidak ditemukan.")
    if employee.mission_id != mission.id:
        raise ValidationFailed("Tugas hanya dapat ditugaskan ke AI Employee dari misi yang sama.")
    if employee.status == "disabled":
        raise ConflictError(f"{employee.name} sedang nonaktif.")
    if RISK_ORDER[risk] > RISK_ORDER[employee.max_risk_level]:
        raise ValidationFailed(
            f"Tugas {risk} melebihi batas risiko {employee.name} ({employee.max_risk_level}).",
            employee_max_risk=employee.max_risk_level,
        )
    return employee


def task_note(task: Task, mission: Mission, assignee: AiEmployee | None) -> str:
    who = (
        f"[[{assignee.brain_path.removesuffix('.md')}|{assignee.name}]] ({assignee.title})"
        if assignee
        else "-"
    )
    return f"""---
type: task
mission: {mission.slug}
tags: [task]
---

# {task.title}

- Misi: [[01-missions/{mission.slug}/mission|{mission.name}]]
- Tahap: {task.stage or "-"}
- Prioritas: {task.priority} · Risiko: {task.risk_level}
- Ditugaskan ke: {who}

## Deskripsi

{task.description or "-"}

## Progres & handoff

_Status terkini ada di Production Monitor. Setelah setiap langkah, agent menambahkan ringkasan di bawah ini
dan langkah terakhir menulis handoff note (apa yang sudah dilakukan, langkah berikutnya, file relevan)._
"""


def write_task_note(
    db: Session, settings: Settings, actor: PolicyActor, task: Task, *, context: RequestContext | None = None
) -> str:
    mission = db.get(Mission, task.mission_id)
    assert mission is not None
    return _write_note(db, settings, actor, task, mission, task.assignee, context)


def _write_note(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    task: Task,
    mission: Mission,
    assignee: AiEmployee | None,
    context: RequestContext | None,
) -> str:
    brain = BrainService(settings)
    try:
        brain.write_note(
            db,
            BrainActor(kind="human", label=actor.label, user_id=actor.user_id),
            task.brain_path,
            task_note(task, mission, assignee),
            base_hash=None,
            message=f"tugas {mission.slug}",
            context=context,
        )
        return "created"
    except BrainConflict:
        return "existing"
    except BrainError:
        return "failed"


def create_task(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    mission: Mission,
    data: TaskInput,
    *,
    created_by_label: str | None = None,
    context: RequestContext | None = None,
    commit: bool = True,
    write_note: bool = True,
) -> Task:
    require_human(actor, "missions:manage", "task.create", resource_type="task", context=context)
    if mission.status in CLOSED_MISSION_STATUSES:
        raise ConflictError(f"Tidak dapat menambah tugas ke misi berstatus '{mission.status}'.")
    title = data.title.strip()
    if not title:
        raise ValidationFailed("Judul tugas wajib diisi.")
    if not 1 <= data.priority <= 5:
        raise ValidationFailed("Prioritas harus 1–5.")
    if data.risk_level not in RISK_LEVELS:
        raise ValidationFailed(f"Tingkat risiko tidak dikenal: {data.risk_level}.")
    if scan_text(f"{title}\n{data.description}", settings.secret_values()):
        raise ValidationFailed("Teks tugas tampak berisi rahasia (API key/token).")
    assignee = _check_assignee(db, mission, data.assignee_id, data.risk_level)
    task_id = uuid.uuid4()
    task = Task(
        id=task_id,
        mission_id=mission.id,
        title=title[:200],
        description=data.description.strip()[:4000],
        priority=data.priority,
        risk_level=data.risk_level,
        stage=data.stage.strip()[:64],
        assignee_id=assignee.id if assignee else None,
        status="assigned" if assignee else "todo",
        created_by_type="user" if created_by_label is None else "agent",
        created_by_label=(created_by_label or actor.label)[:128],
        brain_path=f"01-missions/{mission.slug}/tasks/{task_id.hex[:8]}.md",
    )
    db.add(task)
    db.flush()
    # BrainService.write_note meng-commit sesi DB: tulis catatan hanya bila pemanggil memang commit.
    note = _write_note(db, settings, actor, task, mission, assignee, context) if write_note else "skipped"
    if commit:
        db.commit()
        audit(
            actor,
            "task.create",
            resource_type="task",
            resource_id=task.id,
            details={
                "mission": mission.slug,
                "assignee": assignee.code if assignee else None,
                "risk_level": task.risk_level,
                "brain_note": note,
            },
            context=context,
        )
    return task


def assign_task(
    db: Session,
    actor: PolicyActor,
    task: Task,
    assignee_id: uuid.UUID | None,
    *,
    context: RequestContext | None = None,
) -> Task:
    require_human(
        actor, "missions:manage", "task.assign", resource_type="task", resource_id=task.id, context=context
    )
    if task.status not in ("todo", "assigned"):
        raise ConflictError(f"Tugas berstatus '{task.status}' tidak dapat ditugaskan ulang.")
    mission = db.get(Mission, task.mission_id)
    assert mission is not None
    if mission.status in CLOSED_MISSION_STATUSES:
        raise ConflictError(f"Misi berstatus '{mission.status}'.")
    before = task.assignee.code if task.assignee else None
    assignee = _check_assignee(db, mission, assignee_id, task.risk_level)
    task.assignee_id = assignee.id if assignee else None
    task.status = "assigned" if assignee else "todo"
    db.commit()
    db.refresh(task)
    audit(
        actor,
        "task.assign",
        resource_type="task",
        resource_id=task.id,
        details={"from": before, "to": assignee.code if assignee else None},
        context=context,
    )
    return task


def cancel_task(
    db: Session, actor: PolicyActor, task: Task, *, context: RequestContext | None = None
) -> Task:
    require_human(
        actor, "missions:manage", "task.cancel", resource_type="task", resource_id=task.id, context=context
    )
    if task.status not in OPEN_STATUSES:
        raise ConflictError(f"Tugas berstatus '{task.status}' tidak dapat dibatalkan.")
    from backend.app.models.orchestration import ACTIVE_RUN_STATUSES, TaskRun

    if db.scalar(
        select(TaskRun.id).where(TaskRun.task_id == task.id, TaskRun.status.in_(ACTIVE_RUN_STATUSES))
    ):
        raise ConflictError(
            "Tugas ini punya run yang aktif. Jeda atau batalkan run-nya dulu di Production Monitor."
        )
    previous = task.status
    task.status = "cancelled"
    db.commit()
    audit(
        actor,
        "task.cancel",
        resource_type="task",
        resource_id=task.id,
        details={"from": previous},
        context=context,
    )
    return task
