"""Company API: Agent Template Library, AI Employees, Mission Builder (plan), Tasks, AI Office."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.tools.catalog import TOOL_CATALOG
from backend.app.api.mission_routes import actor_of
from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import AgentTemplate, AiEmployee, Mission, MissionPlan, MissionTemplate, Task
from backend.app.realtime.events import emit
from backend.app.schemas.company import (
    AgentTemplateCreate,
    AgentTemplateIn,
    AgentTemplateOut,
    BrainNoteResult,
    DuplicateIn,
    EmployeeCreate,
    EmployeeEnabledIn,
    EmployeeOut,
    EmployeeUpdate,
    OfficeOut,
    PlanApproved,
    PlanDecisionIn,
    PlanOut,
    PlanUpdate,
    TaskAssignIn,
    TaskIn,
    TaskOut,
    TemplateImportIn,
    ToolOut,
)
from backend.app.schemas.mission import MissionTemplateOut
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import agent_templates as template_service
from backend.app.services import employees as employee_service
from backend.app.services import mission_plans as plan_service
from backend.app.services import missions as mission_service
from backend.app.services import office as office_service
from backend.app.services import orchestration as orchestration_service
from backend.app.services import tasks as task_service
from backend.app.services.audit import RequestContext
from backend.app.services.errors import NotFoundError
from integrations.llm.registry import provider_status

router = APIRouter(prefix="/api/v1")
READ = require_permission("missions:read")
MANAGE = require_permission("missions:manage")
FormatParam = Literal["yaml", "json"]


# ---------------------------------------------------------------------------- mappers


def template_out(row: AgentTemplate, used_by: int = 0) -> AgentTemplateOut:
    return AgentTemplateOut(
        id=row.id,
        key=row.key,
        title=row.title,
        department=row.department,
        description=row.description,
        system_prompt=row.system_prompt,
        skills=list(row.skills),
        tools=list(row.tools),
        max_risk_level=row.max_risk_level,  # type: ignore[arg-type]
        is_builtin=row.is_builtin,
        version=row.version,
        used_by=used_by,
    )


def employee_out(
    db: Session, settings: Settings, e: AiEmployee, open_tasks: dict[uuid.UUID, int] | None = None
) -> EmployeeOut:
    mission = db.get(Mission, e.mission_id) if e.mission_id else None
    counts = open_tasks if open_tasks is not None else task_service.open_task_counts(db)
    return EmployeeOut(
        id=e.id,
        code=e.code,
        name=e.name,
        title=e.title,
        mission_id=e.mission_id,
        mission_slug=mission.slug if mission else None,
        mission_name=mission.name if mission else None,
        department_id=e.department_id,
        department_name=e.department.name if e.department else None,
        template_key=e.template.key if e.template else None,
        executive_role=e.executive_role,
        description=e.description,
        system_prompt=e.system_prompt,
        skills=list(e.skills),
        tools=list(e.tools),
        max_risk_level=e.max_risk_level,  # type: ignore[arg-type]
        provider=e.provider,
        model=e.model,
        provider_state=provider_status("ai", e.provider).state,
        status=e.status,  # type: ignore[arg-type]
        status_message=e.status_message,
        brain_path=e.brain_path,
        brain_note_exists=employee_service.brain_note_exists(settings, e),
        open_tasks=counts.get(e.id, 0),
        disabled_at=e.disabled_at,
        created_at=e.created_at,
        updated_at=e.updated_at,
    )


def plan_out(p: MissionPlan) -> PlanOut:
    return PlanOut(
        id=p.id,
        mission_id=p.mission_id,
        version=p.version,
        status=p.status,  # type: ignore[arg-type]
        summary=p.summary,
        plan=p.plan,
        author_label=p.author_label,
        provider=p.provider,
        model=p.model,
        is_mock=bool(p.plan.get("mock")) or p.provider == "mock",
        context_snapshot_id=p.context_snapshot_id,
        edited=bool(p.plan.get("edited")),
        decided_at=p.decided_at,
        decision_note=p.decision_note,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def task_out(t: Task) -> TaskOut:
    return TaskOut(
        id=t.id,
        mission_id=t.mission_id,
        title=t.title,
        description=t.description,
        status=t.status,  # type: ignore[arg-type]
        priority=t.priority,
        risk_level=t.risk_level,  # type: ignore[arg-type]
        stage=t.stage,
        assignee_id=t.assignee_id,
        assignee_name=t.assignee.name if t.assignee else None,
        assignee_title=t.assignee.title if t.assignee else None,
        created_by_type=t.created_by_type,
        created_by_label=t.created_by_label,
        brain_path=t.brain_path,
        created_at=t.created_at,
        updated_at=t.updated_at,
        completed_at=t.completed_at,
    )


def _download(content: str, filename: str, fmt: FormatParam) -> Response:
    media = "application/json" if fmt == "json" else "application/yaml"
    return Response(
        content=content,
        media_type=f"{media}; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}.{"json" if fmt == "json" else "yaml"}"'
        },
    )


# ---------------------------------------------------------------------------- tools & templates


@router.get("/tools", response_model=list[ToolOut], tags=["company"])
def list_tools(_: CurrentUser = Depends(READ)) -> list[ToolOut]:
    return [ToolOut(**t) for t in TOOL_CATALOG.values()]  # type: ignore[arg-type]


@router.get("/agent-templates", response_model=list[AgentTemplateOut], tags=["company"])
def list_agent_templates(
    _: CurrentUser = Depends(READ), db: Session = Depends(get_db)
) -> list[AgentTemplateOut]:
    usage = template_service.usage_counts(db)
    return [template_out(t, usage.get(t.id, 0)) for t in template_service.list_templates(db)]


@router.post(
    "/agent-templates", response_model=AgentTemplateOut, status_code=status.HTTP_201_CREATED, tags=["company"]
)
def create_agent_template(
    body: AgentTemplateCreate,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AgentTemplateOut:
    row = template_service.create_template(
        db,
        settings,
        actor_of(current),
        template_service.TemplateInput(**body.model_dump()),
        context=RequestContext.from_request(request),
    )
    return template_out(row)


@router.post(
    "/agent-templates/import",
    response_model=AgentTemplateOut,
    status_code=status.HTTP_201_CREATED,
    tags=["company"],
)
def import_agent_template(
    body: TemplateImportIn,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AgentTemplateOut:
    row = template_service.import_agent_template(
        db,
        settings,
        actor_of(current),
        body.content,
        key_override=body.key,
        context=RequestContext.from_request(request),
    )
    return template_out(row)


@router.get("/agent-templates/{template_id}", response_model=AgentTemplateOut, tags=["company"])
def get_agent_template(
    template_id: uuid.UUID, _: CurrentUser = Depends(READ), db: Session = Depends(get_db)
) -> AgentTemplateOut:
    row = template_service.get_template(db, template_id)
    return template_out(row, template_service.usage_counts(db).get(row.id, 0))


@router.put("/agent-templates/{template_id}", response_model=AgentTemplateOut, tags=["company"])
def update_agent_template(
    template_id: uuid.UUID,
    body: AgentTemplateIn,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AgentTemplateOut:
    row = template_service.get_template(db, template_id)
    data = template_service.TemplateInput(key=row.key, **body.model_dump())
    row = template_service.update_template(
        db, settings, actor_of(current), row, data, context=RequestContext.from_request(request)
    )
    return template_out(row, template_service.usage_counts(db).get(row.id, 0))


@router.post(
    "/agent-templates/{template_id}/duplicate",
    response_model=AgentTemplateOut,
    status_code=status.HTTP_201_CREATED,
    tags=["company"],
)
def duplicate_agent_template(
    template_id: uuid.UUID,
    body: DuplicateIn,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AgentTemplateOut:
    row = template_service.get_template(db, template_id)
    copy = template_service.duplicate_template(
        db, settings, actor_of(current), row, new_key=body.key, context=RequestContext.from_request(request)
    )
    return template_out(copy)


@router.delete("/agent-templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["company"])
def delete_agent_template(
    template_id: uuid.UUID,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
) -> Response:
    row = template_service.get_template(db, template_id)
    template_service.delete_template(db, actor_of(current), row, context=RequestContext.from_request(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/agent-templates/{template_id}/export", tags=["company"])
def export_agent_template(
    template_id: uuid.UUID,
    fmt: FormatParam = Query(default="yaml", alias="format"),
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
) -> Response:
    row = template_service.get_template(db, template_id)
    return _download(template_service.export_agent_template(row, fmt), f"agent-template-{row.key}", fmt)


@router.get("/mission-templates/{key}/export", tags=["missions"])
def export_mission_template(
    key: str,
    fmt: FormatParam = Query(default="yaml", alias="format"),
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
) -> Response:
    row = db.scalar(select(MissionTemplate).where(MissionTemplate.key == key))
    if row is None:
        raise NotFoundError("Template misi tidak ditemukan.")
    return _download(template_service.export_mission_template(row, fmt), f"mission-template-{row.key}", fmt)


@router.post(
    "/mission-templates/import",
    response_model=MissionTemplateOut,
    status_code=status.HTTP_201_CREATED,
    tags=["missions"],
)
def import_mission_template(
    body: TemplateImportIn,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MissionTemplateOut:
    row = template_service.import_mission_template(
        db,
        settings,
        actor_of(current),
        body.content,
        key_override=body.key,
        context=RequestContext.from_request(request),
    )
    return MissionTemplateOut.model_validate(row, from_attributes=True)


# ---------------------------------------------------------------------------- employees


@router.get("/employees", response_model=list[EmployeeOut], tags=["company"])
def list_employees(
    mission_id: uuid.UUID | None = None,
    include_executive: bool = True,
    include_disabled: bool = True,
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[EmployeeOut]:
    counts = task_service.open_task_counts(db)
    rows = employee_service.list_employees(
        db, mission_id=mission_id, include_executive=include_executive, include_disabled=include_disabled
    )
    return [employee_out(db, settings, e, counts) for e in rows]


@router.post("/employees", response_model=EmployeeOut, status_code=status.HTTP_201_CREATED, tags=["company"])
def create_employee(
    body: EmployeeCreate,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> EmployeeOut:
    mission = mission_service.get_mission(db, body.mission_id)
    template = db.scalar(select(AgentTemplate).where(AgentTemplate.key == body.template_key))
    if template is None:
        raise NotFoundError(f"Agent template '{body.template_key}' tidak ditemukan.")
    employee = employee_service.hire(
        db,
        settings,
        actor_of(current),
        mission,
        template,
        department_name=body.department_name,
        name=body.name,
        context=RequestContext.from_request(request),
    )
    return employee_out(db, settings, employee)


@router.get("/employees/{employee_id}", response_model=EmployeeOut, tags=["company"])
def get_employee(
    employee_id: uuid.UUID,
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> EmployeeOut:
    return employee_out(db, settings, employee_service.get_employee(db, employee_id))


@router.put("/employees/{employee_id}", response_model=EmployeeOut, tags=["company"])
def update_employee(
    employee_id: uuid.UUID,
    body: EmployeeUpdate,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> EmployeeOut:
    employee = employee_service.get_employee(db, employee_id)
    before = (employee.provider, employee.model)
    context = RequestContext.from_request(request)
    employee = employee_service.update_profile(
        db,
        settings,
        actor_of(current),
        employee,
        employee_service.ProfileInput(**body.model_dump()),
        context=context,
    )
    # §5.3.5: ganti provider/model dicatat di Decision Log + Activity Feed; tugas aktif lanjut dari checkpoint
    orchestration_service.record_provider_change(
        db, settings, actor_of(current), employee, before, context=context
    )
    return employee_out(db, settings, employee)


@router.post("/employees/{employee_id}/enabled", response_model=EmployeeOut, tags=["company"])
def set_employee_enabled(
    employee_id: uuid.UUID,
    body: EmployeeEnabledIn,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> EmployeeOut:
    employee = employee_service.get_employee(db, employee_id)
    employee = employee_service.set_enabled(
        db, actor_of(current), employee, body.enabled, context=RequestContext.from_request(request)
    )
    if not body.enabled:
        paused = orchestration_service.pause_employee_runs(db, employee, "AI Employee dinonaktifkan Manager.")
        if paused:
            emit(
                db,
                "employee.disabled",
                f"{employee.name} dinonaktifkan; {paused} run dijeda.",
                level="warn",
                mission_id=employee.mission_id,
                employee_id=employee.id,
                actor_label=current.user.username,
            )
    return employee_out(db, settings, employee)


@router.post("/employees/{employee_id}/brain-note", response_model=BrainNoteResult, tags=["company"])
def create_employee_brain_note(
    employee_id: uuid.UUID,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BrainNoteResult:
    employee = employee_service.get_employee(db, employee_id)
    result = employee_service.ensure_brain_note(
        db, settings, actor_of(current), employee, context=RequestContext.from_request(request)
    )
    return BrainNoteResult(brain_note=result, brain_path=employee.brain_path)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------- mission plans


@router.get("/missions/{mission_id}/plans", response_model=list[PlanOut], tags=["missions"])
def list_plans(
    mission_id: uuid.UUID, _: CurrentUser = Depends(READ), db: Session = Depends(get_db)
) -> list[PlanOut]:
    mission_service.get_mission(db, mission_id)
    return [plan_out(p) for p in plan_service.list_plans(db, mission_id)]


@router.post(
    "/missions/{mission_id}/plans",
    response_model=PlanOut,
    status_code=status.HTTP_201_CREATED,
    tags=["missions"],
)
def generate_plan(
    mission_id: uuid.UUID,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PlanOut:
    mission = mission_service.get_mission(db, mission_id)
    plan = plan_service.generate_plan(
        db, settings, actor_of(current), mission, context=RequestContext.from_request(request)
    )
    return plan_out(plan)


@router.put("/plans/{plan_id}", response_model=PlanOut, tags=["missions"])
def update_plan(
    plan_id: uuid.UUID,
    body: PlanUpdate,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PlanOut:
    plan = plan_service.get_plan(db, plan_id)
    edit = plan_service.PlanEdit(
        summary=body.summary,
        departments=[d.model_dump() for d in body.departments],
        initial_tasks=[t.model_dump() for t in body.initial_tasks],
    )
    plan = plan_service.update_plan(
        db, settings, actor_of(current), plan, edit, context=RequestContext.from_request(request)
    )
    return plan_out(plan)


@router.post("/plans/{plan_id}/approve", response_model=PlanApproved, tags=["missions"])
def approve_plan(
    plan_id: uuid.UUID,
    body: PlanDecisionIn,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PlanApproved:
    plan = plan_service.get_plan(db, plan_id)
    result = plan_service.approve_plan(
        db, settings, actor_of(current), plan, note=body.note, context=RequestContext.from_request(request)
    )
    counts = task_service.open_task_counts(db)
    return PlanApproved(
        plan=plan_out(result["plan"]),
        hired=[employee_out(db, settings, e, counts) for e in result["hired"]],
        tasks_created=result["tasks_created"],
        mission_status=result["mission"].status,
    )


@router.post("/plans/{plan_id}/reject", response_model=PlanOut, tags=["missions"])
def reject_plan(
    plan_id: uuid.UUID,
    body: PlanDecisionIn,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
) -> PlanOut:
    plan = plan_service.get_plan(db, plan_id)
    plan = plan_service.reject_plan(
        db, actor_of(current), plan, note=body.note, context=RequestContext.from_request(request)
    )
    return plan_out(plan)


# ---------------------------------------------------------------------------- tasks


@router.get("/missions/{mission_id}/tasks", response_model=list[TaskOut], tags=["missions"])
def list_mission_tasks(
    mission_id: uuid.UUID,
    status_filter: str | None = Query(
        default=None, alias="status", pattern="^(todo|assigned|in_progress|waiting|done|failed|cancelled)$"
    ),
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
) -> list[TaskOut]:
    mission_service.get_mission(db, mission_id)
    return [task_out(t) for t in task_service.list_tasks(db, mission_id=mission_id, status=status_filter)]


@router.post(
    "/missions/{mission_id}/tasks",
    response_model=TaskOut,
    status_code=status.HTTP_201_CREATED,
    tags=["missions"],
)
def create_task(
    mission_id: uuid.UUID,
    body: TaskIn,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TaskOut:
    mission = mission_service.get_mission(db, mission_id)
    task = task_service.create_task(
        db,
        settings,
        actor_of(current),
        mission,
        task_service.TaskInput(**body.model_dump()),
        context=RequestContext.from_request(request),
    )
    return task_out(task)


@router.get("/tasks", response_model=list[TaskOut], tags=["missions"])
def list_tasks(
    assignee_id: uuid.UUID | None = None,
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
) -> list[TaskOut]:
    return [task_out(t) for t in task_service.list_tasks(db, assignee_id=assignee_id)]


@router.post("/tasks/{task_id}/assign", response_model=TaskOut, tags=["missions"])
def assign_task(
    task_id: uuid.UUID,
    body: TaskAssignIn,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
) -> TaskOut:
    task = task_service.get_task(db, task_id)
    task = task_service.assign_task(
        db, actor_of(current), task, body.assignee_id, context=RequestContext.from_request(request)
    )
    return task_out(task)


@router.post("/tasks/{task_id}/cancel", response_model=TaskOut, tags=["missions"])
def cancel_task(
    task_id: uuid.UUID,
    request: Request,
    current: CurrentUser = Depends(MANAGE),
    db: Session = Depends(get_db),
) -> TaskOut:
    task = task_service.get_task(db, task_id)
    task = task_service.cancel_task(db, actor_of(current), task, context=RequestContext.from_request(request))
    return task_out(task)


# ---------------------------------------------------------------------------- office


@router.get("/office", response_model=OfficeOut, tags=["office"])
def office(
    mission_id: uuid.UUID | None = None,
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OfficeOut:
    if mission_id is not None:
        mission_service.get_mission(db, mission_id)
    return office_service.build_office(db, settings, mission_id)
