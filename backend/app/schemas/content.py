"""Skema API Content Factory & Content/Asset Library (Phase 7)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class FactIn(BaseModel):
    claim: str = Field(max_length=400)
    source_url: str = Field(default="", max_length=500)
    source_title: str = Field(default="", max_length=200)
    important: bool = True


class ProductionIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    topic: str = Field(default="", max_length=300)
    angle: str = Field(default="", max_length=300)
    facts: list[FactIn] = Field(default_factory=list, max_length=8)
    platforms: list[str] = Field(default_factory=list, max_length=8)
    start: bool = True


class ReproduceIn(BaseModel):
    note: str = Field(default="", max_length=1000)


class AssetOut(BaseModel):
    id: uuid.UUID
    kind: str
    path: str
    name: str
    sha256: str
    size_bytes: int
    mime: str
    duration_seconds: float | None
    origin: str
    license: str
    provider: str
    is_mock: bool
    producer: str | None


class SourceOut(BaseModel):
    key: str
    title: str
    url: str
    kind: str
    trust: str
    note_path: str


class ClaimOut(BaseModel):
    key: str
    text: str
    source_key: str
    important: bool
    status: str
    confidence: float
    method: str
    reason: str
    used_in_script: bool


class QualityOut(BaseModel):
    total: float
    passed: bool
    hard_fail: bool
    pass_score: int
    scores: dict[str, float]
    weights: dict[str, int]
    labels: dict[str, str]
    hard_fails: list[str]
    findings: list[dict[str, Any]]
    probe: dict[str, Any]
    checked_by_label: str
    created_at: datetime


class StageOut(BaseModel):
    stage: str
    title: str
    task_id: uuid.UUID
    task_status: str
    employee_name: str | None
    employee_title: str | None
    run_id: uuid.UUID | None
    run_status: str | None
    last_error: str


class VersionBrief(BaseModel):
    version: int
    status: str
    stage: str
    qc_score: float | None
    qc_passed: bool | None
    duration_seconds: float | None
    video_sha256: str
    metadata_hash: str
    revision_note: str
    last_error: str
    created_at: datetime
    completed_at: datetime | None


class ContentSummary(BaseModel):
    id: uuid.UUID
    kind: str = "video"
    mission_id: uuid.UUID
    mission_name: str
    title: str
    slug: str
    topic: str
    status: str
    platforms: list[str]
    current_version: int
    version: VersionBrief
    stages_done: int
    stages_total: int
    thumbnail_asset_id: uuid.UUID | None
    video_asset_id: uuid.UUID | None
    preview_asset_id: uuid.UUID | None
    voice_label: str | None
    voice_mock: bool
    size_bytes: int | None
    storage_dir: str
    created_by_label: str
    created_at: datetime
    updated_at: datetime


class ContentDetail(ContentSummary):
    brief: dict[str, Any]
    brain_path: str
    versions: list[VersionBrief]
    selected_version: int
    script: dict[str, Any]
    voice: dict[str, Any]
    platform_metadata: dict[str, Any]
    sources: list[SourceOut]
    claims: list[ClaimOut]
    quality: QualityOut | None
    assets: list[AssetOut]
    stages: list[StageOut]


class MediaUrlOut(BaseModel):
    url: str
    expires_at: datetime
    mime: str
    name: str


class ToolsStatusOut(BaseModel):
    ffmpeg: dict[str, Any]
    tts: dict[str, Any]
    script_writer: dict[str, Any]
    metadata_writer: dict[str, Any]
    search: dict[str, Any]
    visuals: dict[str, Any]
    render_preset: str
    storage_videos_bytes: int
    storage_videos_path: str
    platforms: dict[str, str]
