"""AI Office v1: tata letak kantor dari DATA misi (lantai = misi, ruangan = departemen).

Status avatar berasal dari status employee di backend, bukan animasi acak. Phase 5 memakai polling;
event real-time (WebSocket/SSE) dibangun bersama runtime agent di Phase 6.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import AiEmployee, Department, Mission, Task
from backend.app.schemas.company import OfficeEmployee, OfficeFloor, OfficeOut, OfficeRoom
from backend.app.services.policy import kill_switch_state
from backend.app.services.tasks import OPEN_STATUSES

POLL_SECONDS = 10


def _current_tasks(db: Session, employee_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, str | None]]:
    result: dict[uuid.UUID, tuple[int, str | None]] = {}
    if not employee_ids:
        return result
    rows = db.scalars(
        select(Task)
        .where(Task.assignee_id.in_(employee_ids), Task.status.in_(OPEN_STATUSES))
        .order_by(Task.priority, Task.created_at)
    )
    order = {"in_progress": 0, "waiting": 1, "assigned": 2, "todo": 3}
    best: dict[uuid.UUID, Task] = {}
    counts: dict[uuid.UUID, int] = {}
    for task in rows:
        assert task.assignee_id is not None
        counts[task.assignee_id] = counts.get(task.assignee_id, 0) + 1
        prev = best.get(task.assignee_id)
        if prev is None or order[task.status] < order[prev.status]:
            best[task.assignee_id] = task
    for emp_id, n in counts.items():
        result[emp_id] = (n, best[emp_id].title)
    return result


def _brief(e: AiEmployee, tasks: dict[uuid.UUID, tuple[int, str | None]]) -> OfficeEmployee:
    open_tasks, current = tasks.get(e.id, (0, None))
    return OfficeEmployee(
        id=e.id,
        code=e.code,
        name=e.name,
        title=e.title,
        status=e.status,  # type: ignore[arg-type]
        status_message=e.status_message,
        executive_role=e.executive_role,
        open_tasks=open_tasks,
        current_task=current,
        provider=e.provider,
    )


def build_office(db: Session, settings: Settings, mission_id: uuid.UUID | None = None) -> OfficeOut:
    ks = kill_switch_state(db, settings)
    if not settings.office_enabled:
        return OfficeOut(
            enabled=False,
            realtime=False,
            poll_seconds=POLL_SECONDS,
            kill_switch_active=ks.active,
            floors=[],
            generated_at=datetime.now(UTC),
        )
    employees = list(db.scalars(select(AiEmployee)))
    tasks = _current_tasks(db, [e.id for e in employees])
    departments = {d.id: d for d in db.scalars(select(Department))}

    stmt = select(Mission).where(Mission.status != "archived").order_by(Mission.created_at)
    if mission_id is not None:
        stmt = select(Mission).where(Mission.id == mission_id)
    missions = list(db.scalars(stmt))

    floors: list[OfficeFloor] = []
    execs = [e for e in employees if e.executive_role]
    execs.sort(key=lambda e: ("ceo", "operations", "brain_keeper").index(e.executive_role or "ceo"))
    floors.append(
        OfficeFloor(
            key="executive",
            name="Lantai Eksekutif",
            level=0,
            mission_id=None,
            mission_slug=None,
            mission_status=None,
            kill_switch=ks.active,
            rooms=[
                OfficeRoom(
                    key="executive",
                    name="Executive",
                    department_id=None,
                    employees=[_brief(e, tasks) for e in execs],
                )
            ],
        )
    )
    for mission in reversed(missions):
        staff = [e for e in employees if e.mission_id == mission.id]
        if not staff and mission_id is None:
            continue  # misi tanpa employee tidak punya lantai (kecuali dipilih eksplisit)
        rooms: dict[uuid.UUID | None, list[AiEmployee]] = {}
        for e in staff:
            rooms.setdefault(e.department_id, []).append(e)
        ordered = sorted(
            rooms.items(),
            key=lambda item: (
                (departments[item[0]].sort_order, departments[item[0]].name)
                if item[0] in departments
                else (999, "Umum")
            ),
        )
        floors.append(
            OfficeFloor(
                key=mission.slug,
                name=mission.name,
                level=0,
                mission_id=mission.id,
                mission_slug=mission.slug,
                mission_status=mission.status,
                kill_switch=mission.kill_switch or ks.active,
                rooms=[
                    OfficeRoom(
                        key=departments[dept_id].key if dept_id in departments else "umum",
                        name=departments[dept_id].name if dept_id in departments else "Umum",
                        department_id=dept_id,
                        employees=[
                            _brief(e, tasks) for e in sorted(members, key=lambda x: (x.title, x.code))
                        ],
                    )
                    for dept_id, members in ordered
                ],
            )
        )
    for index, floor in enumerate(floors):
        floor.level = len(floors) - index  # Executive paling atas
    return OfficeOut(
        enabled=True,
        realtime=False,
        poll_seconds=POLL_SECONDS,
        kill_switch_active=ks.active,
        floors=floors,
        generated_at=datetime.now(UTC),
    )
