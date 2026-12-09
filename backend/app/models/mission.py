"""MISSION: mission_templates, missions, mission_kpis."""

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
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

MISSION_STATUSES = ("draft", "planning", "waiting_approval", "running", "paused", "completed", "archived")
KPI_PERIODS = ("daily", "weekly", "monthly", "total")


class MissionTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Template misi. Template bawaan disinkronkan dari kode saat backend start."""

    __tablename__ = "mission_templates"

    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    goal_template: Mapped[str] = mapped_column(Text, nullable=False, default="")
    default_kpis: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    departments: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    #: Definisi workflow (tahap → agent template + tingkat risiko). Dijalankan runtime Phase 6.
    workflow: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class Mission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "missions"
    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(f"'{s}'" for s in MISSION_STATUSES) + ")", name="status_valid"
        ),
        CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="slug_format"),
        CheckConstraint(
            "(budget_daily IS NULL OR budget_daily >= 0) AND (budget_monthly IS NULL OR budget_monthly >= 0) "
            "AND (budget_total IS NULL OR budget_total >= 0)",
            name="budget_non_negative",
        ),
        Index("ix_missions_status", "status"),
    )

    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mission_templates.id", ondelete="SET NULL")
    )
    # Kill Switch per misi: menghentikan tindakan R2–R5 misi ini.
    kill_switch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    kill_switch_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    kill_switch_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    budget_daily: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    budget_monthly: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    budget_total: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    brain_path: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Workflow aktif misi (disalin dari Mission Plan saat approve; diubah lewat Workflow Studio).
    workflow: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    workflow_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    template: Mapped[MissionTemplate | None] = relationship(lazy="joined")
    kpis: Mapped[list[MissionKpi]] = relationship(
        back_populates="mission",
        lazy="selectin",
        cascade="all, delete-orphan",
        order_by="MissionKpi.sort_order",
    )


class MissionKpi(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """KPI terukur. `current_value` NULL = belum diukur (diisi Analytics, Phase 10)."""

    __tablename__ = "mission_kpis"
    __table_args__ = (
        CheckConstraint("period IN (" + ", ".join(f"'{p}'" for p in KPI_PERIODS) + ")", name="period_valid"),
        CheckConstraint("target_value >= 0", name="target_non_negative"),
        Index("ix_mission_kpis_mission_id", "mission_id"),
    )

    mission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    target_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    period: Mapped[str] = mapped_column(String(16), nullable=False, default="total")
    current_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    mission: Mapped[Mission] = relationship(back_populates="kpis")
