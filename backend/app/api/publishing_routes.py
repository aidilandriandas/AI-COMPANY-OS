"""Approval Center, Publishing Center & notifikasi (Phase 8).

Keputusan review (approve / revisi / tolak / edit metadata) butuh `approval:decide` (hanya Manager, manusia).
Pengelolaan akun platform & antrean upload butuh `publishing:manage`. Callback OAuth adalah satu-satunya
endpoint tanpa login: diikat ke Manager pemohon lewat `state` sekali pakai (berumur 10 menit).
"""

from __future__ import annotations

import uuid
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.content_routes import _detail
from backend.app.api.mission_routes import actor_of
from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import Approval, Artifact, ArtifactVersion, MediaAsset, Mission, PublishJob
from backend.app.schemas.publishing import (
    ApproveIn,
    ChannelOut,
    ChannelUpdateIn,
    ChecklistIn,
    ConnectIn,
    ConnectOut,
    JobOut,
    ManualPackageOut,
    MarkPublishedIn,
    MarkReadIn,
    MetadataEditIn,
    MetadataRevisionOut,
    NotificationOut,
    NotificationsOut,
    PlanItem,
    PublishingStatusOut,
    RejectIn,
    ReviewBrief,
    ReviewPackageOut,
    RevisionIn,
)
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import policy as policy_service
from backend.app.services import publishing as svc
from backend.app.services.audit import RequestContext
from backend.app.services.errors import DomainError, ValidationFailed
from backend.app.services.run_queue import queue_status

router = APIRouter(prefix="/api/v1")
READ = require_permission("missions:read")
DECIDE = require_permission("approval:decide")
PUBLISH = require_permission("publishing:manage")
SETTINGS = require_permission("settings:manage")


# ---------------------------------------------------------------------------- mappers


def _review_brief(db: Session, review: Approval) -> ReviewBrief:
    artifact = db.get(Artifact, review.artifact_id)
    version = db.get(ArtifactVersion, review.version_id)
    mission = db.get(Mission, review.mission_id)
    assert artifact is not None and version is not None
    thumb_kind = "thumbnail" if artifact.kind == "video" else "og_image"
    thumb = db.scalar(
        select(MediaAsset.id)
        .where(MediaAsset.version_id == version.id, MediaAsset.kind == thumb_kind)
        .order_by(MediaAsset.path.like("%/home.png").desc())
        .limit(1)
    )
    return ReviewBrief(
        id=review.id,
        kind=artifact.kind,
        status=review.status,
        artifact_id=artifact.id,
        artifact_title=artifact.title,
        mission_id=review.mission_id,
        mission_name=mission.name if mission else "",
        version=version.version,
        qc_score=version.qc_score,
        duration_seconds=version.duration_seconds,
        thumbnail_asset_id=thumb,
        platforms=list(artifact.platforms),
        approved_platforms=list(review.approved_platforms),
        video_sha256=review.video_sha256,
        metadata_hash=review.metadata_hash,
        note=review.note,
        marks=list(review.marks),
        decided_by_label=review.decided_by_label,
        decided_at=review.decided_at,
        expires_at=review.expires_at,
        invalid_reason=review.invalid_reason,
        created_at=review.created_at,
    )


_JOB_ACTIONS = {
    "scheduled": ["cancel"],
    "queued": ["cancel"],
    "manual_ready": ["package", "mark_published", "cancel"],
    "blocked": ["retry", "mark_published", "cancel"],
    "failed": ["retry", "mark_published", "cancel"],
}


def _job_out(db: Session, job: PublishJob) -> JobOut:
    artifact = db.get(Artifact, job.artifact_id)
    version = db.get(ArtifactVersion, job.version_id)
    review = db.get(Approval, job.approval_id)
    actions = list(_JOB_ACTIONS.get(job.status, []))
    if job.mode == "manual" and "package" not in actions and job.status in ("blocked", "failed"):
        actions.insert(0, "package")
    return JobOut(
        id=job.id,
        approval_id=job.approval_id,
        artifact_id=job.artifact_id,
        artifact_title=artifact.title if artifact else "-",
        mission_id=job.mission_id,
        version=version.version if version else 0,
        platform=job.platform,
        platform_label=svc.PLATFORMS[job.platform]["label"],
        mode=job.mode,
        adapter=job.adapter,
        status=job.status,
        scheduled_at=job.scheduled_at,
        started_at=job.started_at,
        published_at=job.published_at,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        external_id=job.external_id,
        external_url=job.external_url,
        is_mock=job.is_mock,
        last_error=job.last_error,
        video_sha256=job.video_sha256,
        metadata_hash=job.metadata_hash,
        requested_by_label=job.requested_by_label,
        expires_at=review.expires_at if review else None,
        actions=actions,
    )


def _channel_out(settings: Settings, row: object) -> ChannelOut:
    return ChannelOut(**svc.channel_view(settings, row))  # type: ignore[arg-type]


def _package(db: Session, settings: Settings, review: Approval) -> ReviewPackageOut:
    data = svc.review_package(db, settings, review)
    queue = [r.id for r in svc.list_reviews(db, status="pending_review", limit=500)]
    position = queue.index(review.id) if review.id in queue else -1
    return ReviewPackageOut(
        review=_review_brief(db, review),
        content=_detail(db, data["artifact"], data["version"].version),
        project=data["project"],
        subtitles_srt=data["subtitles_srt"],
        plan=[PlanItem(**p) for p in data["plan"]],
        cost=data["cost"],
        diff=data["diff"],
        metadata_revisions=[
            MetadataRevisionOut(
                revision=r.revision,
                metadata_hash=r.metadata_hash,
                edited_by_label=r.edited_by_label,
                by_manager=r.by_manager,
                note=r.note,
                created_at=r.created_at,
            )
            for r in data["metadata_revisions"]
        ],
        history=[_review_brief(db, r) for r in data["history"]],
        jobs=[_job_out(db, j) for j in data["jobs"]],
        checklist=data["checklist"],
        integrity=data["integrity"],
        expiry_days=data["expiry_days"],
        publishing_enabled=data["publishing_enabled"],
        auto_upload_after_approval=data["auto_upload_after_approval"],
        kill_switch_active=data["kill_switch_active"],
        queue_position=position + 1 if position >= 0 else 0,
        queue_total=len(queue),
        next_review_id=queue[position + 1] if 0 <= position < len(queue) - 1 else None,
        previous_review_id=queue[position - 1] if position > 0 else None,
    )


# ---------------------------------------------------------------------------- Approval Center


@router.get("/approvals", response_model=list[ReviewBrief], tags=["approvals"])
def list_reviews(
    status: str | None = Query(default="pending_review", max_length=24),
    mission_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[ReviewBrief]:
    rows = svc.list_reviews(db, status=status or None, mission_id=mission_id)
    return [_review_brief(db, r) for r in rows]


@router.get("/approvals/checklist", response_model=list[str], tags=["approvals"])
def get_checklist(db: Session = Depends(get_db), _: CurrentUser = Depends(READ)) -> list[str]:
    return svc.checklist(db)


@router.put("/approvals/checklist", response_model=list[str], tags=["approvals"])
def put_checklist(
    body: ChecklistIn,
    request: Request,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(SETTINGS),
) -> list[str]:
    return svc.update_checklist(
        db, actor_of(current), body.items, context=RequestContext.from_request(request)
    )


@router.get("/approvals/{review_id}", response_model=ReviewPackageOut, tags=["approvals"])
def get_review_package(
    review_id: uuid.UUID,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> ReviewPackageOut:
    return _package(db, settings, svc.get_review(db, review_id))


@router.post("/approvals/{review_id}/approve", response_model=ReviewPackageOut, tags=["approvals"])
def approve(
    review_id: uuid.UUID,
    body: ApproveIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(DECIDE),
) -> ReviewPackageOut:
    review = svc.approve(
        db,
        settings,
        actor_of(current),
        review_id,
        svc.ApproveInput(
            platforms=body.platforms,
            checklist=body.checklist,
            schedule_mode=body.schedule_mode,
            schedule_at=body.schedule_at,
            note=body.note,
        ),
        context=RequestContext.from_request(request),
    )
    db.refresh(review)
    return _package(db, settings, review)


@router.post("/approvals/{review_id}/revision", response_model=ReviewBrief, tags=["approvals"])
def request_revision(
    review_id: uuid.UUID,
    body: RevisionIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(DECIDE),
) -> ReviewBrief:
    svc.request_revision(
        db,
        settings,
        actor_of(current),
        review_id,
        body.note,
        [svc.Mark(at=m.at, note=m.note) for m in body.marks],
        context=RequestContext.from_request(request),
    )
    return _review_brief(db, svc.get_review(db, review_id))


@router.post("/approvals/{review_id}/reject", response_model=ReviewBrief, tags=["approvals"])
def reject(
    review_id: uuid.UUID,
    body: RejectIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(DECIDE),
) -> ReviewBrief:
    review = svc.reject(
        db, settings, actor_of(current), review_id, body.reason, context=RequestContext.from_request(request)
    )
    return _review_brief(db, review)


@router.post("/approvals/{review_id}/metadata", response_model=ReviewPackageOut, tags=["approvals"])
def edit_metadata(
    review_id: uuid.UUID,
    body: MetadataEditIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(DECIDE),
) -> ReviewPackageOut:
    svc.edit_metadata(
        db,
        settings,
        actor_of(current),
        review_id,
        svc.MetadataEdit(
            platform=body.platform,
            title=body.title,
            caption=body.caption,
            hashtags=body.hashtags,
            note=body.note,
        ),
        context=RequestContext.from_request(request),
    )
    return _package(db, settings, svc.get_review(db, review_id))


# ---------------------------------------------------------------------------- Publishing Center


@router.get("/publishing/status", response_model=PublishingStatusOut, tags=["publishing"])
def publishing_status(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> PublishingStatusOut:
    summary = svc.queue_summary(db)
    return PublishingStatusOut(
        publishing_enabled=settings.publishing_enabled,
        auto_upload_after_approval=settings.auto_upload_after_approval,
        require_manager_review_before_upload=settings.require_manager_review_before_upload,
        allow_unapproved_publish=settings.allow_unapproved_publish,
        kill_switch_active=policy_service.kill_switch_state(db, settings).active,
        pending_reviews=summary["pending_reviews"],
        jobs=summary["jobs"],
        queue_backend=str(queue_status().get("backend", settings.orchestrator_queue)),
        timezone=settings.app_timezone,
        channels=[_channel_out(settings, c) for c in svc.ensure_channels(db)],
        checklist=svc.checklist(db),
    )


@router.get("/publishing/jobs", response_model=list[JobOut], tags=["publishing"])
def list_jobs(
    status: str | None = Query(default=None, max_length=16),
    platform: str | None = Query(default=None, max_length=32),
    mission_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[JobOut]:
    return [
        _job_out(db, j) for j in svc.list_jobs(db, status=status, platform=platform, mission_id=mission_id)
    ]


@router.get("/publishing/jobs/{job_id}/package", response_model=ManualPackageOut, tags=["publishing"])
def manual_package(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> ManualPackageOut:
    return ManualPackageOut(**svc.manual_package(db, settings, svc.get_job(db, job_id)))


@router.post("/publishing/jobs/{job_id}/cancel", response_model=JobOut, tags=["publishing"])
def cancel_job(
    job_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(PUBLISH),
) -> JobOut:
    job = svc.cancel_job(db, actor_of(current), job_id, context=RequestContext.from_request(request))
    return _job_out(db, job)


@router.post("/publishing/jobs/{job_id}/retry", response_model=JobOut, tags=["publishing"])
def retry_job(
    job_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(PUBLISH),
) -> JobOut:
    job = svc.retry_job(db, settings, actor_of(current), job_id, context=RequestContext.from_request(request))
    db.refresh(job)
    return _job_out(db, job)


@router.post("/publishing/jobs/{job_id}/mark-published", response_model=JobOut, tags=["publishing"])
def mark_published(
    job_id: uuid.UUID,
    body: MarkPublishedIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(PUBLISH),
) -> JobOut:
    job = svc.mark_published(
        db, settings, actor_of(current), job_id, body.url, context=RequestContext.from_request(request)
    )
    return _job_out(db, job)


@router.put("/publishing/channels/{platform}", response_model=ChannelOut, tags=["publishing"])
def update_channel(
    platform: str,
    body: ChannelUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(PUBLISH),
) -> ChannelOut:
    row = svc.update_channel(
        db,
        actor_of(current),
        platform,
        svc.ChannelUpdate(**body.model_dump()),
        context=RequestContext.from_request(request),
    )
    return _channel_out(settings, row)


@router.post("/publishing/channels/{platform}/connect", response_model=ConnectOut, tags=["publishing"])
def connect_channel(
    platform: str,
    body: ConnectIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(PUBLISH),
) -> ConnectOut:
    context = RequestContext.from_request(request)
    if body.adapter == "mock":
        return ConnectOut(
            channel=_channel_out(settings, svc.connect_mock(db, actor_of(current), platform, context=context))
        )
    if body.adapter == "netlify":
        if platform != "website":
            raise ValidationFailed("Netlify hanya untuk deploy website.")
        row = svc.connect_netlify(db, settings, actor_of(current), http=svc.HTTP_OVERRIDE, context=context)
        return ConnectOut(channel=_channel_out(settings, row))
    url = svc.oauth_start(db, settings, actor_of(current), platform, context=context)
    return ConnectOut(authorization_url=url)


@router.post("/publishing/channels/{platform}/disconnect", response_model=ChannelOut, tags=["publishing"])
def disconnect_channel(
    platform: str,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(PUBLISH),
) -> ChannelOut:
    row = svc.disconnect(
        db, settings, actor_of(current), platform, context=RequestContext.from_request(request)
    )
    return _channel_out(settings, row)


@router.get("/publishing/oauth/{platform}/callback", tags=["publishing"], include_in_schema=False)
def oauth_callback(
    platform: str,
    state: str = Query(default="", max_length=200),
    code: str = Query(default="", max_length=2048),
    error: str = Query(default="", max_length=200),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    target = settings.frontend_base_url.rstrip("/") + "/publishing?"
    try:
        svc.oauth_callback(
            db, settings, platform, state=state, code=code, error=error, http=svc.HTTP_OVERRIDE
        )
    except DomainError as exc:
        return RedirectResponse(target + urlencode({"oauth": "error", "message": str(exc)[:300]}), 303)
    return RedirectResponse(target + urlencode({"oauth": "connected", "platform": platform}), 303)


# ---------------------------------------------------------------------------- notifications


@router.get("/notifications", response_model=NotificationsOut, tags=["notifications"])
def notifications(db: Session = Depends(get_db), _: CurrentUser = Depends(READ)) -> NotificationsOut:
    rows, unread = svc.list_notifications(db)
    return NotificationsOut(
        items=[
            NotificationOut(
                id=n.id,
                kind=n.kind,
                level=n.level,
                title=n.title,
                message=n.message,
                link=n.link,
                read=n.read_at is not None,
                created_at=n.created_at,
            )
            for n in rows
        ],
        unread=unread,
    )


@router.post("/notifications/read", response_model=dict, tags=["notifications"])
def notifications_read(
    body: MarkReadIn, db: Session = Depends(get_db), _: CurrentUser = Depends(READ)
) -> dict[str, int]:
    return {"marked": svc.mark_read(db, body.ids or None)}
