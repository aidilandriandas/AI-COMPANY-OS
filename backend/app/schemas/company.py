"""Schema API Company: Agent Template, AI Employee, Mission Plan, Task, AI Office."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.app.schemas.mission import RiskLevelCode

EmployeeStatus = Literal["active", "idle", "working", "waiting", "error", "disabled", "meeting"]
TaskStatus = Literal["todo", "assigned", "in_progress", "waiting", "done", "failed", "cancelled"]
PlanStatus = Literal["proposed", "approved", "rejected", "superseded"]
KEY_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"


class ToolOut(BaseModel):
    key: str
    name: str
    description: str
    risk_level: RiskLevelCode
    available_phase: int


class AgentTemplateIn(BaseModel):
    title: str = Field(min_length=1, max_length=128)
    department: str = Field(default="", max_length=128)
    description: str = Field(default="", max_length=2000)
    system_prompt: str = Field(default="", max_length=8000)
    skills: list[str] = Field(default_factory=list, max_length=30)
    tools: list[str] = Field(default_factory=list, max_length=30)
    max_risk_level: RiskLevelCode = "R1"


class AgentTemplateCreate(AgentTemplateIn):
    key: str = Field(min_length=1, max_length=64, pattern=KEY_PATTERN)


class AgentTemplateOut(AgentTemplateCreate):
    id: uuid.UUID
    is_builtin: bool
    version: int
    used_by: int = 0


class DuplicateIn(BaseModel):
    key: str | None = Field(default=None, max_length=64, pattern=KEY_PATTERN)


class TemplateImportIn(BaseModel):
    content: str = Field(min_length=1, max_length=200_000)
    key: str | None = Field(default=None, max_length=64, pattern=KEY_PATTERN)


class EmployeeOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    title: str
    mission_id: uuid.UUID | None
    mission_slug: str | None
    mission_name: str | None
    department_id: uuid.UUID | None
    department_name: str | None
    template_key: str | None
    executive_role: str | None
    description: str
    system_prompt: str
    skills: list[str]
    tools: list[str]
    max_risk_level: RiskLevelCode
    provider: str
    model: str
    provider_state: str
    status: EmployeeStatus
    status_message: str
    brain_path: str
    brain_note_exists: bool
    open_tasks: int
    disabled_at: datetime | None
    created_at: datetime
    updated_at: datetime


class EmployeeCreate(BaseModel):
    mission_id: uuid.UUID
    template_key: str = Field(min_length=1, max_length=64)
    department_name: str | None = Field(default=None, max_length=128)
    name: str | None = Field(default=None, max_length=128)


class EmployeeUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)
    system_prompt: str = Field(default="", max_length=8000)
    skills: list[str] = Field(default_factory=list, max_length=30)
    tools: list[str] = Field(default_factory=list, max_length=30)
    max_risk_level: RiskLevelCode = "R1"
    provider: str = Field(default="mock", max_length=64)
    model: str = Field(default="mock-default", max_length=128)


class EmployeeEnabledIn(BaseModel):
    enabled: bool


class BrainNoteResult(BaseModel):
    brain_note: Literal["created", "existing", "failed"]
    brain_path: str


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    priority: int = Field(default=3, ge=1, le=5)
    risk_level: RiskLevelCode = "R1"
    stage: str = Field(default="", max_length=64)
    assignee_id: uuid.UUID | None = None


class TaskAssignIn(BaseModel):
    assignee_id: uuid.UUID | None


class TaskOut(BaseModel):
    id: uuid.UUID
    mission_id: uuid.UUID
    title: str
    description: str
    status: TaskStatus
    priority: int
    risk_level: RiskLevelCode
    stage: str
    assignee_id: uuid.UUID | None
    assignee_name: str | None
    assignee_title: str | None
    created_by_type: str
    created_by_label: str
    brain_path: str
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class PlanOut(BaseModel):
    id: uuid.UUID
    mission_id: uuid.UUID
    version: int
    status: PlanStatus
    summary: str
    plan: dict[str, Any]
    author_label: str
    provider: str
    model: str
    is_mock: bool
    context_snapshot_id: uuid.UUID | None
    edited: bool
    decided_at: datetime | None
    decision_note: str
    created_at: datetime
    updated_at: datetime


class PlanEmployeeIn(BaseModel):
    template_key: str = Field(min_length=1, max_length=64)


class PlanDepartmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    employees: list[PlanEmployeeIn] = Field(default_factory=list, max_length=40)


class PlanTaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    role: str | None = Field(default=None, max_length=64)
    stage: str = Field(default="", max_length=64)
    risk_level: RiskLevelCode = "R1"
    priority: int = Field(default=3, ge=1, le=5)
    description: str = Field(default="", max_length=4000)


class PlanUpdate(BaseModel):
    summary: str = Field(default="", max_length=4000)
    departments: list[PlanDepartmentIn] = Field(max_length=12)
    initial_tasks: list[PlanTaskIn] = Field(default_factory=list, max_length=30)


class PlanDecisionIn(BaseModel):
    note: str = Field(default="", max_length=2000)


class PlanApproved(BaseModel):
    plan: PlanOut
    hired: list[EmployeeOut]
    tasks_created: int
    mission_status: str


class OfficeEmployee(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    title: str
    status: EmployeeStatus
    status_message: str
    executive_role: str | None
    open_tasks: int
    current_task: str | None
    provider: str
    model: str = ""
    provider_mock: bool = True
    mission_id: uuid.UUID | None = None
    run_id: uuid.UUID | None = None
    run_status: str | None = None
    step_index: int = 0
    step_total: int = 0
    current_step: str = ""
    last_handoff: str = ""
    #: avatar bawaan pilihan Office Editor (a1–a12); None = otomatis dari kode employee
    avatar: str | None = None


class OfficeRoom(BaseModel):
    key: str
    name: str
    department_id: uuid.UUID | None
    employees: list[OfficeEmployee]


class OfficeFloor(BaseModel):
    key: str
    name: str
    level: int
    mission_id: uuid.UUID | None
    mission_slug: str | None
    mission_status: str | None
    kill_switch: bool
    rooms: list[OfficeRoom]
    #: True bila tata letak lantai ini disimpan lewat Office Editor
    custom_layout: bool = False


class OfficeOut(BaseModel):
    enabled: bool
    realtime: bool
    #: transport event real-time (websocket) — None bila dinonaktifkan
    realtime_path: str | None = None
    max_fps: int = 30
    low_power: bool = False
    poll_seconds: int
    kill_switch_active: bool
    floors: list[OfficeFloor]
    generated_at: datetime
