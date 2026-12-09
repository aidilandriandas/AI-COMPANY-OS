"""Website + Growth & Startup Builder API (Phase 9).

Pratinjau situs dibuka di iframe lewat URL bertanda tangan HMAC berumur pendek **di path**
(`/sites/{version}/{sig}/index.html`) agar tautan relatif antarhalaman tetap jalan. Respons pratinjau selalu
membawa CSP `sandbox` (tanpa skrip, origin terisolasi). Token sesi TIDAK pernah masuk URL.
"""

from __future__ import annotations

import mimetypes
import uuid
from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.content_routes import _detail, _mission_names, _summary
from backend.app.api.mission_routes import actor_of
from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import Artifact, ArtifactVersion, Mission, PublishJob
from backend.app.schemas.content import ReproduceIn
from backend.app.schemas.projects import (
    DocumentOut,
    PreviewUrlOut,
    ProjectDetail,
    ProjectIn,
    ProjectSummary,
    ProjectToolsOut,
    SourceFileOut,
    TrafficReport,
)
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import content as content_service
from backend.app.services import projects as project_service
from backend.app.services import publishing as publishing_service
from backend.app.services.audit import RequestContext
from backend.app.services.errors import ForbiddenError, NotFoundError

router = APIRouter(prefix="/api/v1")
READ = require_permission("missions:read")
MANAGE = require_permission("missions:manage")

PREVIEW_CSP = (
    "sandbox; default-src 'none'; img-src 'self' data:; style-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
)


def _project(db: Session, artifact_id: uuid.UUID) -> Artifact:
    artifact = content_service.get_artifact(db, artifact_id)
    if artifact.kind not in project_service.KINDS:
        raise NotFoundError("Proyek website/startup tidak ditemukan.")
    return artifact


def _version(db: Session, artifact: Artifact, number: int | None) -> ArtifactVersion:
    return content_service._version(db, artifact, number or artifact.current_version)  # noqa: SLF001


def _project_detail(db: Session, settings: Settings, artifact: Artifact, number: int | None) -> ProjectDetail:
    base = _detail(db, artifact, number)
    version = _version(db, artifact, number)
    return ProjectDetail(
        **base.model_dump(),
        site_url=project_service.live_url(db, artifact.id),
        project=project_service.project_view(db, settings, artifact, version),
    )


@router.get("/projects/tools", response_model=ProjectToolsOut, tags=["projects"])
def tools(settings: Settings = Depends(get_settings), _: CurrentUser = Depends(READ)) -> ProjectToolsOut:
    return ProjectToolsOut(**project_service.tools_status(settings))


@router.get("/projects", response_model=list[ProjectSummary], tags=["projects"])
def list_projects(
    kind: str | None = Query(default=None, pattern="^(website|startup)$"),
    mission_id: uuid.UUID | None = None,
    include_archived: bool = False,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[ProjectSummary]:
    names = _mission_names(db)
    out = []
    for artifact in content_service.list_artifacts(
        db,
        mission_id=mission_id,
        include_archived=include_archived,
        kinds=(kind,) if kind else project_service.KINDS,
    ):
        version = _version(db, artifact, None)
        out.append(
            ProjectSummary(
                **_summary(db, artifact, version, names.get(artifact.mission_id, "")),
                site_url=project_service.live_url(db, artifact.id),
            )
        )
    return out


@router.post(
    "/missions/{mission_id}/projects", response_model=ProjectDetail, status_code=201, tags=["projects"]
)
def create_project(
    mission_id: uuid.UUID,
    payload: ProjectIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> ProjectDetail:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise NotFoundError("Misi tidak ditemukan.")

    def facts(items: list) -> list[project_service.FactIn]:  # type: ignore[type-arg]
        return [project_service.FactIn(**f.model_dump()) for f in items]

    data = project_service.ProjectInput(
        kind=payload.kind,
        name=payload.name,
        tagline=payload.tagline,
        description=payload.description,
        topic=payload.topic,
        base_url=payload.base_url,
        contact_email=payload.contact_email,
        articles=[
            project_service.ArticleIn(title=a.title, summary=a.summary, facts=facts(a.facts))
            for a in payload.articles
        ],
        problem=payload.problem,
        solution=payload.solution,
        audience=payload.audience,
        differentiation=payload.differentiation,
        revenue_model=payload.revenue_model,
        features=[project_service.FeatureIn(**f.model_dump()) for f in payload.features],
        facts=facts(payload.facts),
        platforms=payload.platforms,
    )
    artifact = project_service.create_project(
        db,
        settings,
        actor_of(current),
        mission,
        data,
        start=payload.start,
        context=RequestContext.from_request(request),
    )
    return _project_detail(db, settings, artifact, None)


@router.get("/projects/{artifact_id}", response_model=ProjectDetail, tags=["projects"])
def get_project(
    artifact_id: uuid.UUID,
    version: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> ProjectDetail:
    return _project_detail(db, settings, _project(db, artifact_id), version)


@router.post("/projects/{artifact_id}/reproduce", response_model=ProjectDetail, tags=["projects"])
def reproduce(
    artifact_id: uuid.UUID,
    payload: ReproduceIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> ProjectDetail:
    artifact = _project(db, artifact_id)
    content_service.reproduce(
        db, settings, actor_of(current), artifact, payload.note, context=RequestContext.from_request(request)
    )
    return _project_detail(db, settings, artifact, None)


@router.post("/projects/{artifact_id}/archive", response_model=ProjectDetail, tags=["projects"])
def archive(
    artifact_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> ProjectDetail:
    artifact = _project(db, artifact_id)
    content_service.archive(db, actor_of(current), artifact, context=RequestContext.from_request(request))
    return _project_detail(db, settings, artifact, None)


@router.get("/projects/{artifact_id}/preview-url", response_model=PreviewUrlOut, tags=["projects"])
def preview_url(
    artifact_id: uuid.UUID,
    version: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> PreviewUrlOut:
    row = _version(db, _project(db, artifact_id), version)
    project_service.site_file(settings, row, "index.html")  # 404 bila situs belum dibangun
    signature, expires = project_service.sign_site(settings, row.id)
    return PreviewUrlOut(
        url=f"/api/v1/sites/{row.id}/{quote(signature, safe='')}/index.html",
        expires_at=datetime.fromtimestamp(expires, UTC),
    )


@router.get("/sites/{version_id}/{sig}/{path:path}", tags=["projects"], include_in_schema=False)
def site_preview(
    version_id: uuid.UUID,
    sig: str,
    path: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    if len(sig) > 200 or not project_service.verify_site(settings, version_id, sig):
        raise ForbiddenError("Tautan pratinjau tidak sah atau kedaluwarsa. Muat ulang halaman.")
    version = db.get(ArtifactVersion, version_id)
    if version is None:
        raise NotFoundError("Versi tidak ditemukan.")
    file = project_service.site_file(settings, version, path)
    mime = {
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".svg": "image/svg+xml",
        ".xml": "application/xml",
        ".txt": "text/plain; charset=utf-8",
        ".png": "image/png",
    }.get(file.suffix.lower()) or (mimetypes.guess_type(file.name)[0] or "application/octet-stream")
    return FileResponse(
        file,
        media_type=mime,
        headers={
            "Cache-Control": "private, max-age=60",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": PREVIEW_CSP,
            "Referrer-Policy": "no-referrer",
        },
    )


@router.get("/projects/{artifact_id}/documents/{name}", response_model=DocumentOut, tags=["projects"])
def document(
    artifact_id: uuid.UUID,
    name: str,
    version: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> DocumentOut:
    row = _version(db, _project(db, artifact_id), version)
    docs = {d["name"]: d["title"] for d in (row.script or {}).get("documents", [])}
    if name not in docs:
        raise NotFoundError("Dokumen tidak ditemukan.")
    return DocumentOut(name=name, title=docs[name], text=project_service.document_text(settings, row, name))


@router.get("/projects/{artifact_id}/mvp/{path:path}", response_model=SourceFileOut, tags=["projects"])
def mvp_source(
    artifact_id: uuid.UUID,
    path: str,
    version: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> SourceFileOut:
    row = _version(db, _project(db, artifact_id), version)
    files = ((row.script or {}).get("mvp") or {}).get("manifest") or {}
    if path not in files:
        raise NotFoundError("File tidak ditemukan.")
    return SourceFileOut(path=path, text=project_service.mvp_file(settings, row, path))


@router.get("/projects/{artifact_id}/report", response_model=TrafficReport, tags=["projects"])
def traffic_report(
    artifact_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> TrafficReport:
    artifact = _project(db, artifact_id)
    jobs = list(
        db.scalars(
            select(PublishJob)
            .where(PublishJob.artifact_id == artifact.id)
            .order_by(PublishJob.created_at.desc())
        )
    )
    platforms = publishing_service.PLATFORMS

    def row(job: PublishJob) -> dict:  # type: ignore[type-arg]
        return {
            "platform": job.platform,
            "label": platforms.get(job.platform, {}).get("label", job.platform),
            "status": job.status,
            "mode": job.mode,
            "mock": job.is_mock,
            "url": job.external_url,
            "published_at": job.published_at,
            "scheduled_at": job.scheduled_at,
        }

    deploys = [row(j) for j in jobs if platforms.get(j.platform, {}).get("kind") == "deploy"]
    posts = [row(j) for j in jobs if platforms.get(j.platform, {}).get("kind") == "social"]
    return TrafficReport(
        artifact_id=str(artifact.id),
        site_url=project_service.live_url(db, artifact.id),
        deploys=deploys,
        posts=posts,
        analytics_connected=False,
        note=(
            "Data pengunjung belum tersedia: belum ada provider analytics yang terhubung. Laporan ini hanya "
            "berisi status deploy & posting promosi yang tercatat. Angka trafik TIDAK dikarang."
        ),
    )
