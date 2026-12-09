"""APPROVAL & PUBLISHING (Phase 8).

* `approvals`: Review Package + keputusan Manager untuk satu versi konten. Approval terikat ke ID versi,
  SHA-256 video, dan hash metadata per platform; berubah → batal (`invalidated`), kedaluwarsa → `expired`.
* `metadata_revisions`: riwayat metadata per versi (rev 1 = hasil agent, berikutnya = edit Manager).
* `publish_jobs`: satu upload per platform (antrean & status sendiri, idempotency key unik).
* `publishing_channels`: pengaturan per platform (mode API/manual, akun OAuth terenkripsi, batas harian,
  jendela tayang).
* `notifications`: notifikasi dashboard (review baru, upload berhasil/gagal).
* `oauth_states`: state OAuth berumur pendek (anti-CSRF + PKCE).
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
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

APPROVAL_STATUSES = (
    "pending_review",
    "approved",
    "revision_requested",
    "rejected",
    "expired",
    "invalidated",
    "superseded",
)
JOB_STATUSES = (
    "scheduled",
    "queued",
    "uploading",
    "published",
    "manual_ready",
    "failed",
    "blocked",
    "cancelled",
)
JOB_MODES = ("api", "manual")
CHANNEL_MODES = ("manual", "api")
CHANNEL_ADAPTERS = ("none", "mock", "youtube", "netlify")
NOTIFICATION_LEVELS = ("info", "success", "warning", "error")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class Approval(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(APPROVAL_STATUSES)}", name="status_valid"),
        CheckConstraint("schedule_mode IN ('now', 'schedule')", name="schedule_mode_valid"),
        Index("ix_approvals_status", "status"),
        Index("ix_approvals_artifact_id", "artifact_id"),
        Index(
            "uq_approvals_open_per_version",
            "version_id",
            unique=True,
            postgresql_where=text("status IN ('pending_review', 'approved')"),
        ),
    )

    artifact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifact_versions.id", ondelete="CASCADE"), nullable=False
    )
    mission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending_review")
    video_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    platform_hashes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    approved_platforms: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    schedule_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="now")
    schedule_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checklist: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    marks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalid_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")


class MetadataRevision(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "metadata_revisions"
    __table_args__ = (UniqueConstraint("version_id", "revision", name="uq_metadata_revisions_version_rev"),)

    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifact_versions.id", ondelete="CASCADE"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    platform_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    metadata_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    edited_by_label: Mapped[str] = mapped_column(String(128), nullable=False)
    by_manager: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")


class PublishJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "publish_jobs"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(JOB_STATUSES)}", name="status_valid"),
        CheckConstraint(f"mode IN {_in(JOB_MODES)}", name="mode_valid"),
        CheckConstraint("attempts >= 0 AND max_attempts BETWEEN 1 AND 10", name="attempts_range"),
        UniqueConstraint("idempotency_key", name="uq_publish_jobs_idempotency_key"),
        Index("ix_publish_jobs_status_scheduled_at", "status", "scheduled_at"),
        Index("ix_publish_jobs_approval_id", "approval_id"),
        Index("ix_publish_jobs_platform", "platform"),
    )

    approval_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("approvals.id", ondelete="CASCADE"), nullable=False
    )
    artifact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifact_versions.id", ondelete="CASCADE"), nullable=False
    )
    mission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    adapter: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    video_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    external_id: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    external_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    requested_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")


class PublishingChannel(TimestampMixin, Base):
    __tablename__ = "publishing_channels"
    __table_args__ = (
        CheckConstraint(f"mode IN {_in(CHANNEL_MODES)}", name="mode_valid"),
        CheckConstraint(f"adapter IN {_in(CHANNEL_ADAPTERS)}", name="adapter_valid"),
        CheckConstraint("daily_limit BETWEEN 0 AND 100", name="daily_limit_range"),
    )

    platform: Mapped[str] = mapped_column(String(32), primary_key=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    adapter: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    daily_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    window_start: Mapped[str] = mapped_column(String(5), nullable=False, default="08:00")
    window_end: Mapped[str] = mapped_column(String(5), nullable=False, default="21:00")
    default_time: Mapped[str] = mapped_column(String(5), nullable=False, default="18:00")
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="public")
    account_label: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    account_external_id: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    credentials_encrypted: Mapped[str] = mapped_column(Text, nullable=False, default="")
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    connected_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")


class Notification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(f"level IN {_in(NOTIFICATION_LEVELS)}", name="level_valid"),
        Index("ix_notifications_created_at", "created_at"),
    )

    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False, default="info")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    link: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE")
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthState(TimestampMixin, Base):
    __tablename__ = "oauth_states"

    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    user_label: Mapped[str] = mapped_column(String(128), nullable=False)
    verifier_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
