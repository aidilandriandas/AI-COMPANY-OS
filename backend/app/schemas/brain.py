"""Schema API Brain."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class LinkOut(BaseModel):
    target: str
    path: str | None
    heading: str | None = None
    alias: str | None = None
    origin: str
    resolved: bool


class BacklinkOut(BaseModel):
    path: str
    title: str


class SecretFindingOut(BaseModel):
    kind: str
    line: int


class NoteOut(BaseModel):
    path: str
    content: str
    content_hash: str
    frontmatter: dict[str, Any]
    frontmatter_error: str | None
    body: str
    title: str
    note_type: str
    trust: str
    locked: bool
    pinned: bool
    size_bytes: int
    modified_at: datetime | None
    secret_findings: list[SecretFindingOut]
    outgoing_links: list[LinkOut]
    backlinks: list[BacklinkOut]
    obsidian_uri: str
    can_edit: bool


class NoteWrite(BaseModel):
    path: str = Field(min_length=4, max_length=240)
    content: str = Field(max_length=10 * 1024 * 1024)
    base_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    message: str = Field(default="", max_length=200)


class NotePreviewRequest(BaseModel):
    path: str = Field(min_length=4, max_length=240)
    content: str = Field(max_length=10 * 1024 * 1024)


class NotePreviewOut(BaseModel):
    path: str
    exists: bool
    content: str
    content_hash: str
    diff: str
    lines_added: int
    lines_removed: int
    secret_findings: list[SecretFindingOut]
    errors: list[str]
    warnings: list[str]


class WriteResultOut(BaseModel):
    path: str
    content_hash: str
    commit: str | None
    created: bool
    lines_added: int
    lines_removed: int


class NoteDelete(BaseModel):
    path: str = Field(min_length=4, max_length=240)
    base_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirm: Literal[True]


class RestoreRequest(BaseModel):
    path: str = Field(min_length=4, max_length=240)
    commit: str = Field(pattern=r"^[0-9a-f]{7,40}$")
    base_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class CommitOut(BaseModel):
    commit: str
    short: str
    author: str
    date: str
    message: str


class VersionOut(BaseModel):
    path: str
    commit: str
    content: str
    diff: str


class SearchHitOut(BaseModel):
    path: str
    title: str
    note_type: str
    mission: str | None
    trust: str
    score: float
    snippet: str
    match: str


class SearchOut(BaseModel):
    query: str
    mode: str
    embedding_model: str | None
    embedding_is_mock: bool
    results: list[SearchHitOut]


class NoteSummaryOut(BaseModel):
    path: str
    title: str
    note_type: str
    mission: str | None
    agent: str | None
    status: str | None
    trust: str
    tags: list[str]
    locked: bool
    pinned: bool
    has_secrets: bool
    updated: str | None
    file_mtime: datetime | None


class FacetsOut(BaseModel):
    types: list[str]
    missions: list[str]
    agents: list[str]
    tags: list[str]


class ContextRequest(BaseModel):
    agent: str | None = Field(default=None, max_length=128)
    mission: str | None = Field(default=None, max_length=128)
    task_path: str | None = Field(default=None, max_length=240)
    query: str | None = Field(default=None, max_length=500)
    max_tokens: int | None = Field(default=None, ge=256, le=200_000)


class ContextItemOut(BaseModel):
    path: str
    title: str
    trust: str
    tokens: int
    truncated: bool
    reason: str


class ContextSectionOut(BaseModel):
    key: str
    title: str
    tokens: int
    items: list[ContextItemOut]


class ContextOut(BaseModel):
    content: str
    token_budget: int
    token_estimate: int
    token_estimate_note: str = "Perkiraan (~4 karakter/token); jumlah sebenarnya tergantung tokenizer model."
    sections: list[ContextSectionOut]
    omitted: list[dict[str, str]]


class SyncOut(BaseModel):
    added: int
    updated: int
    removed: int
    skipped: int
    secret_flagged: int
    embeddings_updated: int
    commit: str | None
    finished_at: str | None
    error: str | None
