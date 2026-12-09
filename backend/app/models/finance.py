"""FINANCE & ANALYTICS (Phase 10).

* `cost_records`: buku besar pemakaian provider — satu baris per panggilan berbiaya/terukur (LLM, TTS, render,
  embedding, dst.). Provider MOCK dicatat dengan `is_mock=true` dan biaya 0 agar token tetap terlihat.
* `analytics_snapshots`: ringkasan metrik harian (per misi + "all") yang dihitung dari data nyata.
* `analytics_reports`: laporan + rekomendasi (berbasis aturan, berlabel), juga ditulis ke Brain
  `05-learnings/`.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, UUIDPrimaryKeyMixin

COST_KINDS = ("llm", "embedding", "tts", "image", "video", "render", "search", "deploy", "publish", "other")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class CostRecord(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "cost_records"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(COST_KINDS)}", name="kind_valid"),
        CheckConstraint("cost >= 0", name="cost_non_negative"),
        CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="tokens_non_negative"),
        Index("ix_cost_records_created_at", "created_at"),
        Index("ix_cost_records_mission_created", "mission_id", "created_at"),
        Index("ix_cost_records_employee_created", "employee_id", "created_at"),
        Index("ix_cost_records_version", "artifact_version_id"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="SET NULL")
    )
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_employees.id", ondelete="SET NULL")
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("task_runs.id", ondelete="SET NULL")
    )
    artifact_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifact_versions.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    purpose: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    units: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    unit_label: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    cost: Mapped[Decimal] = mapped_column(Numeric(14, 6), nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AnalyticsSnapshot(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "analytics_snapshots"
    __table_args__ = (UniqueConstraint("day", "scope", name="uq_analytics_snapshots_day_scope"),)

    day: Mapped[date] = mapped_column(Date, nullable=False)
    #: "all" atau UUID misi (string)
    scope: Mapped[str] = mapped_column(String(40), nullable=False)
    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE")
    )
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AnalyticsReport(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "analytics_reports"
    __table_args__ = (Index("ix_analytics_reports_created_at", "created_at"),)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE")
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False, default="rules-v1")
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    recommendations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    brain_path: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
