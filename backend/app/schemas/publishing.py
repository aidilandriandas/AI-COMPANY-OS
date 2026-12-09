"""Skema Approval Center & Publishing (Phase 8). Token/kredensial platform TIDAK pernah ada di respons."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.app.schemas.content import ContentDetail


class ReviewBrief(BaseModel):
    id: uuid.UUID
    kind: str = "video"
    status: str
    artifact_id: uuid.UUID
    artifact_title: str
    mission_id: uuid.UUID
    mission_name: str
    version: int
    qc_score: float | None
    duration_seconds: float | None
    thumbnail_asset_id: uuid.UUID | None
    platforms: list[str]
    approved_platforms: list[str]
    video_sha256: str
    metadata_hash: str
    note: str
    marks: list[dict[str, Any]]
    decided_by_label: str
    decided_at: datetime | None
    expires_at: datetime | None
    invalid_reason: str
    created_at: datetime


class PlanItem(BaseModel):
    platform: str
    label: str
    mode: str
    adapter: str
    mock: bool
    account_label: str
    proposed_at: datetime | None
    window: str
    daily_limit: int
    reason: str
    hash: str


class MetadataRevisionOut(BaseModel):
    revision: int
    metadata_hash: str
    edited_by_label: str
    by_manager: bool
    note: str
    created_at: datetime


class JobOut(BaseModel):
    id: uuid.UUID
    approval_id: uuid.UUID
    artifact_id: uuid.UUID
    artifact_title: str
    mission_id: uuid.UUID
    version: int
    platform: str
    platform_label: str
    mode: str
    adapter: str
    status: str
    scheduled_at: datetime
    started_at: datetime | None
    published_at: datetime | None
    attempts: int
    max_attempts: int
    external_id: str
    external_url: str
    is_mock: bool
    last_error: str
    video_sha256: str
    metadata_hash: str
    requested_by_label: str
    expires_at: datetime | None
    actions: list[str]


class ReviewPackageOut(BaseModel):
    review: ReviewBrief
    content: ContentDetail
    #: data website/startup (halaman, artikel, dokumen, MVP, situs ter-deploy); None untuk video
    project: dict[str, Any] | None = None
    subtitles_srt: str
    plan: list[PlanItem]
    cost: dict[str, Any]
    diff: dict[str, Any] | None
    metadata_revisions: list[MetadataRevisionOut]
    history: list[ReviewBrief]
    jobs: list[JobOut]
    checklist: list[str]
    integrity: dict[str, Any]
    expiry_days: int
    publishing_enabled: bool
    auto_upload_after_approval: bool
    kill_switch_active: bool
    queue_position: int
    queue_total: int
    next_review_id: uuid.UUID | None
    previous_review_id: uuid.UUID | None


class ApproveIn(BaseModel):
    platforms: list[str] = Field(min_length=1, max_length=8)
    checklist: list[str] = Field(default_factory=list, max_length=20)
    schedule_mode: Literal["now", "schedule"] = "now"
    schedule_at: datetime | None = None
    note: str = Field(default="", max_length=1000)


class MarkIn(BaseModel):
    at: float = Field(ge=0, le=3600)
    note: str = Field(max_length=200)


class RevisionIn(BaseModel):
    note: str = Field(default="", max_length=1000)
    marks: list[MarkIn] = Field(default_factory=list, max_length=20)


class RejectIn(BaseModel):
    reason: str = Field(max_length=1000)


class MetadataEditIn(BaseModel):
    platform: str
    title: str | None = Field(default=None, max_length=200)
    caption: str | None = Field(default=None, max_length=5000)
    hashtags: list[str] | None = Field(default=None, max_length=40)
    note: str = Field(default="", max_length=300)


class ChecklistIn(BaseModel):
    items: list[str] = Field(min_length=1, max_length=10)


class ChannelOut(BaseModel):
    platform: str
    label: str
    mode: str
    adapter: str
    connected: bool
    mock: bool
    account_label: str
    connected_at: datetime | None
    connected_by_label: str
    daily_limit: int
    window_start: str
    window_end: str
    default_time: str
    visibility: str
    api_adapters: list[str]
    kind: str = "video"
    oauth_configured: bool
    netlify_configured: bool = False
    manual_reason: str
    upload_page: str


class ChannelUpdateIn(BaseModel):
    mode: Literal["manual", "api"] | None = None
    daily_limit: int | None = Field(default=None, ge=0, le=100)
    window_start: str | None = None
    window_end: str | None = None
    default_time: str | None = None
    visibility: Literal["public", "unlisted", "private"] | None = None


class ConnectIn(BaseModel):
    adapter: Literal["mock", "youtube", "netlify"]


class ConnectOut(BaseModel):
    channel: ChannelOut | None = None
    authorization_url: str | None = None


class PublishingStatusOut(BaseModel):
    publishing_enabled: bool
    auto_upload_after_approval: bool
    require_manager_review_before_upload: bool
    allow_unapproved_publish: bool
    kill_switch_active: bool
    pending_reviews: int
    jobs: dict[str, int]
    queue_backend: str
    timezone: str
    channels: list[ChannelOut]
    checklist: list[str]


class ManualPackageOut(BaseModel):
    job_id: uuid.UUID
    platform: str
    kind: str = "video"
    site_url: str = ""
    url_missing: bool = False
    label: str
    upload_page: str
    title: str
    caption: str
    hashtags: list[str]
    video_asset_id: uuid.UUID | None
    thumbnail_asset_id: uuid.UUID | None
    video_sha256: str
    approval_valid: bool
    hash_ok: bool
    expires_at: datetime | None
    suggested_time: datetime


class MarkPublishedIn(BaseModel):
    url: str = Field(default="", max_length=512)


class NotificationOut(BaseModel):
    id: uuid.UUID
    kind: str
    level: str
    title: str
    message: str
    link: str
    read: bool
    created_at: datetime


class NotificationsOut(BaseModel):
    items: list[NotificationOut]
    unread: int


class MarkReadIn(BaseModel):
    ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
