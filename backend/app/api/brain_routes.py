"""API Brain (Brain Explorer v1): file tree, catatan, editor, pencarian, riwayat, context builder."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import ContextSnapshot, MemoryNote
from backend.app.schemas.brain import (
    CommitOut,
    ContextOut,
    ContextRequest,
    FacetsOut,
    NoteDelete,
    NoteOut,
    NotePreviewOut,
    NotePreviewRequest,
    NoteSummaryOut,
    NoteWrite,
    RestoreRequest,
    SearchHitOut,
    SearchOut,
    SyncOut,
    VersionOut,
    WriteResultOut,
)
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services.audit import RequestContext
from backend.app.services.brain import explorer
from backend.app.services.brain import index as brain_index
from backend.app.services.brain.context import build_context
from backend.app.services.brain.service import BrainActor, BrainNotFound, BrainService

router = APIRouter(prefix="/api/v1/brain", tags=["brain"])


def get_brain(settings: Settings = Depends(get_settings)) -> BrainService:
    return BrainService(settings)


def _actor(current: CurrentUser) -> BrainActor:
    return BrainActor("human", current.user.username, current.user.id)


@router.get("/tree")
def tree(
    _: CurrentUser = Depends(require_permission("brain:read")),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> list[dict[str, Any]]:
    return brain.tree(db)


@router.get("/notes", response_model=list[NoteSummaryOut])
def list_notes(
    note_type: str | None = Query(default=None, alias="type", max_length=32),
    mission: str | None = Query(default=None, max_length=128),
    agent: str | None = Query(default=None, max_length=128),
    tag: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=200, ge=1, le=1000),
    _: CurrentUser = Depends(require_permission("brain:read")),
    db: Session = Depends(get_db),
) -> list[NoteSummaryOut]:
    stmt = select(MemoryNote).order_by(MemoryNote.path).limit(limit)
    if note_type:
        stmt = stmt.where(MemoryNote.note_type == note_type)
    if mission:
        stmt = stmt.where(MemoryNote.mission == mission)
    if agent:
        stmt = stmt.where(MemoryNote.agent == agent)
    if tag:
        stmt = stmt.where(MemoryNote.tags.any(tag))
    return [
        NoteSummaryOut(
            path=n.path,
            title=n.title,
            note_type=n.note_type,
            mission=n.mission,
            agent=n.agent,
            status=n.status,
            trust=n.trust,
            tags=list(n.tags),
            locked=n.locked,
            pinned=n.pinned,
            has_secrets=n.has_secrets,
            updated=n.note_updated,
            file_mtime=n.file_mtime,
        )
        for n in db.scalars(stmt)
    ]


@router.get("/facets", response_model=FacetsOut)
def facets(
    _: CurrentUser = Depends(require_permission("brain:read")), db: Session = Depends(get_db)
) -> FacetsOut:
    def distinct(column: Any) -> list[str]:
        return [
            v for v in db.scalars(select(column).where(column.is_not(None)).distinct().order_by(column)) if v
        ]

    tags = db.scalars(select(func.unnest(MemoryNote.tags).label("t")).distinct().order_by("t")).all()
    return FacetsOut(
        types=distinct(MemoryNote.note_type),
        missions=distinct(MemoryNote.mission),
        agents=distinct(MemoryNote.agent),
        tags=list(tags),
    )


@router.get("/note", response_model=NoteOut)
def read_note(
    path: str = Query(min_length=4, max_length=240),
    current: CurrentUser = Depends(require_permission("brain:read")),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> NoteOut:
    doc = brain.read_note(db, path)
    return NoteOut(**doc.__dict__, can_edit=current.has("brain:write"))


@router.post("/note/preview", response_model=NotePreviewOut)
def preview_note(
    payload: NotePreviewRequest,
    current: CurrentUser = Depends(require_permission("brain:read", "brain:write")),
    brain: BrainService = Depends(get_brain),
) -> NotePreviewOut:
    result = brain.preview(_actor(current), payload.path, payload.content)
    return NotePreviewOut(**result.__dict__)


@router.put("/note", response_model=WriteResultOut)
def write_note(
    payload: NoteWrite,
    request: Request,
    current: CurrentUser = Depends(require_permission("brain:read", "brain:write")),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> WriteResultOut:
    result = brain.write_note(
        db,
        _actor(current),
        payload.path,
        payload.content,
        base_hash=payload.base_hash,
        message=payload.message,
        context=RequestContext.from_request(request),
    )
    return WriteResultOut(**result.__dict__)


@router.post("/note/delete")
def delete_note(
    payload: NoteDelete,
    request: Request,
    current: CurrentUser = Depends(require_permission("brain:read", "brain:write")),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> dict[str, str | None]:
    commit = brain.delete_note(
        db,
        _actor(current),
        payload.path,
        base_hash=payload.base_hash,
        context=RequestContext.from_request(request),
    )
    return {"path": payload.path, "commit": commit}


@router.get("/search", response_model=SearchOut)
def search(
    q: str = Query(min_length=1, max_length=300),
    mode: Literal["keyword", "semantic", "hybrid"] = "hybrid",
    note_type: str | None = Query(default=None, alias="type", max_length=32),
    mission: str | None = Query(default=None, max_length=128),
    tag: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=20, ge=1, le=100),
    _: CurrentUser = Depends(require_permission("brain:read")),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> SearchOut:
    embedder = brain.embedder()
    filters = brain_index.SearchFilters(note_type=note_type, mission=mission, tag=tag)
    if mode == "keyword" or embedder is None:
        hits = brain_index.keyword_search(db, q, limit, filters)
        mode = "keyword"
    elif mode == "semantic":
        hits = brain_index.semantic_search(db, q, embedder, limit, filters)
    else:
        hits = brain_index.hybrid_search(db, q, embedder, limit, filters)
    return SearchOut(
        query=q,
        mode=mode,
        embedding_model=embedder.model if embedder else None,
        embedding_is_mock=bool(embedder and embedder.name == "mock"),
        results=[SearchHitOut(**h.__dict__) for h in hits],
    )


@router.get("/history", response_model=list[CommitOut])
def history(
    path: str = Query(min_length=4, max_length=240),
    limit: int = Query(default=50, ge=1, le=500),
    _: CurrentUser = Depends(require_permission("brain:read")),
    brain: BrainService = Depends(get_brain),
) -> list[CommitOut]:
    return [CommitOut(**c.__dict__) for c in brain.history(path, limit)]


@router.get("/history/version", response_model=VersionOut)
def version(
    path: str = Query(min_length=4, max_length=240),
    commit: str = Query(pattern=r"^[0-9a-f]{7,40}$"),
    _: CurrentUser = Depends(require_permission("brain:read")),
    brain: BrainService = Depends(get_brain),
) -> VersionOut:
    from brain_engine.security.secret_scanner import scan_text

    content = brain.version(path, commit)
    diff = brain.commit_diff(path, commit)
    if scan_text(content, brain.settings.secret_values()):
        content, diff = "", ""
    return VersionOut(path=path, commit=commit, content=content, diff=diff)


@router.post("/history/restore", response_model=WriteResultOut)
def restore(
    payload: RestoreRequest,
    request: Request,
    current: CurrentUser = Depends(require_permission("brain:read", "brain:write")),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> WriteResultOut:
    result = brain.restore(
        db,
        _actor(current),
        payload.path,
        payload.commit,
        base_hash=payload.base_hash,
        context=RequestContext.from_request(request),
    )
    return WriteResultOut(**result.__dict__)


@router.post("/sync", response_model=SyncOut)
def sync(
    current: CurrentUser = Depends(require_permission("brain:read", "brain:write")),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> SyncOut:
    result = brain.sync(db, actor_label=f"sinkronisasi manual oleh {current.user.username}")
    return SyncOut(**result.summary())


@router.get("/health")
def health(
    _: CurrentUser = Depends(require_permission("brain:read")),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> dict[str, Any]:
    return brain.health(db)


@router.post("/context", response_model=ContextOut)
def context_preview(
    payload: ContextRequest,
    _: CurrentUser = Depends(require_permission("brain:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ContextOut:
    built = build_context(
        db,
        settings,
        agent=payload.agent,
        mission=payload.mission,
        task_path=payload.task_path,
        query=payload.query,
        max_tokens=payload.max_tokens,
    )
    return ContextOut(
        content=built.content,
        token_budget=built.token_budget,
        token_estimate=built.token_estimate,
        sections=built.sections_dict(),  # type: ignore[arg-type]
        omitted=built.omitted,
    )


# ------------------------------------------------------------------ Phase 10: Brain Explorer lanjutan

READ = require_permission("brain:read")
WRITE = require_permission("brain:read", "brain:write")


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    mission: str | None = Field(default=None, max_length=128)


class ResolveIn(BaseModel):
    path: str = Field(min_length=8, max_length=255)
    approve: bool
    note: str = Field(default="", max_length=500)


class FlagsIn(BaseModel):
    path: str = Field(min_length=1, max_length=255)
    base_hash: str = Field(min_length=64, max_length=64)
    pinned: bool | None = None
    locked: bool | None = None
    archived: bool | None = None


@router.get("/graph")
def graph_view(
    mission: str | None = Query(default=None, max_length=128),
    note_type: str | None = Query(default=None, alias="type", max_length=32),
    limit: int = Query(default=300, ge=1, le=1000),
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return explorer.graph(db, mission=mission, note_type=note_type, limit=limit)


@router.post("/ask")
def ask_brain(
    payload: AskIn,
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> dict[str, Any]:
    return explorer.ask(db, brain, payload.question, mission=payload.mission)


@router.get("/mind")
def agent_mind(
    agent: str = Query(min_length=1, max_length=128),
    limit: int = Query(default=20, ge=1, le=100),
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return explorer.mind(db, agent, limit=limit)


@router.get("/mind/{snapshot_id}")
def agent_mind_snapshot(
    snapshot_id: uuid.UUID,
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    snapshot = db.get(ContextSnapshot, snapshot_id)
    if snapshot is None:
        raise BrainNotFound("Snapshot konteks tidak ditemukan.")
    return explorer.snapshot_out(snapshot)


@router.get("/inbox")
def memory_inbox(
    include_resolved: bool = False,
    _: CurrentUser = Depends(READ),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return explorer.inbox(db, include_resolved=include_resolved)


@router.post("/inbox/resolve")
def resolve_inbox(
    payload: ResolveIn,
    request: Request,
    current: CurrentUser = Depends(WRITE),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> dict[str, Any]:
    return explorer.resolve_proposal(
        db,
        brain,
        _actor(current),
        payload.path,
        approve=payload.approve,
        note=payload.note,
        context=RequestContext.from_request(request),
    )


@router.post("/note/flags")
def note_flags(
    payload: FlagsIn,
    request: Request,
    current: CurrentUser = Depends(WRITE),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> dict[str, Any]:
    return explorer.set_flags(
        db,
        brain,
        _actor(current),
        payload.path,
        base_hash=payload.base_hash,
        pinned=payload.pinned,
        locked=payload.locked,
        archived=payload.archived,
        context=RequestContext.from_request(request),
    )


@router.get("/timeline")
def brain_timeline(
    limit: int = Query(default=100, ge=1, le=500),
    mission: str | None = Query(default=None, max_length=128),
    _: CurrentUser = Depends(READ),
    brain: BrainService = Depends(get_brain),
) -> list[dict[str, Any]]:
    return explorer.timeline(brain, limit=limit, mission=mission)


@router.get("/export")
def export_vault(
    request: Request,
    current: CurrentUser = Depends(WRITE),
    brain: BrainService = Depends(get_brain),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    path, _count = explorer.export_zip(
        brain, settings.storage_root / "temp", _actor(current), RequestContext.from_request(request)
    )
    return FileResponse(
        path,
        media_type="application/zip",
        filename=f"ai-company-brain-{path.stem.split('-', 1)[1][:15]}.zip",
        background=BackgroundTask(path.unlink, missing_ok=True),
    )


@router.post("/keeper/run")
def run_keeper(
    _: CurrentUser = Depends(WRITE),
    db: Session = Depends(get_db),
    brain: BrainService = Depends(get_brain),
) -> dict[str, Any]:
    result = explorer.keeper_daily(db, brain)
    return result.__dict__
