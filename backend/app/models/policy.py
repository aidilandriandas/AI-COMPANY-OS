"""POLICY & SYSTEM: autonomy_policies, action_requests, system_settings."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

RISK_LEVEL_CHECK = "risk_level IN ('R0', 'R1', 'R2', 'R3', 'R4', 'R5')"
ACTION_STATUSES = ("allowed", "pending", "blocked", "approved", "rejected", "cancelled")


class AutonomyPolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Override mode otonomi. `mission_id` NULL = kebijakan global.

    Tanpa baris = nilai bawaan dari kode. R3 (publish) dan R5 (critical) tidak pernah boleh
    `auto` — dijaga di Policy Engine DAN oleh CHECK constraint database.
    """

    __tablename__ = "autonomy_policies"
    __table_args__ = (
        CheckConstraint(RISK_LEVEL_CHECK, name="risk_level_valid"),
        CheckConstraint("mode IN ('auto', 'approval', 'blocked')", name="mode_valid"),
        CheckConstraint(
            "NOT (risk_level IN ('R3', 'R5') AND mode = 'auto')", name="locked_levels_never_auto"
        ),
        UniqueConstraint(
            "mission_id", "risk_level", name="uq_autonomy_policies_scope", postgresql_nulls_not_distinct=True
        ),
    )

    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE")
    )
    risk_level: Mapped[str] = mapped_column(String(2), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class ActionRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Setiap tindakan yang dievaluasi Policy Engine beserta keputusannya."""

    __tablename__ = "action_requests"
    __table_args__ = (
        CheckConstraint(RISK_LEVEL_CHECK, name="risk_level_valid"),
        CheckConstraint(
            "status IN (" + ", ".join(f"'{s}'" for s in ACTION_STATUSES) + ")", name="status_valid"
        ),
        CheckConstraint("requested_by_type IN ('user', 'agent', 'system')", name="requester_valid"),
        Index("ix_action_requests_status", "status"),
        Index("ix_action_requests_mission_id", "mission_id"),
        Index("ix_action_requests_created_at", "created_at"),
    )

    mission_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("missions.id"))
    risk_level: Mapped[str] = mapped_column(String(2), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    requested_by_type: Mapped[str] = mapped_column(String(16), nullable=False)
    requested_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    policy_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str] = mapped_column(Text, nullable=False, default="")


class SystemSetting(Base):
    """Pengaturan runtime yang diubah Manager dari dashboard (override nilai .env)."""

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
