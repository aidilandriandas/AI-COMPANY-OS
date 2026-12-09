"""ARTIFACTS, RESEARCH, QUALITY (Phase 7 — Content Factory).

* `artifacts`: hasil kerja generik milik misi (Phase 7: `video`; Phase 9: `website` & `startup`).
* `artifact_versions`: satu kali produksi/revisi; menyimpan naskah, metadata per platform, SHA-256 video &
  hash metadata (dipakai approval terikat hash di Phase 8).
* `media_assets`: setiap file di `storage/` (video, audio, gambar, subtitle) + hash + asal & lisensi.
* `research_sources`, `fact_claims`: riset & hasil cek fakta per versi.
* `quality_checks`: skor QC per kategori, hard-fail, temuan, dan pengukuran mentah (ffprobe dll.).
File media ada di disk; database hanya menyimpan metadata, lokasi, dan hash.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

ARTIFACT_KINDS = ("video", "website", "startup")
ARTIFACT_STATUSES = (
    "producing",
    "qc_failed",
    "ready_for_review",
    "approved",
    "published",
    "rejected",
    "failed",
    "cancelled",
    "archived",
)
VERSION_STATUSES = (
    "producing",
    "qc_failed",
    "ready_for_review",
    "approved",
    "published",
    "rejected",
    "failed",
    "cancelled",
    "superseded",
)
ASSET_KINDS = (
    "video",
    "preview",
    "voice",
    "voice_scene",
    "visual",
    "thumbnail",
    "subtitle_srt",
    "subtitle_ass",
    "script",
    "metadata",
    # Phase 9 — Website + Growth & Startup Builder
    "page",
    "site_bundle",
    "og_image",
    "document",
    "code_bundle",
    "report",
)
#: aset utama yang SHA-256-nya diikat approval, per jenis artefak
PRIMARY_ASSET = {"video": "video", "website": "site_bundle", "startup": "site_bundle"}
CLAIM_STATUSES = ("verified", "unverified", "disputed")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class Artifact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "artifacts"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(ARTIFACT_KINDS)}", name="kind_valid"),
        CheckConstraint(f"status IN {_in(ARTIFACT_STATUSES)}", name="status_valid"),
        UniqueConstraint("mission_id", "slug", name="uq_artifacts_mission_slug"),
        Index("ix_artifacts_mission_id", "mission_id"),
        Index("ix_artifacts_status", "status"),
    )

    mission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("missions.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="video")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    topic: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    brief: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    platforms: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="producing")
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    brain_path: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    versions: Mapped[list[ArtifactVersion]] = relationship(
        back_populates="artifact", order_by="ArtifactVersion.version", cascade="all, delete-orphan"
    )


class ArtifactVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "artifact_versions"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(VERSION_STATUSES)}", name="status_valid"),
        CheckConstraint("version >= 1", name="version_positive"),
        UniqueConstraint("artifact_id", "version", name="uq_artifact_versions_artifact_version"),
        Index("ix_artifact_versions_artifact_id", "artifact_id"),
    )

    artifact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="producing")
    stage: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    storage_dir: Mapped[str] = mapped_column(String(400), nullable=False)
    revision_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    script: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    voice: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    platform_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    metadata_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    video_sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    qc_score: Mapped[float | None] = mapped_column(Float)
    qc_passed: Mapped[bool | None] = mapped_column(Boolean)
    last_error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    artifact: Mapped[Artifact] = relationship(back_populates="versions")


class MediaAsset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "media_assets"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(ASSET_KINDS)}", name="kind_valid"),
        UniqueConstraint("version_id", "path", name="uq_media_assets_version_path"),
        Index("ix_media_assets_version_id", "version_id"),
        Index("ix_media_assets_artifact_id", "artifact_id"),
    )

    artifact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifact_versions.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    #: relatif terhadap STORAGE_PATH, selalu dengan '/'
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    mime: Mapped[str] = mapped_column(String(64), nullable=False, default="application/octet-stream")
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    origin: Mapped[str] = mapped_column(String(32), nullable=False, default="generated")
    license: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    producer_employee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_employees.id", ondelete="SET NULL")
    )
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


class ResearchSource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "research_sources"
    __table_args__ = (Index("ix_research_sources_version_id", "version_id"),)

    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifact_versions.id", ondelete="CASCADE"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    url: Mapped[str] = mapped_column(String(600), nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(24), nullable=False, default="manager_brief")
    trust: Mapped[str] = mapped_column(String(16), nullable=False, default="unverified")
    note_path: Mapped[str] = mapped_column(String(255), nullable=False, default="")


class FactClaim(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "fact_claims"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(CLAIM_STATUSES)}", name="status_valid"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
        Index("ix_fact_claims_version_id", "version_id"),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifact_versions.id", ondelete="CASCADE"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(16), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    source_key: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    important: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="unverified")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    method: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    used_in_script: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class QualityCheck(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "quality_checks"
    __table_args__ = (Index("ix_quality_checks_version_id", "version_id"),)

    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifact_versions.id", ondelete="CASCADE"), nullable=False
    )
    total: Mapped[float] = mapped_column(Float, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    hard_fail: Mapped[bool] = mapped_column(Boolean, nullable=False)
    scores: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    hard_fails: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    measurements: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    checked_by_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")


class HostedSite(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Situs di penyedia hosting (Phase 9): satu per artefak & penyedia; deploy berikutnya memakai ulang."""

    __tablename__ = "hosted_sites"
    __table_args__ = (
        UniqueConstraint("artifact_id", "provider", name="uq_hosted_sites_artifact_provider"),
        CheckConstraint("provider IN ('mock', 'netlify', 'manual')", name="provider_valid"),
    )

    artifact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    external_site_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    site_name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    last_deploy_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    last_deployed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
