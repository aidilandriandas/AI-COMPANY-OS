"""Orchestration API: jalankan tugas/misi, kontrol run, Production Monitor, Activity Feed,
Talk to Employee, Workflow Studio."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.orchestrator.steps import MAX_ATTEMPTS_LIMIT
from backend.app.api.mission_routes import actor_of
from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import AiEmployee, EmployeeMessage, Mission, OfficeEvent, Task, TaskRun
from backend.app.realtime.events import recent_events
from backend.app.schemas.orchestration import (
    MessageExchangeOut,
    MessageIn,
    MessageOut,
    MissionRunOut,
    OfficeEventOut,
    QueueStatusOut,
    RecoverOut,
    RunStepOut,
    StepLibraryItem,
    TaskRunDetail,
    TaskRunOut,
    WorkflowIn,
    WorkflowOut,
    WorkflowStage,
)
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import messages as message_service
from backend.app.services import orchestration as orch
from backend.app.services import run_queue
from backend.app.services import workflows as workflow_service
from backend.app.services.audit import RequestContext
from backend.app.services.errors import NotFoundError
from backend.app.services.policy import kill_switch_state
from integrations.llm.registry import is_mock_provider

router = APIRouter(prefix="/api/v1")
READ = require_permission("missions:read")
MANAGE = require_permission("missions:manage")


# ---------------------------------------------------------------------------- mappers


def run_out(run: TaskRun, mission_names: dict[uuid.UUID, str] | None = None) -> TaskRunOut:
    employee = run.employee
    return TaskRunOut(
        id=run.id,
        task_id=run.task_id,
        task_title=run.task.title,
        task_stage=run.task.stage,
        risk_level=run.task.risk_level,
        mission_id=run.mission_id,
        mission_name=(mission_names or {}).get(run.mission_id, ""),
        employee_id=run.employee_id,
        employee_name=employee.name if employee else None,
        employee_title=employee.title if employee else None,
        status=run.status,
        step_index=run.step_index,
        step_total=len(run.steps),
        current_step=run.current_step,
        attempt=run.attempt,
        max_attempts=run.max_attempts,
        auto_continue=run.auto_continue,
        provider=run.provider,
        model=run.model,
        provider_mock=is_mock_provider(run.provider),
        handoff_note=run.handoff_note,
        last_error=run.last_error,
        action_request_id=run.action_request_id,
        requested_by_label=run.requested_by_label,
        queued_at=run.queued_at,
        started_at=run.started_at,
        heartbeat_at=run.heartbeat_at,
        finished_at=run.finished_at,
        created_at=run.created_at,
    )


def _mission_names(db: Session) -> dict[uuid.UUID, str]:
    return {m_id: name for m_id, name in db.execute(select(Mission.id, Mission.name))}


def _run_or_404(db: Session, run_id: uuid.UUID) -> TaskRun:
    run = db.get(TaskRun, run_id)
    if run is None:
        raise NotFoundError("Run tidak ditemukan.")
    return run


def _detail(db: Session, settings: Settings, run: TaskRun) -> TaskRunDetail:
    outputs = orch.run_outputs(settings, run)
    by_key = {o.get("step"): o for o in outputs}
    steps = [
        RunStepOut(
            key=s["key"],
            name=s["name"],
            kind=s["kind"],
            done=i < run.step_index,
            current=run.current_step == s["key"],
            provider=by_key.get(s["key"], {}).get("provider"),
            model=by_key.get(s["key"], {}).get("model"),
            summary=by_key.get(s["key"], {}).get("summary"),
            at=by_key.get(s["key"], {}).get("at"),
            attempt=by_key.get(s["key"], {}).get("attempt"),
        )
        for i, s in enumerate(run.steps)
    ]
    return TaskRunDetail(**run_out(run, _mission_names(db)).model_dump(), steps=steps)


def event_out(row: OfficeEvent) -> OfficeEventOut:
    return OfficeEventOut(
        id=row.id,
        type=row.type,
        level=row.level,
        message=row.message,
        mission_id=row.mission_id,
        task_id=row.task_id,
        employee_id=row.employee_id,
        run_id=row.run_id,
        actor_label=row.actor_label,
        data=row.data,
        created_at=row.created_at,
    )


def message_out(row: EmployeeMessage) -> MessageOut:
    return MessageOut(
        id=row.id,
        kind=row.kind,
        status=row.status,
        sender_label=row.sender_label,
        body=row.body,
        risk_level=row.risk_level,
        task_id=row.task_id,
        action_request_id=row.action_request_id,
        consumed_at=row.consumed_at,
        created_at=row.created_at,
    )


# ---------------------------------------------------------------------------- run control


@router.post("/tasks/{task_id}/run", response_model=TaskRunOut, status_code=201, tags=["orchestration"])
def run_task(
    task_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> TaskRunOut:
    task = db.get(Task, task_id)
    if task is None:
        raise NotFoundError("Tugas tidak ditemukan.")
    run = orch.start_task(db, settings, actor_of(current), task, context=RequestContext.from_request(request))
    return run_out(run, _mission_names(db))


@router.post("/missions/{mission_id}/run", response_model=MissionRunOut, tags=["orchestration"])
def run_mission(
    mission_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> MissionRunOut:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise NotFoundError("Misi tidak ditemukan.")
    started = orch.run_mission(
        db, settings, actor_of(current), mission, context=RequestContext.from_request(request)
    )
    names = _mission_names(db)
    message = (
        f"{len(started)} tugas dimulai. Tugas tahap berikutnya berjalan otomatis setelah tahap "
        "sebelumnya selesai."
        if started
        else "Tidak ada tugas yang siap dijalankan (semua sudah berjalan/selesai, atau menunggu tahap "
        "sebelumnya)."
    )
    return MissionRunOut(started=[run_out(r, names) for r in started], message=message)


@router.get("/runs", response_model=list[TaskRunOut], tags=["orchestration"])
def list_runs(
    mission_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[TaskRunOut]:
    stmt = select(TaskRun).order_by(TaskRun.created_at.desc()).limit(limit)
    if mission_id:
        stmt = stmt.where(TaskRun.mission_id == mission_id)
    if employee_id:
        stmt = stmt.where(TaskRun.employee_id == employee_id)
    if task_id:
        stmt = stmt.where(TaskRun.task_id == task_id)
    if status == "active":
        stmt = stmt.where(TaskRun.status.in_(("queued", "running", "pausing", "paused", "waiting_approval")))
    elif status:
        stmt = stmt.where(TaskRun.status == status)
    names = _mission_names(db)
    return [run_out(r, names) for r in db.scalars(stmt).unique()]


@router.get("/runs/{run_id}", response_model=TaskRunDetail, tags=["orchestration"])
def get_run(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> TaskRunDetail:
    return _detail(db, settings, _run_or_404(db, run_id))


@router.post("/runs/{run_id}/{action}", response_model=TaskRunDetail, tags=["orchestration"])
def control_run(
    run_id: uuid.UUID,
    action: str,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> TaskRunDetail:
    run = _run_or_404(db, run_id)
    actor = actor_of(current)
    context = RequestContext.from_request(request)
    if action == "pause":
        run = orch.pause_run(db, actor, run, context=context)
    elif action == "resume":
        run = orch.resume_run(db, settings, actor, run, context=context)
    elif action == "retry":
        run = orch.retry_run(db, settings, actor, run, context=context)
    elif action == "cancel":
        run = orch.cancel_run(db, settings, actor, run, context=context)
    else:
        raise NotFoundError("Aksi run tidak dikenal (pause, resume, retry, cancel).")
    db.refresh(run)
    return _detail(db, settings, run)


@router.get("/orchestration/status", response_model=QueueStatusOut, tags=["orchestration"])
def orchestration_status(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> QueueStatusOut:
    counts = {
        status: n for status, n in db.execute(select(TaskRun.status, func.count()).group_by(TaskRun.status))
    }
    stale_before = datetime.now(UTC) - timedelta(seconds=settings.orchestrator_stale_run_seconds)
    stale = db.scalar(
        select(func.count()).where(
            TaskRun.status.in_(("running", "pausing")),
            (TaskRun.heartbeat_at.is_(None)) | (TaskRun.heartbeat_at < stale_before),
        )
    )
    return QueueStatusOut(
        **run_queue.queue_status(),
        counts=counts,
        stale_runs=int(stale or 0),
        kill_switch_active=kill_switch_state(db, settings).active,
    )


@router.post("/orchestration/recover", response_model=RecoverOut, tags=["orchestration"])
def recover_runs(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> RecoverOut:
    from backend.app.services.actors import audit

    recovered = orch.recover_stale_runs(db, settings)
    audit(
        actor_of(current),
        "orchestration.recover",
        resource_type="task_run",
        details={"recovered": recovered},
        context=RequestContext.from_request(request),
    )
    return RecoverOut(recovered=recovered)


# ---------------------------------------------------------------------------- activity feed


@router.get("/events", response_model=list[OfficeEventOut], tags=["office"])
def list_events(
    mission_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[OfficeEventOut]:
    return [
        event_out(e) for e in recent_events(db, limit=limit, mission_id=mission_id, employee_id=employee_id)
    ]


# ---------------------------------------------------------------------------- Talk to Employee


def _employee_or_404(db: Session, employee_id: uuid.UUID) -> AiEmployee:
    employee = db.get(AiEmployee, employee_id)
    if employee is None:
        raise NotFoundError("AI Employee tidak ditemukan.")
    return employee


@router.get("/employees/{employee_id}/messages", response_model=list[MessageOut], tags=["office"])
def list_messages(
    employee_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[MessageOut]:
    employee = _employee_or_404(db, employee_id)
    return [message_out(m) for m in message_service.list_messages(db, employee)]


@router.post(
    "/employees/{employee_id}/messages",
    response_model=MessageExchangeOut,
    status_code=201,
    tags=["office"],
)
def send_message(
    employee_id: uuid.UUID,
    body: MessageIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> MessageExchangeOut:
    employee = _employee_or_404(db, employee_id)
    instruction, reply = message_service.send_message(
        db,
        settings,
        actor_of(current),
        employee,
        body.body,
        task_id=body.task_id,
        context=RequestContext.from_request(request),
    )
    return MessageExchangeOut(instruction=message_out(instruction), reply=message_out(reply))


# ---------------------------------------------------------------------------- Workflow Studio


def _workflow_out(v: workflow_service.WorkflowView) -> WorkflowOut:
    return WorkflowOut(
        mission_id=v.mission.id,
        mission_name=v.mission.name,
        mission_status=v.mission.status,
        version=v.mission.workflow_version,
        stages=[WorkflowStage(**s) for s in v.stages],
        defaults=[WorkflowStage(**s) for s in v.defaults],
        locked=v.locked,
        roles=v.roles,
        step_library=[StepLibraryItem(**s) for s in workflow_service.step_library()],
        max_attempts_limit=MAX_ATTEMPTS_LIMIT,
    )


def _mission_or_404(db: Session, mission_id: uuid.UUID) -> Mission:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise NotFoundError("Misi tidak ditemukan.")
    return mission


@router.get("/missions/{mission_id}/workflow", response_model=WorkflowOut, tags=["workflow"])
def get_workflow(
    mission_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> WorkflowOut:
    return _workflow_out(workflow_service.view(db, _mission_or_404(db, mission_id)))


@router.put("/missions/{mission_id}/workflow", response_model=WorkflowOut, tags=["workflow"])
def put_workflow(
    mission_id: uuid.UUID,
    body: WorkflowIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> WorkflowOut:
    view = workflow_service.update_workflow(
        db,
        settings,
        actor_of(current),
        _mission_or_404(db, mission_id),
        [s.model_dump() for s in body.stages],
        base_version=body.base_version,
        context=RequestContext.from_request(request),
    )
    return _workflow_out(view)
