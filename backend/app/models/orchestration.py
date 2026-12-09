"""ORCHESTRATION: task_runs (eksekusi LangGraph), office_events (event bus), employee_messages.

State graph LangGraph sendiri disimpan oleh checkpointer PostgreSQL di tabel `checkpoint*` (dikelola
LangGraph, bukan Alembic). `task_runs` adalah catatan operasional yang dilihat Manager.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from backend.app.models.company import AiEmployee, Task

RUN_STATUSES = (
    "queued",
    "running",
    "pausing",
    "paused",
    "waiting_approval",
    "succeeded",
    "failed",
    "cancelled",
)
ACTIVE_RUN_STATUSES = ("queued", "running", "pausing", "paused", "waiting_approval")
MESSAGE_KINDS = ("instruction", "reply")
MESSAGE_STATUSES = ("queued", "consumed", "escalated", "blocked", "sent")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class TaskRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Satu eksekusi tugas oleh AI Employee. `id` = thread_id checkpoint LangGraph."""

    __tablename__ = "task_runs"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(RUN_STATUSES)}", name="status_valid"),
        CheckConstraint("max_attempts BETWEEN 1 AND 10", name="max_attempts_range"),
        Index("ix_task_runs_task_id", "task_id"),
        Index("ix_task_runs_mission_id", "mission_id"),
        Index("ix_task_runs_status", "status"),
        Index(
            "uq_task_runs_active_task",
            "task_id",
            unique=True,
            postgresql_where=f"status IN {_in(ACTIVE_RUN_STATUSES)}",
        ),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False
    )
    mission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE"), nullable=False
    )
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_employees.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    #: Langkah graph (definisi data) — disalin saat run dibuat agar run lama tidak berubah.
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    step_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_step: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    auto_continue: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    handoff_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    last_error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    action_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("action_requests.id", ondelete="SET NULL")
    )
    requested_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    task: Mapped[Task] = relationship(lazy="joined")
    employee: Mapped[AiEmployee | None] = relationship(lazy="joined")


class OfficeEvent(UUIDPrimaryKeyMixin, Base):
    """Kejadian kantor (Activity Feed). Disimpan lalu dipublikasikan ke Redis pub/sub."""

    __tablename__ = "office_events"
    __table_args__ = (
        Index("ix_office_events_created_at", "created_at"),
        Index("ix_office_events_mission_id", "mission_id"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    type: Mapped[str] = mapped_column(String(48), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    level: Mapped[str] = mapped_column(String(8), nullable=False, default="info")
    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE")
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL")
    )
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_employees.id", ondelete="SET NULL")
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("task_runs.id", ondelete="SET NULL")
    )
    actor_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


class EmployeeMessage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Talk to Employee: instruksi Manager (masuk inbox tugas) dan balasan agent."""

    __tablename__ = "employee_messages"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(MESSAGE_KINDS)}", name="kind_valid"),
        CheckConstraint(f"status IN {_in(MESSAGE_STATUSES)}", name="status_valid"),
        Index("ix_employee_messages_employee_id", "employee_id"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_employees.id", ondelete="CASCADE"), nullable=False
    )
    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE")
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    sender_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    sender_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(2), nullable=False, default="R0")
    action_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("action_requests.id", ondelete="SET NULL")
    )
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
