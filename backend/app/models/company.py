"""COMPANY & TASKS: departments, agent_templates, ai_employees, mission_plans, tasks."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

EMPLOYEE_STATUSES = ("active", "idle", "working", "waiting", "error", "disabled", "meeting")
EXECUTIVE_ROLES = ("ceo", "operations", "brain_keeper")
PLAN_STATUSES = ("proposed", "approved", "rejected", "superseded")
TASK_STATUSES = ("todo", "assigned", "in_progress", "waiting", "done", "failed", "cancelled")
CODE_CHECK = "~ '^[a-z0-9]+(-[a-z0-9]+)*$'"


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class Department(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Departemen per misi. `mission_id` NULL = Executive Layer perusahaan."""

    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint(
            "mission_id", "key", name="uq_departments_scope_key", postgresql_nulls_not_distinct=True
        ),
        CheckConstraint(f"key {CODE_CHECK}", name="key_format"),
    )

    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE")
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AgentTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Agent Template Library. Template bawaan disinkronkan dari kode; template kustom dibuat Manager."""

    __tablename__ = "agent_templates"
    __table_args__ = (
        CheckConstraint(f"key {CODE_CHECK}", name="key_format"),
        CheckConstraint("max_risk_level IN ('R0', 'R1', 'R2', 'R3', 'R4', 'R5')", name="max_risk_valid"),
        CheckConstraint(
            "(budget_daily IS NULL OR budget_daily >= 0) AND (budget_monthly IS NULL OR budget_monthly >= 0)",
            name="budget_non_negative",
        ),
    )

    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    department: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    skills: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    tools: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    #: Tingkat risiko tertinggi yang boleh DIAJUKAN agent ini ke Policy Engine (bukan izin otomatis).
    max_risk_level: Mapped[str] = mapped_column(String(2), nullable=False, default="R1")
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class AiEmployee(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """AI Employee. Memori pribadi di Brain: `02-agents/<code>.md` (tetap saat provider diganti)."""

    __tablename__ = "ai_employees"
    __table_args__ = (
        CheckConstraint(f"code {CODE_CHECK}", name="code_format"),
        CheckConstraint(f"status IN {_in(EMPLOYEE_STATUSES)}", name="status_valid"),
        CheckConstraint(
            f"executive_role IS NULL OR executive_role IN {_in(EXECUTIVE_ROLES)}", name="executive_role_valid"
        ),
        CheckConstraint("(executive_role IS NULL) OR (mission_id IS NULL)", name="executive_has_no_mission"),
        CheckConstraint("max_risk_level IN ('R0', 'R1', 'R2', 'R3', 'R4', 'R5')", name="max_risk_valid"),
        Index("ix_ai_employees_mission_id", "mission_id"),
        Index("ix_ai_employees_status", "status"),
        Index(
            "uq_ai_employees_executive_role",
            "executive_role",
            unique=True,
            postgresql_where="executive_role IS NOT NULL",
        ),
    )

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    mission_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("missions.id"))
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id", ondelete="SET NULL")
    )
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_templates.id", ondelete="SET NULL")
    )
    executive_role: Mapped[str | None] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    skills: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    tools: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    max_risk_level: Mapped[str] = mapped_column(String(2), nullable=False, default="R1")
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="mock")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="mock-default")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="idle")
    status_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    brain_path: Mapped[str] = mapped_column(String(255), nullable=False)
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: batas biaya per agent (Phase 10); NULL = tanpa batas khusus agent
    budget_daily: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    budget_monthly: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))

    department: Mapped[Department | None] = relationship(lazy="joined")
    template: Mapped[AgentTemplate | None] = relationship(lazy="joined")


class MissionPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Mission Plan yang disusun AI CEO dan diputuskan Manager."""

    __tablename__ = "mission_plans"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(PLAN_STATUSES)}", name="status_valid"),
        UniqueConstraint("mission_id", "version", name="uq_mission_plans_mission_version"),
        Index("ix_mission_plans_mission_id", "mission_id"),
    )

    mission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="proposed")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    author_label: Mapped[str] = mapped_column(String(128), nullable=False, default="AI CEO")
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="mock")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    context_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("context_snapshots.id", ondelete="SET NULL")
    )
    edited_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Task(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tugas misi. Eksekusi oleh agent (in_progress → done) dibangun di Phase 6."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(TASK_STATUSES)}", name="status_valid"),
        CheckConstraint("risk_level IN ('R0', 'R1', 'R2', 'R3', 'R4', 'R5')", name="risk_level_valid"),
        CheckConstraint("priority BETWEEN 1 AND 5", name="priority_range"),
        Index("ix_tasks_mission_id", "mission_id"),
        Index("ix_tasks_assignee_id", "assignee_id"),
        Index("ix_tasks_status", "status"),
    )

    mission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="todo")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    risk_level: Mapped[str] = mapped_column(String(2), nullable=False, default="R1")
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_employees.id", ondelete="SET NULL")
    )
    stage: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_by_type: Mapped[str] = mapped_column(String(16), nullable=False, default="user")
    created_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    brain_path: Mapped[str] = mapped_column(String(255), nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Phase 7: tugas produksi konten terikat ke satu versi artefak (urutan tahap dihitung per versi)
    artifact_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifact_versions.id", ondelete="SET NULL"), index=True
    )

    assignee: Mapped[AiEmployee | None] = relationship(lazy="joined")
