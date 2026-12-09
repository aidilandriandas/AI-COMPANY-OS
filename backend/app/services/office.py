"""AI Office v2: tata letak kantor dari DATA misi (lantai = misi, ruangan = departemen).

Status avatar berasal dari status employee & task run di backend, bukan animasi acak. Pembaruan
langsung dikirim lewat WebSocket (event bus Redis); snapshot ini dimuat ulang saat ada event dan
sebagai cadangan polling bila koneksi real-time terputus.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import AiEmployee, Department, Mission, OfficeLayout, Task, TaskRun
from backend.app.models.orchestration import ACTIVE_RUN_STATUSES
from backend.app.schemas.company import OfficeEmployee, OfficeFloor, OfficeOut, OfficeRoom
from backend.app.services.policy import kill_switch_state
from backend.app.services.tasks import OPEN_STATUSES
from integrations.llm.registry import is_mock_provider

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


RunInfo = dict[uuid.UUID, TaskRun]


def _runs(db: Session) -> tuple[RunInfo, dict[uuid.UUID, str]]:
    """Run aktif per employee (yang berjalan diutamakan) + handoff note terakhir per employee."""
    priority = {"running": 0, "pausing": 1, "waiting_approval": 2, "paused": 3, "queued": 4}
    active: RunInfo = {}
    for run in db.scalars(select(TaskRun).where(TaskRun.status.in_(ACTIVE_RUN_STATUSES))):
        if run.employee_id is None:
            continue
        prev = active.get(run.employee_id)
        if prev is None or priority[run.status] < priority[prev.status]:
            active[run.employee_id] = run
    handoffs: dict[uuid.UUID, str] = {}
    for run in db.scalars(
        select(TaskRun)
        .where(TaskRun.status == "succeeded", TaskRun.handoff_note != "")
        .order_by(TaskRun.finished_at.desc())
        .limit(200)
    ):
        if run.employee_id is not None and run.employee_id not in handoffs:
            handoffs[run.employee_id] = run.handoff_note
    return active, handoffs


def _brief(
    e: AiEmployee,
    tasks: dict[uuid.UUID, tuple[int, str | None]],
    runs: RunInfo | None = None,
    handoffs: dict[uuid.UUID, str] | None = None,
) -> OfficeEmployee:
    open_tasks, current = tasks.get(e.id, (0, None))
    run = (runs or {}).get(e.id)
    if run is not None:
        current = run.task.title
    step_name = ""
    if run is not None and run.current_step:
        step_name = next((s["name"] for s in run.steps if s["key"] == run.current_step), run.current_step)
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
        model=e.model,
        provider_mock=is_mock_provider(e.provider),
        mission_id=e.mission_id,
        run_id=run.id if run else None,
        run_status=run.status if run else None,
        step_index=run.step_index if run else 0,
        step_total=len(run.steps) if run else 0,
        current_step=step_name,
        last_handoff=(handoffs or {}).get(e.id, "")[:1500],
    )


def _apply_layout(floor: OfficeFloor, layout: OfficeLayout) -> None:
    """Terapkan tata letak Office Editor: nama/urutan ruangan, posisi meja, avatar.

    Employee yang belum punya meja di tata letak masuk ke ruangan departemennya (atau ruangan pertama),
    sehingga employee baru tidak pernah "hilang" dari kantor.
    """
    rooms = [
        OfficeRoom(key=r["key"], name=r["name"], department_id=r.get("department_id"), employees=[])
        for r in layout.rooms
    ]
    by_key = {r.key: r for r in rooms}
    by_dept = {str(r.department_id): r for r in rooms if r.department_id}
    for default in floor.rooms:
        for e in default.employees:
            desk = layout.desks.get(str(e.id)) or {}
            target = (
                by_key.get(desk.get("room", ""))
                or by_dept.get(str(default.department_id))
                or by_key.get(default.key)
                or rooms[0]
            )
            e.avatar = desk.get("avatar")
            target.employees.append(e)
    floor.rooms = rooms
    floor.custom_layout = True


def build_office(db: Session, settings: Settings, mission_id: uuid.UUID | None = None) -> OfficeOut:
    ks = kill_switch_state(db, settings)
    realtime = settings.office_realtime_transport == "websocket"
    common = {
        "realtime": realtime,
        "realtime_path": "/api/v1/realtime/ws" if realtime else None,
        "max_fps": settings.office_max_fps,
        "low_power": settings.office_low_power_mode,
    }
    if not settings.office_enabled:
        return OfficeOut(
            enabled=False,
            **common,
            poll_seconds=POLL_SECONDS,
            kill_switch_active=ks.active,
            floors=[],
            generated_at=datetime.now(UTC),
        )
    employees = list(db.scalars(select(AiEmployee)))
    tasks = _current_tasks(db, [e.id for e in employees])
    runs, handoffs = _runs(db)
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
                    employees=[_brief(e, tasks, runs, handoffs) for e in execs],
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
                            _brief(e, tasks, runs, handoffs)
                            for e in sorted(members, key=lambda x: (x.title, x.code))
                        ],
                    )
                    for dept_id, members in ordered
                ],
            )
        )
    layouts = {row.floor: row for row in db.scalars(select(OfficeLayout))}
    for floor in floors:
        row = layouts.get("executive" if floor.mission_id is None else str(floor.mission_id))
        if row is not None and row.rooms:
            _apply_layout(floor, row)
    for index, floor in enumerate(floors):
        floor.level = len(floors) - index  # Executive paling atas
    return OfficeOut(
        enabled=True,
        **common,
        poll_seconds=POLL_SECONDS,
        kill_switch_active=ks.active,
        floors=floors,
        generated_at=datetime.now(UTC),
    )
