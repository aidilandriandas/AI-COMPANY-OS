"""AI OFFICE v3 (Phase 10): tata letak per misi, rapat + notulen, daily standup.

* `office_layouts`: ruangan & posisi meja per lantai (misi, atau `executive` untuk Ruang Eksekutif).
  Tanpa baris = tata letak otomatis dari departemen (perilaku Phase 5/6).
* `meetings` / `meeting_participants` / `meeting_turns`: rapat yang dipanggil Manager — agent bicara
  bergiliran, dibatasi `max_rounds`; notulen ke Brain `07-daily/`, keputusan ke `04-decisions/`.
* `standup_reports`: laporan harian tiap agent aktif (kemarin / hari ini / kendala) dari data tugas nyata.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

MEETING_STATUSES = ("running", "completed", "failed", "cancelled")


class OfficeLayout(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "office_layouts"
    __table_args__ = (UniqueConstraint("floor", name="uq_office_layouts_floor"),)

    #: "executive" atau UUID misi (string)
    floor: Mapped[str] = mapped_column(String(40), nullable=False)
    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE")
    )
    #: [{"key", "name", "x", "y", "w", "h", "department_id"?}] — koordinat grid 0..100
    rooms: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    #: {employee_id: {"room", "x", "y", "avatar"}}
    desks: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")


class Meeting(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "meetings"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'completed', 'failed', 'cancelled')", name="status_valid"),
        CheckConstraint("max_rounds BETWEEN 1 AND 20", name="rounds_range"),
        Index("ix_meetings_mission_created", "mission_id", "created_at"),
    )

    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE")
    )
    agenda: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    max_rounds: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    rounds_done: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    called_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    called_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: [{"text", "risk_level", "action_request_id"?}]
    decisions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    minutes_path: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    decisions_path: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost: Mapped[Decimal] = mapped_column(Numeric(14, 6), nullable=False, default=0)
    last_error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MeetingParticipant(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "meeting_participants"
    __table_args__ = (UniqueConstraint("meeting_id", "employee_id", name="uq_meeting_participants_pair"),)

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_employees.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: status employee sebelum rapat (dikembalikan setelah selesai)
    previous_status: Mapped[str] = mapped_column(String(16), nullable=False, default="idle")


class MeetingTurn(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "meeting_turns"
    __table_args__ = (Index("ix_meeting_turns_meeting_round", "meeting_id", "round"),)

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False
    )
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_employees.id", ondelete="SET NULL")
    )
    speaker_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class StandupReport(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "standup_reports"
    __table_args__ = (
        UniqueConstraint("day", "employee_id", name="uq_standup_reports_day_employee"),
        Index("ix_standup_reports_mission_day", "mission_id", "day"),
    )

    day: Mapped[date] = mapped_column(Date, nullable=False)
    employee_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_employees.id", ondelete="CASCADE"), nullable=False
    )
    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE")
    )
    yesterday: Mapped[str] = mapped_column(Text, nullable=False, default="")
    today: Mapped[str] = mapped_column(Text, nullable=False, default="")
    blockers: Mapped[str] = mapped_column(Text, nullable=False, default="")
    brain_path: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
