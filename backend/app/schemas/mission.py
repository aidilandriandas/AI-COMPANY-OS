"""Schema API Mission Core, Policy Engine, Kill Switch, dan Settings."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

MissionStatus = Literal["draft", "planning", "waiting_approval", "running", "paused", "completed", "archived"]
RiskLevelCode = Literal["R0", "R1", "R2", "R3", "R4", "R5"]
ModeValue = Literal["auto", "approval", "blocked"]


class KpiIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    target_value: Decimal = Field(ge=0, le=Decimal("999999999999"), max_digits=14, decimal_places=2)
    unit: str = Field(default="", max_length=32)
    period: Literal["daily", "weekly", "monthly", "total"] = "total"


class KpiOut(BaseModel):
    id: uuid.UUID
    name: str
    target_value: float
    unit: str
    period: str
    current_value: float | None
    measured: bool


Money = Decimal


class MissionIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    goal: str = Field(min_length=1, max_length=4000)
    kpis: list[KpiIn] = Field(default_factory=list, max_length=20)
    budget_daily: Money | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    budget_monthly: Money | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    budget_total: Money | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)


class MissionCreate(MissionIn):
    template_key: str | None = Field(default=None, max_length=64)
    slug: str | None = Field(default=None, max_length=64)


class MissionOut(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    goal: str
    status: MissionStatus
    template_key: str | None
    template_name: str | None
    kill_switch: bool
    kill_switch_reason: str
    budget_daily: float | None
    budget_monthly: float | None
    budget_total: float | None
    currency: str
    brain_path: str
    kpis: list[KpiOut]
    allowed_actions: list[str]
    pending_requests: int
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    paused_at: datetime | None
    completed_at: datetime | None
    archived_at: datetime | None


class MissionCreated(MissionOut):
    brain_note: Literal["created", "existing"]


class MissionStatusChange(BaseModel):
    action: Literal["start", "pause", "complete", "archive"]


class KillSwitchIn(BaseModel):
    active: bool
    reason: str = Field(default="", max_length=500)


class KillSwitchOut(BaseModel):
    active: bool
    env_forced: bool
    reason: str
    changed_at: str | None
    changed_by: str | None
    stopped_levels: list[str]


class TemplateKpi(BaseModel):
    name: str
    target_value: float
    unit: str
    period: str


class TemplateDepartment(BaseModel):
    name: str
    roles: list[str]


class MissionTemplateOut(BaseModel):
    key: str
    name: str
    description: str
    goal_template: str
    default_kpis: list[TemplateKpi]
    departments: list[TemplateDepartment]
    workflow: list[dict[str, Any]] = Field(default_factory=list)
    is_builtin: bool
    version: int


class LevelPolicyOut(BaseModel):
    code: RiskLevelCode
    name: str
    examples: str
    default_mode: ModeValue
    global_mode: ModeValue | None
    mission_mode: ModeValue | None
    effective_mode: ModeValue
    source: Literal["default", "global", "mission"]
    locked: bool
    locked_reason: str
    stopped_by_kill_switch: bool


class PolicyOut(BaseModel):
    mission_id: uuid.UUID | None
    levels: list[LevelPolicyOut]
    kill_switch: KillSwitchOut
    mission_kill_switch: bool | None


class PolicyUpdate(BaseModel):
    mode: ModeValue | None = Field(description="null = hapus override (kembali ke global/bawaan)")
    mission_id: uuid.UUID | None = None
    note: str = Field(default="", max_length=500)


class PolicyEvaluateIn(BaseModel):
    risk_level: RiskLevelCode
    mission_id: uuid.UUID | None = None


class PolicyEvaluateOut(BaseModel):
    outcome: Literal["allowed", "requires_approval", "blocked"]
    risk_level: RiskLevelCode
    effective_mode: ModeValue
    source: str
    reasons: list[str]
    kill_switch_active: bool


class ActionRequestOut(BaseModel):
    id: uuid.UUID
    mission_id: uuid.UUID | None
    mission_name: str | None
    risk_level: RiskLevelCode
    action_type: str
    summary: str
    requested_by_type: str
    requested_by_label: str
    status: Literal["allowed", "pending", "blocked", "approved", "rejected", "cancelled"]
    policy_reason: str
    decided_at: datetime | None
    decision_note: str
    created_at: datetime


class ActionDecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=2000)


class SettingOut(BaseModel):
    key: str
    label: str
    description: str
    kind: Literal["int", "money"]
    group: str
    value: float | int | None
    env_value: float | int | None
    source: Literal["env", "database"]
    minimum: float
    maximum: float
    nullable: bool
    permission: str
    can_edit: bool


class ReadOnlySetting(BaseModel):
    key: str
    label: str
    value: Any
    note: str = ""
    locked: bool = False


class SettingsOut(BaseModel):
    editable: list[SettingOut]
    locked: list[ReadOnlySetting]
    environment: list[ReadOnlySetting]
    providers: list[ReadOnlySetting]


class SettingsUpdate(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    reset: list[str] = Field(default_factory=list, max_length=20)
