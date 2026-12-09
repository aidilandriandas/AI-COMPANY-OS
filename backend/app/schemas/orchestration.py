"""Skema API orkestrasi: task runs, Production Monitor, Activity Feed, Talk to Employee, Workflow Studio."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RunStepOut(BaseModel):
    key: str
    name: str
    kind: str
    done: bool
    current: bool
    provider: str | None = None
    model: str | None = None
    summary: str | None = None
    at: str | None = None
    attempt: int | None = None


class TaskRunOut(BaseModel):
    id: uuid.UUID
    task_id: uuid.UUID
    task_title: str
    task_stage: str
    risk_level: str
    mission_id: uuid.UUID
    mission_name: str
    employee_id: uuid.UUID | None
    employee_name: str | None
    employee_title: str | None
    status: str
    step_index: int
    step_total: int
    current_step: str
    attempt: int
    max_attempts: int
    auto_continue: bool
    provider: str
    model: str
    provider_mock: bool
    handoff_note: str
    last_error: str
    action_request_id: uuid.UUID | None
    requested_by_label: str
    queued_at: datetime | None
    started_at: datetime | None
    heartbeat_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class TaskRunDetail(TaskRunOut):
    steps: list[RunStepOut]


class QueueStatusOut(BaseModel):
    backend: str
    workers_online: int
    concurrency: int
    broker_queue_length: int | None
    detail: str
    counts: dict[str, int]
    stale_runs: int
    kill_switch_active: bool


class MissionRunOut(BaseModel):
    started: list[TaskRunOut]
    message: str


class RecoverOut(BaseModel):
    recovered: int


class OfficeEventOut(BaseModel):
    id: uuid.UUID
    type: str
    level: str
    message: str
    mission_id: uuid.UUID | None
    task_id: uuid.UUID | None
    employee_id: uuid.UUID | None
    run_id: uuid.UUID | None
    actor_label: str
    data: dict[str, Any]
    created_at: datetime


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    task_id: uuid.UUID | None = None


class MessageOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    sender_label: str
    body: str
    risk_level: str
    task_id: uuid.UUID | None
    action_request_id: uuid.UUID | None
    consumed_at: datetime | None
    created_at: datetime


class MessageExchangeOut(BaseModel):
    instruction: MessageOut
    reply: MessageOut


class WorkflowStage(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    roles: list[str] = Field(default_factory=list, max_length=30)
    risk_level: str = "R1"
    note: str = Field(default="", max_length=500)
    max_attempts: int = 3
    steps: list[str] = Field(default_factory=lambda: ["context", "work", "review", "handoff"])


class WorkflowIn(BaseModel):
    stages: list[WorkflowStage] = Field(max_length=30)
    base_version: int


class StepLibraryItem(BaseModel):
    key: str
    name: str
    kind: str
    purpose: str


class WorkflowOut(BaseModel):
    mission_id: uuid.UUID
    mission_name: str
    mission_status: str
    version: int
    stages: list[WorkflowStage]
    defaults: list[WorkflowStage]
    locked: dict[str, str]
    roles: list[str]
    step_library: list[StepLibraryItem]
    max_attempts_limit: int
