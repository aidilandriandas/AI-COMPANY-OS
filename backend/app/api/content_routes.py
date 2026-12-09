"""Content Factory & Content/Asset Library API (Phase 7).

Pemutar video di browser tidak bisa mengirim header Authorization, jadi file media diputar lewat URL
bertanda tangan HMAC per file yang berumur pendek (`GET /content/assets/{id}/url` → `/media/{id}?sig=`).
Token sesi TIDAK pernah dimasukkan ke URL. Endpoint `/media` mendukung HTTP Range (seek video).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.content import qc as qc_engine
from ai_engine.web import audit as web_audit
from backend.app.api.mission_routes import actor_of
from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import (
    AiEmployee,
    Artifact,
    ArtifactVersion,
    FactClaim,
    MediaAsset,
    Mission,
    QualityCheck,
    ResearchSource,
    TaskRun,
)
from backend.app.schemas.content import (
    AssetOut,
    ClaimOut,
    ContentDetail,
    ContentSummary,
    MediaUrlOut,
    ProductionIn,
    QualityOut,
    ReproduceIn,
    SourceOut,
    StageOut,
    ToolsStatusOut,
    VersionBrief,
)
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import content as content_service
from backend.app.services import projects as project_service
from backend.app.services.audit import RequestContext
from backend.app.services.errors import ForbiddenError, NotFoundError

router = APIRouter(prefix="/api/v1")
READ = require_permission("missions:read")
MANAGE = require_permission("missions:manage")


# ---------------------------------------------------------------------------- mappers


def _version_brief(v: ArtifactVersion) -> VersionBrief:
    return VersionBrief(
        version=v.version,
        status=v.status,
        stage=v.stage,
        qc_score=v.qc_score,
        qc_passed=v.qc_passed,
        duration_seconds=v.duration_seconds,
        video_sha256=v.video_sha256,
        metadata_hash=v.metadata_hash,
        revision_note=v.revision_note,
        last_error=v.last_error,
        created_at=v.created_at,
        completed_at=v.completed_at,
    )


def _summary(db: Session, artifact: Artifact, version: ArtifactVersion, mission_name: str) -> dict:
    assets = content_service.assets_of(db, version.id)
    by_kind = {a.kind: a for a in assets}
    tasks = content_service.version_tasks(db, version.id)
    return {
        "id": artifact.id,
        "kind": artifact.kind,
        "mission_id": artifact.mission_id,
        "mission_name": mission_name,
        "title": artifact.title,
        "slug": artifact.slug,
        "topic": artifact.topic,
        "status": artifact.status,
        "platforms": artifact.platforms,
        "current_version": artifact.current_version,
        "version": _version_brief(version),
        "stages_done": sum(1 for t in tasks if t.status == "done"),
        "stages_total": len(tasks),
        "thumbnail_asset_id": by_kind["thumbnail"].id if "thumbnail" in by_kind else None,
        "video_asset_id": by_kind["video"].id if "video" in by_kind else None,
        "preview_asset_id": by_kind["preview"].id if "preview" in by_kind else None,
        "voice_label": version.voice.get("label"),
        "voice_mock": bool(version.voice.get("mock")),
        "size_bytes": version.size_bytes,
        "storage_dir": f"storage/{version.storage_dir}",
        "created_by_label": artifact.created_by_label,
        "created_at": artifact.created_at,
        "updated_at": max(artifact.updated_at, version.updated_at),
    }


def _mission_names(db: Session) -> dict[uuid.UUID, str]:
    return dict(db.execute(select(Mission.id, Mission.name)).all())  # type: ignore[arg-type]


def _detail(db: Session, artifact: Artifact, number: int | None) -> ContentDetail:
    version = content_service._version(db, artifact, number or artifact.current_version)
    mission = db.get(Mission, artifact.mission_id)
    base = _summary(db, artifact, version, mission.name if mission else "")
    employees = {
        e.id: e for e in db.scalars(select(AiEmployee).where(AiEmployee.mission_id == artifact.mission_id))
    }
    assets = [
        AssetOut(
            id=a.id,
            kind=a.kind,
            path=f"storage/{a.path}",
            name=a.path.rsplit("/", 1)[-1],
            sha256=a.sha256,
            size_bytes=a.size_bytes,
            mime=a.mime,
            duration_seconds=a.duration_seconds,
            origin=a.origin,
            license=a.license,
            provider=a.provider,
            is_mock=a.is_mock,
            producer=employees[a.producer_employee_id].name if a.producer_employee_id in employees else None,
        )
        for a in content_service.assets_of(db, version.id)
    ]
    stages: list[StageOut] = []
    for task in content_service.version_tasks(db, version.id):
        run = db.scalar(select(TaskRun).where(TaskRun.task_id == task.id).order_by(TaskRun.created_at.desc()))
        employee = task.assignee
        stages.append(
            StageOut(
                stage=task.stage,
                title=(
                    content_service.STAGE_TITLES if artifact.kind == "video" else project_service.STAGE_TITLES
                ).get(task.stage, task.stage),
                task_id=task.id,
                task_status=task.status,
                employee_name=employee.name if employee else None,
                employee_title=employee.title if employee else None,
                run_id=run.id if run else None,
                run_status=run.status if run else None,
                last_error=run.last_error if run and run.status == "failed" else "",
            )
        )
    check = db.scalar(select(QualityCheck).where(QualityCheck.version_id == version.id))
    quality = (
        QualityOut(
            total=check.total,
            passed=check.passed,
            hard_fail=check.hard_fail,
            pass_score=qc_engine.PASS_SCORE if artifact.kind == "video" else web_audit.PASS_SCORE,
            scores=check.scores,
            weights=qc_engine.WEIGHTS if artifact.kind == "video" else web_audit.WEIGHTS,
            labels=qc_engine.LABELS if artifact.kind == "video" else web_audit.LABELS,
            hard_fails=check.hard_fails,
            findings=check.findings,
            probe=(check.measurements or {}).get("probe", {}),
            checked_by_label=check.checked_by_label,
            created_at=check.created_at,
        )
        if check
        else None
    )
    sources = db.scalars(
        select(ResearchSource).where(ResearchSource.version_id == version.id).order_by(ResearchSource.key)
    )
    claims = db.scalars(select(FactClaim).where(FactClaim.version_id == version.id).order_by(FactClaim.key))
    versions = db.scalars(
        select(ArtifactVersion)
        .where(ArtifactVersion.artifact_id == artifact.id)
        .order_by(ArtifactVersion.version)
    )
    return ContentDetail(
        **base,
        brief=artifact.brief,
        brain_path=artifact.brain_path,
        versions=[_version_brief(v) for v in versions],
        selected_version=version.version,
        script=version.script,
        voice=version.voice,
        platform_metadata=version.platform_metadata,
        sources=[
            SourceOut(key=s.key, title=s.title, url=s.url, kind=s.kind, trust=s.trust, note_path=s.note_path)
            for s in sources
        ],
        claims=[
            ClaimOut(
                key=c.key,
                text=c.text,
                source_key=c.source_key,
                important=c.important,
                status=c.status,
                confidence=c.confidence,
                method=c.method,
                reason=c.reason,
                used_in_script=c.used_in_script,
            )
            for c in claims
        ],
        quality=quality,
        assets=assets,
        stages=stages,
    )


# ---------------------------------------------------------------------------- routes


@router.get("/content/tools", response_model=ToolsStatusOut, tags=["content"])
def tools(settings: Settings = Depends(get_settings), _: CurrentUser = Depends(READ)) -> ToolsStatusOut:
    return ToolsStatusOut(**content_service.tools_status(settings))


@router.get("/content", response_model=list[ContentSummary], tags=["content"])
def list_content(
    mission_id: uuid.UUID | None = None,
    status: str | None = Query(default=None, max_length=24),
    include_archived: bool = False,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[ContentSummary]:
    names = _mission_names(db)
    result = []
    for artifact in content_service.list_artifacts(
        db, mission_id=mission_id, status=status, include_archived=include_archived
    ):
        version = content_service._version(db, artifact, artifact.current_version)
        result.append(ContentSummary(**_summary(db, artifact, version, names.get(artifact.mission_id, ""))))
    return result


@router.post(
    "/missions/{mission_id}/content", response_model=ContentDetail, status_code=201, tags=["content"]
)
def create_content(
    mission_id: uuid.UUID,
    payload: ProductionIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> ContentDetail:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise NotFoundError("Misi tidak ditemukan.")
    data = content_service.ProductionInput(
        title=payload.title,
        topic=payload.topic,
        angle=payload.angle,
        facts=[content_service.FactInput(**f.model_dump()) for f in payload.facts],
        platforms=payload.platforms,
    )
    artifact = content_service.create_production(
        db,
        settings,
        actor_of(current),
        mission,
        data,
        start=payload.start,
        context=RequestContext.from_request(request),
    )
    return _detail(db, artifact, None)


@router.get("/content/{artifact_id}", response_model=ContentDetail, tags=["content"])
def get_content(
    artifact_id: uuid.UUID,
    version: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> ContentDetail:
    return _detail(db, content_service.get_artifact(db, artifact_id), version)


@router.post("/content/{artifact_id}/reproduce", response_model=ContentDetail, tags=["content"])
def reproduce(
    artifact_id: uuid.UUID,
    payload: ReproduceIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> ContentDetail:
    artifact = content_service.get_artifact(db, artifact_id)
    content_service.reproduce(
        db, settings, actor_of(current), artifact, payload.note, context=RequestContext.from_request(request)
    )
    return _detail(db, artifact, None)


@router.post("/content/{artifact_id}/archive", response_model=ContentDetail, tags=["content"])
def archive_content(
    artifact_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(MANAGE),
) -> ContentDetail:
    artifact = content_service.get_artifact(db, artifact_id)
    content_service.archive(db, actor_of(current), artifact, context=RequestContext.from_request(request))
    return _detail(db, artifact, None)


@router.get("/content/assets/{asset_id}/url", response_model=MediaUrlOut, tags=["content"])
def media_url(
    asset_id: uuid.UUID,
    download: bool = False,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> MediaUrlOut:
    asset = db.get(MediaAsset, asset_id)
    if asset is None:
        raise NotFoundError("Aset tidak ditemukan.")
    content_service.asset_file(settings, asset)  # pastikan file benar-benar ada
    signature, expires = content_service.sign_media(settings, asset.id)
    url = f"/api/v1/media/{asset.id}?sig={quote(signature)}" + ("&download=1" if download else "")
    return MediaUrlOut(
        url=url,
        expires_at=datetime.fromtimestamp(expires, UTC),
        mime=asset.mime,
        name=asset.path.rsplit("/", 1)[-1],
    )


@router.get("/media/{asset_id}", tags=["content"], include_in_schema=False)
def media(
    asset_id: uuid.UUID,
    sig: str = Query(min_length=10, max_length=200),
    download: bool = False,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    if not content_service.verify_media(settings, asset_id, sig):
        raise ForbiddenError("Tautan media tidak sah atau kedaluwarsa. Muat ulang halaman.")
    asset = db.get(MediaAsset, asset_id)
    if asset is None:
        raise NotFoundError("Aset tidak ditemukan.")
    path = content_service.asset_file(settings, asset)
    artifact = db.get(Artifact, asset.artifact_id)
    version = db.get(ArtifactVersion, asset.version_id)
    name = asset.path.rsplit("/", 1)[-1]
    if download and artifact and version:
        name = f"{artifact.slug}-v{version.version}-{name}"
    return FileResponse(
        path,
        media_type=asset.mime,
        filename=name if download else None,
        content_disposition_type="attachment" if download else "inline",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
            # HTML/SVG hasil generator dibuka tanpa hak skrip & tanpa origin dashboard
            "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self' data:; style-src 'self'",
        },
    )
