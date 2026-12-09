"""Approval Center & Publishing (Phase 8).

Alur wajib: produksi selesai → QC lulus → Review Package (`approvals.pending_review`) → Manager:

* **Approve** (checklist lengkap, pilih platform, sekarang/jadwal) → approval terikat ID versi +
  SHA-256 video + hash metadata per platform, berlaku `approval_expiry_days` → `publish_jobs` per platform.
* **Request Revision** (catatan + penanda waktu) → versi baru diproduksi → QC → review ulang.
* **Reject** (alasan) → konten ditolak, alasan dicatat ke Brain `05-learnings/`.
* **Edit metadata** (saat menunggu review) → revisi metadata baru oleh Manager, tercakup approval yang sama.

Upload: penjadwal (`tick`) memasukkan job jatuh tempo ke antrean → `execute_job` **memvalidasi ulang di
backend** (approval ada & berlaku, hash cocok, platform disetujui, Kill Switch OFF, `PUBLISHING_ENABLED=true`,
akun terhubung, jendela tayang & batas harian) tepat sebelum memanggil adapter. Platform tanpa API → Manual
Publishing Mode (paket siap unggah). Setiap platform punya job & status sendiri; idempotency key mencegah
upload ganda.
"""

from __future__ import annotations

import copy
import hashlib
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.content import metadata as md
from ai_engine.content import writer
from ai_engine.web import promo
from backend.app.core.config import Settings
from backend.app.models import (
    Approval,
    Artifact,
    ArtifactVersion,
    FactClaim,
    HostedSite,
    MediaAsset,
    MetadataRevision,
    Mission,
    Notification,
    OAuthState,
    PublishingChannel,
    PublishJob,
    QualityCheck,
    ResearchSource,
    SystemSetting,
    Task,
    TaskRun,
)
from backend.app.models.content import PRIMARY_ASSET
from backend.app.realtime.events import emit
from backend.app.security import crypto
from backend.app.services import content as content_service
from backend.app.services import policy as policy_service
from backend.app.services import projects as project_service
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.brain.service import BrainActor, BrainConflict, BrainNotFound, BrainService
from backend.app.services.errors import ConflictError, NotFoundError, ValidationFailed
from backend.app.services.policy import PolicyActor
from backend.app.services.runtime_settings import effective_settings
from brain_engine.security.secret_scanner import scan_text
from integrations.media import pipeline
from integrations.publishing import youtube
from integrations.publishing.base import PublishError, PublishRequest, PublishResult
from integrations.publishing.mock import MockAdapter
from integrations.web.hosting import DeployRequest
from integrations.web.hosting import netlify as netlify_hosting
from integrations.web.hosting.mock import MockDeployAdapter, MockPostAdapter

log = logging.getLogger("aicos.publishing")

#: video (Phase 8) + website & media sosial teks (Phase 9). `kind`: video | deploy | social.
PLATFORMS: dict[str, dict[str, Any]] = {
    **{k: {**v, "kind": "video"} for k, v in md.PLATFORMS.items()},
    **promo.PLATFORMS,
}
#: platform yang boleh dipakai per jenis artefak
PLATFORMS_FOR_KIND = {
    "video": tuple(md.PLATFORMS),
    "website": tuple(promo.PLATFORMS),
    "startup": tuple(promo.PLATFORMS),
}
#: adapter API yang tersedia per platform. Platform lain: Manual Publishing Mode (+ MOCK untuk uji).
API_ADAPTERS: dict[str, tuple[str, ...]] = {
    "youtube_shorts": ("mock", "youtube"),
    "tiktok": ("mock",),
    "instagram_reels": ("mock",),
    "facebook_reels": ("mock",),
    "website": ("mock", "netlify"),
    "x": ("mock",),
    "linkedin": ("mock",),
    "facebook_page": ("mock",),
    "instagram_post": ("mock",),
}
MANUAL_REASON = {
    "youtube_shorts": "Hubungkan akun YouTube (OAuth) untuk upload otomatis lewat YouTube Data API.",
    "tiktok": "TikTok Content Posting API butuh aplikasi developer yang sudah diaudit TikTok — "
    "pakai Manual Publishing Mode.",
    "instagram_reels": "Instagram Graph API butuh akun Business/Creator + Facebook App yang ditinjau dan "
    "video di URL publik — pakai Manual Publishing Mode.",
    "facebook_reels": "Facebook Reels API butuh Page + Facebook App yang ditinjau — "
    "pakai Manual Publishing Mode.",
    "website": "Isi NETLIFY_AUTH_TOKEN di .env backend lalu hubungkan Netlify untuk deploy otomatis; "
    "atau unduh ZIP situs dan deploy sendiri (mis. Netlify Drop).",
    "x": "Posting otomatis lewat X API butuh developer app berbayar dengan izin tulis — "
    "pakai Manual Publishing Mode.",
    "linkedin": "Posting otomatis lewat LinkedIn API butuh aplikasi LinkedIn dengan produk "
    "'Share on LinkedIn' yang disetujui — pakai Manual Publishing Mode.",
    "facebook_page": "Facebook Pages API butuh Page + Facebook App yang ditinjau (pages_manage_posts) — "
    "pakai Manual Publishing Mode.",
    "instagram_post": "Instagram Graph API butuh akun Business/Creator + App yang ditinjau dan gambar di URL "
    "publik — pakai Manual Publishing Mode.",
}
UPLOAD_PAGES = {
    "youtube_shorts": "https://studio.youtube.com/",
    "tiktok": "https://www.tiktok.com/upload",
    "instagram_reels": "https://www.instagram.com/",
    "facebook_reels": "https://www.facebook.com/reels/create",
    "website": "https://app.netlify.com/drop",
    "x": "https://x.com/compose/post",
    "linkedin": "https://www.linkedin.com/feed/",
    "facebook_page": "https://www.facebook.com/",
    "instagram_post": "https://www.instagram.com/",
}
CHECKLIST_KEY = "approval_checklist"
DEFAULT_CHECKLIST = [
    "Saya sudah menonton video sampai selesai",
    "Fakta & sumber sudah saya periksa",
    "Judul, caption, dan hashtag sudah benar",
    "Hak penggunaan semua aset aman",
]
#: checklist review website/startup (tetap; checklist video dapat diubah di Pengaturan)
WEB_CHECKLIST = [
    "Saya sudah membuka pratinjau semua halaman situs",
    "Fakta & sumber sudah saya periksa",
    "Teks promosi, hashtag, dan target platform sudah benar",
    "Hak penggunaan semua aset aman",
]
#: job promosi menunggu deploy situs selesai (detik) sebelum diperiksa lagi
PROMO_WAIT_SECONDS = 300
OPEN_JOB_STATUSES = ("scheduled", "queued", "manual_ready", "blocked")
ACTIVE_JOB_STATUSES = ("scheduled", "queued", "uploading")
COUNTED_JOB_STATUSES = ("scheduled", "queued", "uploading", "published")
STALE_UPLOAD_MINUTES = 30
OAUTH_STATE_MINUTES = 10


def _now() -> datetime:
    return datetime.now(UTC)


def _tz(settings: Settings) -> ZoneInfo:
    try:
        return ZoneInfo(settings.app_timezone)
    except Exception:  # noqa: BLE001
        return ZoneInfo("UTC")


def platform_hash(entry: dict[str, Any]) -> str:
    return md.metadata_hash({"entry": entry})


def _platform_entries(version: ArtifactVersion) -> dict[str, dict[str, Any]]:
    return dict((version.platform_metadata or {}).get("platforms") or {})


def _video_asset(db: Session, version: ArtifactVersion, kind: str | None = None) -> MediaAsset | None:
    """Aset berjenis `kind`; default = aset utama yang diikat approval (video / bundle situs)."""
    if kind is None:
        artifact_kind = db.scalar(select(Artifact.kind).where(Artifact.id == version.artifact_id)) or "video"
        kind = PRIMARY_ASSET[artifact_kind]
    return db.scalar(select(MediaAsset).where(MediaAsset.version_id == version.id, MediaAsset.kind == kind))


def _og_home(db: Session, version: ArtifactVersion) -> MediaAsset | None:
    return db.scalar(
        select(MediaAsset).where(
            MediaAsset.version_id == version.id,
            MediaAsset.kind == "og_image",
            MediaAsset.path.like("%/assets/og/home.png"),
        )
    )


def validate_entries(entries: dict[str, Any]) -> list[str]:
    video = {k: v for k, v in entries.items() if k in md.PLATFORMS}
    web = {k: v for k, v in entries.items() if k not in md.PLATFORMS}
    return md.validate_metadata(video) + promo.validate_metadata(web)


def _notify(
    db: Session,
    kind: str,
    title: str,
    message: str,
    *,
    level: str = "info",
    link: str = "",
    mission_id: uuid.UUID | None = None,
) -> Notification:
    note = Notification(
        kind=kind, level=level, title=title[:200], message=message, link=link[:300], mission_id=mission_id
    )
    db.add(note)
    return note


def _emit_safe(db: Session, type_: str, message: str, **kwargs: Any) -> None:
    try:
        emit(db, type_, message, **kwargs)
    except Exception:  # noqa: BLE001 — event real-time tidak boleh menggagalkan keputusan
        log.warning("Event %s gagal dikirim", type_, exc_info=True)


# ---------------------------------------------------------------------------- checklist


def checklist(db: Session, kind: str = "video") -> list[str]:
    if kind != "video":
        return list(WEB_CHECKLIST)
    row = db.get(SystemSetting, CHECKLIST_KEY)
    items = row.value.get("items") if row and isinstance(row.value, dict) else None
    return [str(i) for i in items] if isinstance(items, list) and items else list(DEFAULT_CHECKLIST)


def update_checklist(
    db: Session, actor: PolicyActor, items: list[str], *, context: RequestContext | None = None
) -> list[str]:
    require_human(actor, "settings:manage", "approval.checklist_update", resource_type="setting")
    cleaned = [writer.clean(i, 120) for i in items if writer.clean(i, 120)]
    if not 1 <= len(cleaned) <= 10:
        raise ValidationFailed("Checklist review wajib berisi 1–10 butir.")
    if len(set(cleaned)) != len(cleaned):
        raise ValidationFailed("Butir checklist tidak boleh ganda.")
    row = db.get(SystemSetting, CHECKLIST_KEY)
    if row is None:
        row = SystemSetting(key=CHECKLIST_KEY, value={})
        db.add(row)
    row.value = {"items": cleaned, "changed_by": actor.label, "changed_at": _now().isoformat()}
    db.commit()
    audit(
        actor,
        "approval.checklist_update",
        resource_type="setting",
        details={"items": cleaned},
        context=context,
    )
    return cleaned


# ---------------------------------------------------------------------------- channels


def ensure_channels(db: Session) -> list[PublishingChannel]:
    existing = {c.platform: c for c in db.scalars(select(PublishingChannel))}
    created = False
    for platform in PLATFORMS:
        if platform not in existing:
            existing[platform] = PublishingChannel(platform=platform)
            db.add(existing[platform])
            created = True
    if created:
        db.commit()
    return [existing[p] for p in PLATFORMS]


def channel(db: Session, platform: str) -> PublishingChannel:
    if platform not in PLATFORMS:
        raise ValidationFailed(f"Platform tidak dikenal: {platform}")
    row = db.get(PublishingChannel, platform)
    if row is None:
        ensure_channels(db)
        row = db.get(PublishingChannel, platform)
    assert row is not None
    return row


def channel_connected(row: PublishingChannel) -> bool:
    if row.adapter == "mock":
        return True
    if row.adapter == "netlify":
        return row.connected_at is not None
    return row.adapter == "youtube" and bool(row.credentials_encrypted)


def channel_view(settings: Settings, row: PublishingChannel) -> dict[str, Any]:
    return {
        "platform": row.platform,
        "label": PLATFORMS[row.platform]["label"],
        "mode": row.mode,
        "adapter": row.adapter,
        "connected": channel_connected(row),
        "mock": row.adapter == "mock",
        "account_label": row.account_label,
        "connected_at": row.connected_at,
        "connected_by_label": row.connected_by_label,
        "daily_limit": row.daily_limit,
        "window_start": row.window_start,
        "window_end": row.window_end,
        "default_time": row.default_time,
        "visibility": row.visibility,
        "api_adapters": list(API_ADAPTERS[row.platform]),
        "kind": PLATFORMS[row.platform].get("kind", "video"),
        "oauth_configured": row.platform == "youtube_shorts" and bool(settings.youtube_client_id),
        "netlify_configured": row.platform == "website"
        and bool(settings.netlify_auth_token.get_secret_value()),
        "manual_reason": MANUAL_REASON[row.platform],
        "upload_page": UPLOAD_PAGES[row.platform],
    }


def _hhmm(value: str, label: str) -> str:
    try:
        parsed = datetime.strptime(value.strip(), "%H:%M")
    except ValueError as exc:
        raise ValidationFailed(f"{label} harus berformat JJ:MM.") from exc
    return parsed.strftime("%H:%M")


@dataclass
class ChannelUpdate:
    mode: Literal["manual", "api"] | None = None
    daily_limit: int | None = None
    window_start: str | None = None
    window_end: str | None = None
    default_time: str | None = None
    visibility: Literal["public", "unlisted", "private"] | None = None


def update_channel(
    db: Session,
    actor: PolicyActor,
    platform: str,
    data: ChannelUpdate,
    *,
    context: RequestContext | None = None,
) -> PublishingChannel:
    require_human(actor, "publishing:manage", "publishing.channel_update", resource_type="channel")
    row = channel(db, platform)
    if data.mode == "api" and not channel_connected(row):
        raise ConflictError("Mode upload otomatis (API) butuh akun platform yang terhubung.")
    if data.daily_limit is not None and not 0 <= data.daily_limit <= 100:
        raise ValidationFailed("Batas harian 0–100.")
    start = _hhmm(data.window_start, "Jam mulai") if data.window_start else row.window_start
    end = _hhmm(data.window_end, "Jam selesai") if data.window_end else row.window_end
    default = _hhmm(data.default_time, "Jam default") if data.default_time else row.default_time
    if start >= end:
        raise ValidationFailed("Jendela tayang: jam mulai harus sebelum jam selesai.")
    if not start <= default <= end:
        raise ValidationFailed("Jam tayang default harus di dalam jendela tayang.")
    before = channel_view_brief(row)
    if data.mode:
        row.mode = data.mode
    if data.daily_limit is not None:
        row.daily_limit = data.daily_limit
    row.window_start, row.window_end, row.default_time = start, end, default
    if data.visibility:
        row.visibility = data.visibility
    db.commit()
    audit(
        actor,
        "publishing.channel_update",
        resource_type="channel",
        resource_id=platform,
        details={"before": before, "after": channel_view_brief(row)},
        context=context,
    )
    return row


def channel_view_brief(row: PublishingChannel) -> dict[str, Any]:
    return {
        "mode": row.mode,
        "adapter": row.adapter,
        "daily_limit": row.daily_limit,
        "window": f"{row.window_start}-{row.window_end}",
        "default_time": row.default_time,
        "visibility": row.visibility,
    }


def connect_mock(
    db: Session, actor: PolicyActor, platform: str, *, context: RequestContext | None = None
) -> PublishingChannel:
    require_human(actor, "publishing:manage", "publishing.connect", resource_type="channel")
    row = channel(db, platform)
    row.adapter = "mock"
    row.credentials_encrypted = ""
    row.account_label = "Akun MOCK — tidak tayang di platform mana pun"
    row.account_external_id = "mock"
    row.token_expires_at = None
    row.connected_at = _now()
    row.connected_by_label = actor.label
    db.commit()
    audit(
        actor,
        "publishing.connect",
        resource_type="channel",
        resource_id=platform,
        details={"adapter": "mock"},
        context=context,
    )
    return row


def connect_netlify(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    *,
    http: Any = None,
    context: RequestContext | None = None,
) -> PublishingChannel:
    """Hubungkan deploy website ke Netlify: token dibaca dari .env backend & diverifikasi (`GET /user`)."""
    require_human(actor, "publishing:manage", "publishing.connect", resource_type="channel")
    token = settings.netlify_auth_token.get_secret_value()
    if not token:
        raise ConflictError("NETLIFY_AUTH_TOKEN belum diisi di .env backend. Isi lalu restart backend.")
    try:
        info = netlify_hosting.account(token, api_base=settings.netlify_api_base, http=http)
    except PublishError as exc:
        raise ConflictError(str(exc)) from exc
    row = channel(db, "website")
    row.adapter = "netlify"
    row.credentials_encrypted = ""  # token tetap hanya di .env backend
    row.account_label = info["label"][:256]
    row.account_external_id = info["id"][:256]
    row.token_expires_at = None
    row.connected_at = _now()
    row.connected_by_label = actor.label
    db.commit()
    audit(
        actor,
        "publishing.connect",
        resource_type="channel",
        resource_id="website",
        details={"adapter": "netlify"},
        context=context,
    )
    return row


def disconnect(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    platform: str,
    *,
    context: RequestContext | None = None,
) -> PublishingChannel:
    require_human(actor, "publishing:manage", "publishing.disconnect", resource_type="channel")
    row = channel(db, platform)
    revoked = None
    if row.adapter == "youtube" and row.credentials_encrypted:
        try:
            revoked = youtube.revoke(crypto.decrypt_json(settings, row.credentials_encrypted))
        except crypto.CredentialError:
            revoked = False
    previous = row.adapter
    row.adapter, row.mode = "none", "manual"
    row.credentials_encrypted = ""
    row.account_label = row.account_external_id = ""
    row.token_expires_at = row.connected_at = None
    row.connected_by_label = ""
    db.commit()
    audit(
        actor,
        "publishing.disconnect",
        resource_type="channel",
        resource_id=platform,
        details={"adapter": previous, "token_revoked": revoked},
        context=context,
    )
    return row


# ---------------------------------------------------------------------------- OAuth (YouTube)


def _oauth_client(settings: Settings, platform: str) -> youtube.OAuthClient:
    if platform != "youtube_shorts":
        raise ConflictError(MANUAL_REASON.get(platform, "Platform ini belum punya integrasi OAuth."))
    if not settings.youtube_client_id or not settings.youtube_client_secret.get_secret_value():
        raise ConflictError(
            "OAuth YouTube belum dikonfigurasi: isi YOUTUBE_CLIENT_ID & YOUTUBE_CLIENT_SECRET di .env "
            "backend (lihat docs/PUBLISHING.md), lalu restart backend."
        )
    redirect = f"{settings.oauth_redirect_base_url.rstrip('/')}/api/v1/publishing/oauth/{platform}/callback"
    return youtube.OAuthClient(
        settings.youtube_client_id, settings.youtube_client_secret.get_secret_value(), redirect
    )


def oauth_start(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    platform: str,
    *,
    context: RequestContext | None = None,
) -> str:
    require_human(actor, "publishing:manage", "publishing.oauth_start", resource_type="channel")
    client = _oauth_client(settings, platform)
    assert actor.user_id is not None
    state = secrets.token_urlsafe(32)
    verifier, challenge = youtube.pkce_pair()
    db.execute(OAuthState.__table__.delete().where(OAuthState.expires_at < _now()))
    db.add(
        OAuthState(
            state_hash=hashlib.sha256(state.encode()).hexdigest(),
            platform=platform,
            user_id=actor.user_id,
            user_label=actor.label,
            verifier_encrypted=crypto.encrypt_text(settings, verifier),
            expires_at=_now() + timedelta(minutes=OAUTH_STATE_MINUTES),
        )
    )
    db.commit()
    audit(actor, "publishing.oauth_start", resource_type="channel", resource_id=platform, context=context)
    return youtube.authorization_url(client, state, challenge)


def oauth_callback(
    db: Session,
    settings: Settings,
    platform: str,
    *,
    state: str,
    code: str,
    error: str = "",
    http: Any = None,
) -> PublishingChannel:
    """Dipanggil redirect browser dari Google (tanpa header login): diikat ke Manager lewat `state`."""
    row_state = db.get(OAuthState, hashlib.sha256(state.encode()).hexdigest()) if state else None
    if row_state is None or row_state.platform != platform:
        raise ValidationFailed("State OAuth tidak dikenal atau sudah dipakai. Ulangi dari Publishing Center.")
    db.delete(row_state)
    db.commit()
    if row_state.expires_at < _now():
        raise ValidationFailed("Permintaan OAuth kedaluwarsa (lebih dari 10 menit). Ulangi.")
    actor_label = row_state.user_label
    if error or not code:
        audit_system("publishing.oauth_denied", platform, {"error": error[:100]}, label=actor_label)
        raise ValidationFailed(f"Izin ditolak di halaman Google ({error or 'tanpa kode'}).")
    client = _oauth_client(settings, platform)
    verifier = crypto.decrypt_text(settings, row_state.verifier_encrypted)
    try:
        credentials = youtube.exchange_code(client, code, verifier, http=http)
        info = youtube.channel_info(credentials["access_token"], http=http)
    except PublishError as exc:
        audit_system("publishing.oauth_failed", platform, {"error": str(exc)[:200]}, label=actor_label)
        raise ValidationFailed(str(exc)) from exc
    row = channel(db, platform)
    row.adapter = "youtube"
    row.credentials_encrypted = crypto.encrypt_json(settings, credentials)
    row.token_expires_at = datetime.fromtimestamp(int(credentials["expires_at"]), UTC)
    row.account_label = f"YouTube: {info['title']}"
    row.account_external_id = info["id"]
    row.connected_at = _now()
    row.connected_by_label = actor_label
    db.commit()
    audit_system(
        "publishing.connect", platform, {"adapter": "youtube", "channel_id": info["id"]}, label=actor_label
    )
    return row


def audit_system(action: str, platform: str, details: dict[str, Any], *, label: str) -> None:
    audit(
        PolicyActor(kind="human", label=label, user_id=None, permissions=frozenset()),
        action,
        resource_type="channel",
        resource_id=platform,
        details=details,
    )


# ---------------------------------------------------------------------------- review lifecycle


def _latest_revision(db: Session, version: ArtifactVersion) -> MetadataRevision | None:
    return db.scalar(
        select(MetadataRevision)
        .where(MetadataRevision.version_id == version.id)
        .order_by(MetadataRevision.revision.desc())
        .limit(1)
    )


def open_review(db: Session, version: ArtifactVersion, artifact: Artifact, *, actor_label: str) -> Approval:
    """Video lulus QC + metadata → Review Package masuk Approval Center (MENUNGGU REVIEW). Tanpa commit."""
    if _latest_revision(db, version) is None:
        db.add(
            MetadataRevision(
                version_id=version.id,
                revision=1,
                platform_metadata=copy.deepcopy(version.platform_metadata),
                metadata_hash=version.metadata_hash,
                edited_by_label=actor_label,
                by_manager=False,
                note="Metadata awal dari tim produksi.",
            )
        )
    for old in db.scalars(
        select(Approval).where(
            Approval.artifact_id == artifact.id,
            Approval.version_id != version.id,
            Approval.status == "pending_review",
        )
    ):
        old.status = "superseded"
        old.invalid_reason = f"Digantikan versi v{version.version}."
    review = Approval(
        artifact_id=artifact.id,
        version_id=version.id,
        mission_id=artifact.mission_id,
        status="pending_review",
        video_sha256=version.video_sha256,
        metadata_hash=version.metadata_hash,
    )
    db.add(review)
    _notify(
        db,
        "approval.review_requested",
        f"Menunggu review: {artifact.title} v{version.version}",
        f"QC {version.qc_score}. Buka Approval Center untuk menonton, memeriksa fakta, lalu memutuskan.",
        link="/approvals",
        mission_id=artifact.mission_id,
    )
    db.flush()
    return review


def supersede_open(db: Session, artifact: Artifact, *, reason: str) -> int:
    """Versi baru / arsip: review terbuka diganti & job yang belum tayang dibatalkan. Tanpa commit."""
    count = 0
    for review in db.scalars(
        select(Approval).where(
            Approval.artifact_id == artifact.id, Approval.status.in_(("pending_review", "approved"))
        )
    ):
        if db.scalar(
            select(func.count())
            .select_from(PublishJob)
            .where(PublishJob.approval_id == review.id, PublishJob.status == "uploading")
        ):
            raise ConflictError("Masih ada video yang sedang diunggah. Tunggu selesai dulu.")
        review.status = "superseded"
        review.invalid_reason = reason
        _cancel_jobs(db, review, reason)
        count += 1
    return count


def _cancel_jobs(db: Session, review: Approval, reason: str) -> int:
    count = 0
    for job in db.scalars(
        select(PublishJob).where(
            PublishJob.approval_id == review.id, PublishJob.status.in_(OPEN_JOB_STATUSES)
        )
    ):
        job.status = "cancelled"
        job.last_error = reason[:2000]
        count += 1
    return count


def get_review(db: Session, review_id: uuid.UUID) -> Approval:
    review = db.get(Approval, review_id)
    if review is None:
        raise NotFoundError("Review tidak ditemukan.")
    return review


def list_reviews(
    db: Session,
    *,
    status: str | None = "pending_review",
    mission_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[Approval]:
    stmt = select(Approval)
    if status:
        stmt = stmt.where(Approval.status == status)
    if mission_id:
        stmt = stmt.where(Approval.mission_id == mission_id)
    order = Approval.created_at.asc() if status == "pending_review" else Approval.updated_at.desc()
    return list(db.scalars(stmt.order_by(order).limit(limit)))


def _require_decider(
    actor: PolicyActor, action: str, review: Approval, context: RequestContext | None
) -> None:
    require_human(
        actor,
        "approval:decide",
        action,
        resource_type="approval",
        resource_id=review.id,
        context=context,
        message="Hanya Manager (manusia) yang boleh memberi keputusan review.",
    )


def _parts(db: Session, review: Approval) -> tuple[Artifact, ArtifactVersion, Mission]:
    artifact = db.get(Artifact, review.artifact_id)
    version = db.get(ArtifactVersion, review.version_id)
    mission = db.get(Mission, review.mission_id)
    assert artifact is not None and version is not None and mission is not None
    return artifact, version, mission


def file_sha(settings: Settings, db: Session, version: ArtifactVersion) -> str | None:
    asset = _video_asset(db, version)
    if asset is None:
        return None
    try:
        return pipeline.sha256_file(content_service.asset_file(settings, asset))
    except NotFoundError:
        return None


def binding_problem(
    db: Session, settings: Settings, review: Approval, version: ArtifactVersion, platform: str | None = None
) -> str | None:
    """Alasan approval tidak lagi cocok dengan artefak (None = cocok)."""
    current = file_sha(settings, db, version)
    if current is None:
        return "File yang direview (video/bundle situs) tidak ditemukan di storage."
    if current != review.video_sha256 or version.video_sha256 != review.video_sha256:
        return "File yang direview (video/bundle situs) berubah setelah review (SHA-256 tidak cocok)."
    entries = _platform_entries(version)
    platforms = [platform] if platform else list(review.platform_hashes)
    for key in platforms:
        entry = entries.get(key)
        if entry is None or platform_hash(entry) != review.platform_hashes.get(key):
            return f"Metadata {PLATFORMS.get(key, {}).get('label', key)} berubah setelah approval."
    return None


def invalidate(db: Session, settings: Settings, review: Approval, reason: str) -> Approval:
    """Artefak berubah setelah approval → approval batal, konten kembali MENUNGGU REVIEW. Tanpa commit."""
    artifact, version, _ = _parts(db, review)
    review.status = "invalidated"
    review.invalid_reason = reason[:2000]
    _cancel_jobs(db, review, "Approval batal: " + reason)
    current = file_sha(settings, db, version)
    if current and current != version.video_sha256:
        version.video_sha256 = current
        asset = _video_asset(db, version)
        if asset is not None:
            asset.sha256 = current
    db.flush()
    fresh = Approval(
        artifact_id=artifact.id,
        version_id=version.id,
        mission_id=artifact.mission_id,
        status="pending_review",
        video_sha256=version.video_sha256,
        metadata_hash=version.metadata_hash,
    )
    db.add(fresh)
    version.status = artifact.status = "ready_for_review"
    _notify(
        db,
        "approval.invalidated",
        f"Approval batal: {artifact.title} v{version.version}",
        f"{reason} Konten kembali ke antrean review dan wajib direview ulang.",
        level="warning",
        link="/approvals",
        mission_id=artifact.mission_id,
    )
    audit(
        PolicyActor(kind="system", label="publisher", user_id=None, permissions=frozenset()),
        "approval.invalidated",
        resource_type="approval",
        resource_id=review.id,
        details={"reason": reason[:300], "version": version.version},
    )
    db.flush()
    return fresh


@dataclass
class ApproveInput:
    platforms: list[str]
    checklist: list[str]
    schedule_mode: Literal["now", "schedule"] = "now"
    schedule_at: datetime | None = None
    note: str = ""


def approve(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    review_id: uuid.UUID,
    data: ApproveInput,
    *,
    context: RequestContext | None = None,
) -> Approval:
    review = db.scalar(select(Approval).where(Approval.id == review_id).with_for_update())
    if review is None:
        raise NotFoundError("Review tidak ditemukan.")
    _require_decider(actor, "approval.approve", review, context)
    if review.status != "pending_review":
        raise ConflictError(f"Review ini berstatus '{review.status}', bukan menunggu review.")
    artifact, version, mission = _parts(db, review)
    decision = policy_service.evaluate(db, settings, risk_level_code="R3", mission=mission)
    if decision.outcome == "blocked":
        raise ConflictError("Tidak dapat di-approve saat ini: " + decision.reason_text)
    required = checklist(db, artifact.kind)
    missing = [item for item in required if item not in data.checklist]
    if missing:
        raise ValidationFailed("Checklist review belum lengkap: " + "; ".join(missing))
    platforms = list(dict.fromkeys(data.platforms))
    if not platforms:
        raise ValidationFailed("Pilih minimal satu platform.")
    unknown = [p for p in platforms if p not in artifact.platforms]
    if unknown:
        raise ValidationFailed("Platform bukan target konten ini: " + ", ".join(unknown))
    problem = binding_problem(db, settings, review, version, None)
    if problem:
        invalidate(db, settings, review, problem)
        db.commit()
        raise ConflictError(problem + " Review dibuat ulang — muat ulang Review Package.")
    entries = _platform_entries(version)
    if any(p not in entries for p in platforms):
        raise ValidationFailed("Metadata platform yang dipilih tidak lengkap.")
    expiry_days = int(effective_settings(db, settings)["approval_expiry_days"].value or 7)
    now = _now()
    expires = now + timedelta(days=expiry_days)
    when = now
    if data.schedule_mode == "schedule":
        if data.schedule_at is None:
            raise ValidationFailed("Isi waktu jadwal tayang.")
        when = data.schedule_at if data.schedule_at.tzinfo else data.schedule_at.replace(tzinfo=UTC)
        if when <= now + timedelta(minutes=1):
            raise ValidationFailed("Jadwal tayang harus di masa depan.")
        if when >= expires:
            raise ValidationFailed(f"Jadwal melewati masa berlaku approval ({expiry_days} hari).")
    note = writer.clean(data.note, 1000)
    if scan_text(note, settings.secret_values()):
        raise ValidationFailed("Catatan tampak berisi rahasia.")

    review.status = "approved"
    review.platform_hashes = {p: platform_hash(entries[p]) for p in platforms}
    review.metadata_hash = version.metadata_hash
    review.approved_platforms = platforms
    review.schedule_mode = data.schedule_mode
    review.schedule_at = when if data.schedule_mode == "schedule" else None
    review.checklist = [{"item": item, "checked": True} for item in required]
    review.note = note
    review.decided_by = actor.user_id
    review.decided_by_label = actor.label
    review.decided_at = now
    review.expires_at = expires
    version.status = artifact.status = "approved"
    jobs = [_create_job(db, settings, review, artifact, version, p, when, actor.label) for p in platforms]
    db.commit()
    audit(
        actor,
        "approval.approve",
        resource_type="approval",
        resource_id=review.id,
        details={
            "artifact": artifact.slug,
            "version": version.version,
            "video_sha256": review.video_sha256,
            "platform_hashes": review.platform_hashes,
            "schedule": data.schedule_mode,
            "jobs": {j.platform: f"{j.mode}:{j.status}" for j in jobs},
            "expires_at": expires.isoformat(),
        },
        context=context,
    )
    _append_note(
        db,
        settings,
        actor,
        artifact,
        f"## Approval v{version.version} — DISETUJUI ({now:%Y-%m-%d %H:%M} UTC)\n\n"
        f"- Oleh: {actor.label}\n- Platform: {', '.join(PLATFORMS[p]['label'] for p in platforms)}\n"
        f"- SHA-256 {'video' if artifact.kind == 'video' else 'bundle situs'}: `{review.video_sha256}`\n"
        f"- Berlaku sampai: {expires:%Y-%m-%d %H:%M} UTC\n" + (f"- Catatan: {note}\n" if note else ""),
    )
    _emit_safe(
        db,
        "approval.granted",
        f"Manager menyetujui '{artifact.title}' v{version.version} untuk "
        f"{', '.join(PLATFORMS[p]['label'] for p in platforms)}.",
        mission_id=mission.id,
        actor_label=actor.label,
        data={"approval_id": str(review.id), "artifact_id": str(artifact.id)},
    )
    dispatch_due(db, settings)
    return review


def _create_job(
    db: Session,
    settings: Settings,
    review: Approval,
    artifact: Artifact,
    version: ArtifactVersion,
    platform: str,
    requested: datetime,
    actor_label: str,
) -> PublishJob:
    row = channel(db, platform)
    api = row.mode == "api" and channel_connected(row) and settings.auto_upload_after_approval
    when = next_slot(db, settings, row, requested) if api else requested
    job = PublishJob(
        approval_id=review.id,
        artifact_id=artifact.id,
        version_id=version.id,
        mission_id=artifact.mission_id,
        platform=platform,
        mode="api" if api else "manual",
        adapter=row.adapter if api else "manual",
        status="scheduled" if api else "manual_ready",
        scheduled_at=when,
        idempotency_key=hashlib.sha256(f"{review.id}:{platform}:{review.video_sha256}".encode()).hexdigest(),
        video_sha256=review.video_sha256,
        metadata_hash=review.platform_hashes[platform],
        max_attempts=settings.publish_max_attempts,
        is_mock=api and row.adapter == "mock",
        requested_by_label=actor_label,
    )
    if not api:
        job.last_error = (
            "AUTO_UPLOAD_AFTER_APPROVAL=false — unggah manual."
            if row.mode == "api" and channel_connected(row)
            else MANUAL_REASON[platform]
            if row.mode == "manual" and not channel_connected(row)
            else "Mode Manual dipilih di Publishing Center."
        )
    db.add(job)
    db.flush()
    return job


def next_slot(
    db: Session,
    settings: Settings,
    row: PublishingChannel,
    requested: datetime,
    *,
    exclude: uuid.UUID | None = None,
) -> datetime:
    """Waktu tayang terdekat ≥ `requested` di dalam jendela tayang & di bawah batas harian platform."""
    tz = _tz(settings)
    start_t = time.fromisoformat(row.window_start)
    end_t = time.fromisoformat(row.window_end)
    local = requested.astimezone(tz)
    if row.daily_limit == 0:
        raise ConflictError(
            f"Batas harian {PLATFORMS[row.platform]['label']} = 0: upload otomatis tidak dijadwalkan."
        )
    for _ in range(60):
        day: date = local.date()
        window_start = datetime.combine(day, start_t, tz)
        window_end = datetime.combine(day, end_t, tz)
        if local < window_start:
            local = window_start
        if local >= window_end or _count_on(db, row.platform, day, tz, exclude=exclude) >= row.daily_limit:
            local = datetime.combine(day + timedelta(days=1), start_t, tz)
            continue
        return local.astimezone(UTC)
    raise ConflictError("Tidak ada slot tayang dalam 60 hari ke depan.")


def _count_on(
    db: Session, platform: str, day: date, tz: ZoneInfo, *, exclude: uuid.UUID | None = None
) -> int:
    start = datetime.combine(day, time(0, 0), tz).astimezone(UTC)
    end = start + timedelta(days=1)
    when = func.coalesce(PublishJob.published_at, PublishJob.scheduled_at)
    stmt = (
        select(func.count())
        .select_from(PublishJob)
        .where(
            PublishJob.platform == platform,
            PublishJob.mode == "api",
            PublishJob.status.in_(COUNTED_JOB_STATUSES),
            when >= start,
            when < end,
        )
    )
    if exclude is not None:
        stmt = stmt.where(PublishJob.id != exclude)
    return int(db.scalar(stmt) or 0)


@dataclass
class Mark:
    at: float
    note: str


def request_revision(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    review_id: uuid.UUID,
    note: str,
    marks: list[Mark],
    *,
    context: RequestContext | None = None,
) -> ArtifactVersion:
    review = get_review(db, review_id)
    _require_decider(actor, "approval.request_revision", review, context)
    if review.status != "pending_review":
        raise ConflictError(f"Review ini berstatus '{review.status}'.")
    artifact, version, _ = _parts(db, review)
    note = writer.clean(note, 1000)
    clean_marks = [
        {"at": round(max(0.0, m.at), 1), "note": writer.clean(m.note, 200)}
        for m in marks[:20]
        if writer.clean(m.note, 200)
    ]
    if not note and not clean_marks:
        raise ValidationFailed("Tulis catatan revisi untuk tim (atau tandai waktu tertentu di video).")
    text = " ".join(
        [note, *(f"[{int(m['at']) // 60}:{int(m['at']) % 60:02d}] {m['note']}" for m in clean_marks)]
    ).strip()
    if scan_text(text, settings.secret_values()):
        raise ValidationFailed("Catatan tampak berisi rahasia.")
    review.status = "revision_requested"
    review.note = note
    review.marks = clean_marks
    review.decided_by = actor.user_id
    review.decided_by_label = actor.label
    review.decided_at = _now()
    db.flush()
    try:
        new_version = content_service.reproduce(
            db, settings, actor, artifact, "Revisi Manager: " + text[:900], context=context
        )
    except Exception:
        db.rollback()
        raise
    audit(
        actor,
        "approval.request_revision",
        resource_type="approval",
        resource_id=review.id,
        details={"version": version.version, "new_version": new_version.version, "note": text[:300]},
        context=context,
    )
    _emit_safe(
        db,
        "approval.revision_requested",
        f"Manager meminta revisi '{artifact.title}' v{version.version}: {text[:140]}",
        mission_id=artifact.mission_id,
        actor_label=actor.label,
        data={"approval_id": str(review.id), "artifact_id": str(artifact.id)},
    )
    return new_version


def reject(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    review_id: uuid.UUID,
    reason: str,
    *,
    context: RequestContext | None = None,
) -> Approval:
    review = get_review(db, review_id)
    _require_decider(actor, "approval.reject", review, context)
    if review.status != "pending_review":
        raise ConflictError(f"Review ini berstatus '{review.status}'.")
    reason = writer.clean(reason, 1000)
    if len(reason) < 5:
        raise ValidationFailed(
            "Tulis alasan penolakan (minimal 5 karakter) — dicatat ke Brain sebagai pelajaran."
        )
    if scan_text(reason, settings.secret_values()):
        raise ValidationFailed("Alasan tampak berisi rahasia.")
    artifact, version, mission = _parts(db, review)
    review.status = "rejected"
    review.note = reason
    review.decided_by = actor.user_id
    review.decided_by_label = actor.label
    review.decided_at = _now()
    version.status = artifact.status = "rejected"
    db.commit()
    path = _learning_note(db, settings, actor, mission, artifact, version, reason)
    audit(
        actor,
        "approval.reject",
        resource_type="approval",
        resource_id=review.id,
        details={"version": version.version, "reason": reason[:300], "brain_path": path},
        context=context,
    )
    _emit_safe(
        db,
        "approval.rejected",
        f"Manager menolak '{artifact.title}' v{version.version}: {reason[:140]}",
        level="warn",
        mission_id=mission.id,
        actor_label=actor.label,
        data={"approval_id": str(review.id), "artifact_id": str(artifact.id)},
    )
    return review


@dataclass
class MetadataEdit:
    platform: str
    title: str | None = None
    caption: str | None = None
    hashtags: list[str] | None = None
    note: str = ""


def edit_metadata(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    review_id: uuid.UUID,
    data: MetadataEdit,
    *,
    context: RequestContext | None = None,
) -> MetadataRevision:
    review = get_review(db, review_id)
    _require_decider(actor, "approval.edit_metadata", review, context)
    if review.status != "pending_review":
        raise ConflictError("Metadata hanya bisa diedit saat konten menunggu review.")
    artifact, version, _ = _parts(db, review)
    meta = copy.deepcopy(version.platform_metadata or {})
    entries = meta.get("platforms") or {}
    if data.platform not in entries:
        raise ValidationFailed("Platform tidak ada di metadata konten ini.")
    entry = dict(entries[data.platform])
    before = dict(entry)
    if data.title is not None:
        if not PLATFORMS[data.platform]["title_max"]:
            raise ValidationFailed(f"{PLATFORMS[data.platform]['label']} tidak memakai judul terpisah.")
        entry["title"] = writer.clean(data.title, 200)
    if data.caption is not None:
        entry["caption"] = data.caption.replace("\r\n", "\n").strip()
    if data.hashtags is not None:
        tags = []
        for raw in data.hashtags:
            tag = raw.strip().replace(" ", "")
            if tag:
                tags.append(tag if tag.startswith("#") else "#" + tag)
        entry["hashtags"] = list(dict.fromkeys(tags))
    if entry == before:
        raise ValidationFailed("Tidak ada perubahan.")
    problems = validate_entries({data.platform: entry})
    if problems:
        raise ValidationFailed("; ".join(problems))
    if scan_text(" ".join([entry.get("title", ""), entry.get("caption", "")]), settings.secret_values()):
        raise ValidationFailed("Metadata tampak berisi rahasia.")
    entries[data.platform] = entry
    meta["platforms"] = entries
    meta["hash"] = md.metadata_hash(entries)  # sama dengan promo.metadata_hash
    meta["edited_by_manager"] = True
    version.platform_metadata = meta
    version.metadata_hash = meta["hash"]
    review.metadata_hash = meta["hash"]
    latest = _latest_revision(db, version)
    revision = MetadataRevision(
        version_id=version.id,
        revision=(latest.revision if latest else 0) + 1,
        platform_metadata=copy.deepcopy(meta),
        metadata_hash=meta["hash"],
        edited_by_label=actor.label,
        by_manager=True,
        note=writer.clean(data.note, 300) or f"Edit {PLATFORMS[data.platform]['label']} oleh Manager.",
    )
    db.add(revision)
    path = content_service.version_dir(settings, version) / "metadata.json"
    pipeline.write_json(path, meta)
    content_service._register(  # noqa: SLF001 — registrasi aset bersama Content Factory
        db,
        settings,
        artifact,
        version,
        path,
        "metadata",
        origin="manager-edited",
        license_="owned-generated",
        provider="manager",
        is_mock=bool(meta.get("mock")),
        employee=None,
    )
    db.commit()
    audit(
        actor,
        "approval.edit_metadata",
        resource_type="approval",
        resource_id=review.id,
        details={
            "platform": data.platform,
            "revision": revision.revision,
            "changed": sorted(k for k in entry if entry.get(k) != before.get(k)),
            "metadata_hash": meta["hash"],
        },
        context=context,
    )
    return revision


# ---------------------------------------------------------------------------- Brain


def _append_note(
    db: Session, settings: Settings, actor: PolicyActor, artifact: Artifact, section: str
) -> None:
    brain = BrainService(settings)
    bactor = BrainActor(kind="human", label=actor.label, user_id=actor.user_id)
    for _ in range(3):
        try:
            doc = brain.read_note(db, artifact.brain_path)
            brain.write_note(
                db,
                bactor,
                artifact.brain_path,
                doc.content.rstrip("\n") + "\n\n" + section.strip() + "\n",
                base_hash=doc.content_hash,
                message=f"keputusan review {artifact.slug}",
            )
            return
        except BrainConflict:
            continue
        except BrainNotFound:
            return
        except Exception:  # noqa: BLE001
            log.exception("Catatan keputusan review gagal ditulis ke Brain")
            return


def _learning_note(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    mission: Mission,
    artifact: Artifact,
    version: ArtifactVersion,
    reason: str,
) -> str:
    today = _now().astimezone(_tz(settings)).date().isoformat()
    path = f"05-learnings/content-rejections/{today}-{artifact.slug}-v{version.version}.md"
    title = f"Konten ditolak: {artifact.title} v{version.version}"
    body = (
        "---\n"
        f'title: "{title.replace(chr(34), chr(39))}"\n'
        "type: learning\n"
        f"mission: {mission.slug}\n"
        "tags: [content, rejection, approval]\n"
        "trust: verified\n"
        "---\n\n"
        f"# {title}\n\n"
        f"- Misi: [[01-missions/{mission.slug}/mission|{mission.name}]]\n"
        f"- Konten: [[{artifact.brain_path.removesuffix('.md')}|{artifact.title}]]\n"
        f"- Ditolak oleh: {actor.label} pada {_now():%Y-%m-%d %H:%M} UTC\n"
        f"- Skor QC saat ditolak: {version.qc_score}\n\n"
        "## Alasan Manager\n\n"
        f"{reason}\n\n"
        "## Pelajaran untuk tim\n\n"
        "Hindari pola ini pada produksi berikutnya; AI Employee membaca catatan `05-learnings/` lewat "
        "Context Builder.\n"
    )
    try:
        BrainService(settings).write_note(
            db,
            BrainActor(kind="human", label=actor.label, user_id=actor.user_id),
            path,
            body,
            base_hash=None,
            message=f"pelajaran: {artifact.slug} ditolak",
        )
    except Exception:  # noqa: BLE001
        log.exception("Catatan pelajaran penolakan gagal ditulis")
        return ""
    return path


# ---------------------------------------------------------------------------- jobs (Manager)


def get_job(db: Session, job_id: uuid.UUID) -> PublishJob:
    job = db.get(PublishJob, job_id)
    if job is None:
        raise NotFoundError("Job publishing tidak ditemukan.")
    return job


def list_jobs(
    db: Session,
    *,
    status: str | None = None,
    platform: str | None = None,
    mission_id: uuid.UUID | None = None,
    limit: int = 200,
) -> list[PublishJob]:
    stmt = select(PublishJob)
    if status:
        stmt = stmt.where(PublishJob.status == status)
    if platform:
        stmt = stmt.where(PublishJob.platform == platform)
    if mission_id:
        stmt = stmt.where(PublishJob.mission_id == mission_id)
    return list(db.scalars(stmt.order_by(PublishJob.scheduled_at.desc()).limit(limit)))


def _manage(actor: PolicyActor, action: str, job: PublishJob, context: RequestContext | None) -> None:
    require_human(
        actor, "publishing:manage", action, resource_type="publish_job", resource_id=job.id, context=context
    )


def cancel_job(
    db: Session, actor: PolicyActor, job_id: uuid.UUID, *, context: RequestContext | None = None
) -> PublishJob:
    job = db.scalar(select(PublishJob).where(PublishJob.id == job_id).with_for_update())
    if job is None:
        raise NotFoundError("Job publishing tidak ditemukan.")
    _manage(actor, "publishing.cancel", job, context)
    if job.status == "uploading":
        raise ConflictError("Video sedang diunggah — tidak bisa dibatalkan di tengah jalan.")
    if job.status not in (*OPEN_JOB_STATUSES, "failed"):
        raise ConflictError(f"Job berstatus '{job.status}' tidak dapat dibatalkan.")
    job.status = "cancelled"
    job.last_error = f"Dibatalkan oleh {actor.label}."
    _sync_version_status(db, job)
    db.commit()
    audit(
        actor,
        "publishing.cancel",
        resource_type="publish_job",
        resource_id=job.id,
        details={"platform": job.platform},
        context=context,
    )
    return job


def retry_job(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    job_id: uuid.UUID,
    *,
    context: RequestContext | None = None,
) -> PublishJob:
    job = db.scalar(select(PublishJob).where(PublishJob.id == job_id).with_for_update())
    if job is None:
        raise NotFoundError("Job publishing tidak ditemukan.")
    _manage(actor, "publishing.retry", job, context)
    if job.status not in ("failed", "blocked"):
        raise ConflictError("Hanya job gagal/tertahan yang bisa dicoba lagi.")
    review = db.get(Approval, job.approval_id)
    if review is None or review.status != "approved":
        raise ConflictError("Approval untuk job ini tidak berlaku lagi — review ulang di Approval Center.")
    row = channel(db, job.platform)
    if not (row.mode == "api" and channel_connected(row)):
        raise ConflictError("Platform ini tidak dalam mode upload otomatis / akun belum terhubung.")
    job.mode, job.adapter, job.is_mock = "api", row.adapter, row.adapter == "mock"
    job.status = "scheduled"
    job.attempts = 0
    job.scheduled_at = next_slot(db, settings, row, _now(), exclude=job.id)
    job.last_error = ""
    db.commit()
    audit(
        actor,
        "publishing.retry",
        resource_type="publish_job",
        resource_id=job.id,
        details={"platform": job.platform},
        context=context,
    )
    dispatch_due(db, settings)
    return job


def mark_published(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    job_id: uuid.UUID,
    url: str,
    *,
    context: RequestContext | None = None,
) -> PublishJob:
    """Manual Publishing Mode: Manager sudah mengunggah paket yang di-approve dan mencatat tautannya."""
    job = db.scalar(select(PublishJob).where(PublishJob.id == job_id).with_for_update())
    if job is None:
        raise NotFoundError("Job publishing tidak ditemukan.")
    _manage(actor, "publishing.mark_published", job, context)
    if job.status not in ("manual_ready", "blocked", "failed"):
        raise ConflictError(f"Job berstatus '{job.status}' tidak dapat ditandai tayang.")
    url = url.strip()
    if url and not url.startswith(("https://", "http://")):
        raise ValidationFailed("Tautan harus diawali http:// atau https://")
    review = db.get(Approval, job.approval_id)
    version = db.get(ArtifactVersion, job.version_id)
    if review is None or version is None or review.status != "approved":
        raise ConflictError("Approval untuk paket ini tidak berlaku lagi.")
    if PLATFORMS[job.platform].get("kind") == "deploy" and not url:
        raise ValidationFailed("Isi URL situs yang sudah online (dipakai untuk tautan posting promosi).")
    job.status = "published"
    job.mode = "manual"
    job.published_at = _now()
    job.external_url = url[:512]
    job.last_error = ""
    if PLATFORMS[job.platform].get("kind") == "deploy":
        project_service.record_deploy(
            db, job.artifact_id, "manual", site_id="", site_name="", url=url, deploy_id=str(job.id)
        )
        _release_promos(db, job)
    _sync_version_status(db, job)
    db.commit()
    audit(
        actor,
        "publishing.mark_published",
        resource_type="publish_job",
        resource_id=job.id,
        details={"platform": job.platform, "url": url[:200]},
        context=context,
    )
    return job


def manual_package(db: Session, settings: Settings, job: PublishJob) -> dict[str, Any]:
    version = db.get(ArtifactVersion, job.version_id)
    assert version is not None
    entry = _platform_entries(version).get(job.platform, {})
    review = db.get(Approval, job.approval_id)
    video = _video_asset(db, version)
    kind = PLATFORMS[job.platform].get("kind", "video")
    thumb = _video_asset(db, version, "thumbnail") if kind == "video" else _og_home(db, version)
    caption = entry.get("caption", "")
    url = promo_url(db, job) if kind == "social" else ""
    if kind == "social":
        caption = promo.render_caption(caption, url) if url else caption
    return {
        "job_id": job.id,
        "platform": job.platform,
        "kind": kind,
        "label": PLATFORMS[job.platform]["label"],
        "upload_page": UPLOAD_PAGES[job.platform],
        "title": entry.get("title", ""),
        "caption": caption,
        "site_url": url,
        "url_missing": kind == "social" and promo.URL_PLACEHOLDER in caption,
        "hashtags": entry.get("hashtags", []),
        "video_asset_id": video.id if video else None,
        "thumbnail_asset_id": thumb.id if thumb else None,
        "video_sha256": job.video_sha256,
        "approval_valid": bool(review and review.status == "approved"),
        "hash_ok": review is not None
        and binding_problem(db, settings, review, version, job.platform) is None,
        "expires_at": review.expires_at if review else None,
        "suggested_time": job.scheduled_at,
    }


def _sync_version_status(db: Session, job: PublishJob) -> None:
    """Semua job approval selesai & ≥1 tayang → versi/konten `published`."""
    db.flush()
    statuses = [
        s for (s,) in db.execute(select(PublishJob.status).where(PublishJob.approval_id == job.approval_id))
    ]
    if "published" in statuses and not any(s in OPEN_JOB_STATUSES + ("uploading",) for s in statuses):
        version = db.get(ArtifactVersion, job.version_id)
        artifact = db.get(Artifact, job.artifact_id)
        if version is not None and artifact is not None and version.status == "approved":
            version.status = "published"
            if artifact.current_version == version.version:
                artifact.status = "published"


# ---------------------------------------------------------------------------- scheduler & execution


def dispatch_due(db: Session, settings: Settings, *, now: datetime | None = None) -> int:
    from backend.app.services.run_queue import enqueue_publish

    now = now or _now()
    due = list(
        db.scalars(
            select(PublishJob)
            .where(PublishJob.status == "scheduled", PublishJob.scheduled_at <= now)
            .order_by(PublishJob.scheduled_at)
            .with_for_update(skip_locked=True)
        )
    )
    for job in due:
        job.status = "queued"
    db.commit()
    for job in due:
        if not enqueue_publish(job.id):
            log.warning("Job %s belum bisa masuk antrean (broker mati?) — dicoba di tick berikutnya", job.id)
            fresh = db.get(PublishJob, job.id)
            if fresh is not None and fresh.status == "queued":
                fresh.status = "scheduled"
                db.commit()
    return len(due)


def expire_approvals(db: Session, settings: Settings, *, now: datetime | None = None) -> int:
    now = now or _now()
    count = 0
    for review in db.scalars(
        select(Approval).where(Approval.status == "approved", Approval.expires_at < now).with_for_update()
    ):
        pending = [
            j
            for j in db.scalars(select(PublishJob).where(PublishJob.approval_id == review.id))
            if j.status in (*OPEN_JOB_STATUSES, "failed")
        ]
        if not pending:
            continue
        if any(
            j.status == "uploading"
            for j in db.scalars(select(PublishJob).where(PublishJob.approval_id == review.id))
        ):
            continue
        artifact, version, _ = _parts(db, review)
        review.status = "expired"
        review.invalid_reason = "Masa berlaku approval habis sebelum semua upload selesai."
        for job in pending:
            job.status = "cancelled"
            job.last_error = "Approval kedaluwarsa — wajib review ulang."
        published = db.scalar(
            select(func.count())
            .select_from(PublishJob)
            .where(PublishJob.approval_id == review.id, PublishJob.status == "published")
        )
        db.flush()
        db.add(
            Approval(
                artifact_id=artifact.id,
                version_id=version.id,
                mission_id=artifact.mission_id,
                status="pending_review",
                video_sha256=version.video_sha256,
                metadata_hash=version.metadata_hash,
            )
        )
        if not published:
            version.status = artifact.status = "ready_for_review"
        _notify(
            db,
            "approval.expired",
            f"Approval kedaluwarsa: {artifact.title} v{version.version}",
            "Belum semua platform terunggah sebelum masa berlaku habis. Konten kembali ke antrean review.",
            level="warning",
            link="/approvals",
            mission_id=artifact.mission_id,
        )
        count += 1
    db.commit()
    return count


def recover_stale_uploads(db: Session, *, now: datetime | None = None) -> int:
    """Worker mati di tengah upload: status tidak pasti → `failed` (tidak diulang: cegah upload ganda)."""
    cutoff = (now or _now()) - timedelta(minutes=STALE_UPLOAD_MINUTES)
    count = 0
    for job in db.scalars(
        select(PublishJob)
        .where(PublishJob.status == "uploading", PublishJob.started_at < cutoff)
        .with_for_update()
    ):
        job.status = "failed"
        job.last_error = (
            "Upload terputus (worker berhenti). Status di platform tidak pasti — periksa platform dulu, lalu "
            "Coba lagi atau Tandai sudah tayang."
        )
        _notify(
            db,
            "publish.failed",
            f"Upload terputus: {PLATFORMS[job.platform]['label']}",
            job.last_error,
            level="error",
            link="/publishing",
            mission_id=job.mission_id,
        )
        count += 1
    db.commit()
    return count


def backfill_reviews(db: Session) -> int:
    """Versi `ready_for_review` yang dibuat sebelum Phase 8 (tanpa Approval) dimasukkan ke Approval Center.

    Hanya versi terkini, misi belum diarsipkan/selesai, dan versi tanpa catatan approval apa pun; idempoten.
    """
    rows = db.execute(
        select(ArtifactVersion, Artifact)
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .join(Mission, Mission.id == Artifact.mission_id)
        .where(
            Mission.status.not_in(("archived", "completed")),
            Artifact.status == "ready_for_review",
            ArtifactVersion.status == "ready_for_review",
            ArtifactVersion.version == Artifact.current_version,
            # hanya versi TANPA catatan approval apa pun (review yang sudah ditutup tidak dibuka lagi)
            ~select(Approval.id).where(Approval.version_id == ArtifactVersion.id).exists(),
        )
    ).all()
    for version, artifact in rows:
        open_review(db, version, artifact, actor_label="Sistem (backfill Phase 8)")
    if rows:
        db.commit()
    return len(rows)


def tick(db: Session, settings: Settings) -> dict[str, int]:
    return {
        "backfilled": backfill_reviews(db),
        "expired": expire_approvals(db, settings),
        "recovered": recover_stale_uploads(db),
        "dispatched": dispatch_due(db, settings),
    }


def _claim(db: Session, job_id: uuid.UUID) -> PublishJob | None:
    # NO KEY UPDATE: tidak bentrok dengan kunci FK transaksi pembuat job (lihat orchestration._claim).
    job = db.scalar(
        select(PublishJob).where(PublishJob.id == job_id).with_for_update(skip_locked=True, key_share=True)
    )
    if job is None or job.status != "queued":
        db.rollback()
        return None
    job.status = "uploading"
    job.attempts += 1
    job.started_at = _now()
    db.commit()
    return job


@dataclass
class Check:
    ok: bool
    action: Literal["upload", "block", "reschedule", "invalidate", "expire", "cancel"]
    reason: str = ""
    when: datetime | None = None


def validate_before_upload(
    db: Session, settings: Settings, job: PublishJob, *, now: datetime | None = None
) -> Check:
    """Validasi ulang di backend tepat sebelum upload (MASTER_PROMPT 6.2 Validasi Approval #4)."""
    now = now or _now()
    review = db.get(Approval, job.approval_id)
    version = db.get(ArtifactVersion, job.version_id)
    mission = db.get(Mission, job.mission_id)
    if review is None or version is None or mission is None:
        return Check(False, "cancel", "Approval/versi/misi tidak ditemukan.")
    if not settings.require_manager_review_before_upload or settings.allow_unapproved_publish:
        return Check(False, "block", "Konfigurasi keamanan upload tidak sah.")
    if review.status != "approved" or review.decided_by is None:
        return Check(False, "cancel", f"Approval berstatus '{review.status}', bukan approved.")
    if review.expires_at is None or review.expires_at <= now:
        return Check(False, "expire", "Approval kedaluwarsa — wajib review ulang.")
    if job.platform not in review.approved_platforms:
        return Check(False, "cancel", "Platform tidak termasuk yang di-approve.")
    if job.video_sha256 != review.video_sha256 or job.metadata_hash != review.platform_hashes.get(
        job.platform
    ):
        return Check(False, "invalidate", "Hash job tidak cocok dengan approval.")
    problem = binding_problem(db, settings, review, version, job.platform)
    if problem:
        return Check(False, "invalidate", problem)
    waiting = _promo_dependency(db, job, review, now)
    if waiting is not None:
        return waiting
    decision = policy_service.evaluate(db, settings, risk_level_code="R3", mission=mission)
    if decision.kill_switch_active:
        return Check(False, "block", "Kill Switch aktif — upload dihentikan.")
    if mission.status in policy_service.INACTIVE_MISSION_STATUSES:
        return Check(False, "block", f"Misi berstatus {mission.status} — upload ditahan.")
    if not settings.publishing_enabled:
        return Check(False, "block", "PUBLISHING_ENABLED=false — upload otomatis dimatikan di .env backend.")
    row = channel(db, job.platform)
    if row.mode != "api" or not channel_connected(row) or row.adapter != job.adapter:
        return Check(False, "block", "Akun platform tidak terhubung / mode bukan upload otomatis.")
    tz = _tz(settings)
    local = now.astimezone(tz)
    start = datetime.combine(local.date(), time.fromisoformat(row.window_start), tz)
    end = datetime.combine(local.date(), time.fromisoformat(row.window_end), tz)
    if row.daily_limit == 0:
        return Check(
            False, "block", "Batas harian platform = 0 — upload otomatis dimatikan untuk platform ini."
        )
    over_limit = _published_on(db, job.platform, local.date(), tz, exclude=job.id) >= row.daily_limit
    if not (start <= local < end) or over_limit:
        base = datetime.combine(local.date() + timedelta(days=1), time(0, 0), tz) if over_limit else now
        when = next_slot(db, settings, row, base, exclude=job.id)
        if when >= review.expires_at:
            return Check(False, "expire", "Tidak ada slot tayang sebelum approval kedaluwarsa.")
        return Check(False, "reschedule", "Di luar jendela tayang / batas harian tercapai.", when)
    return Check(True, "upload")


def _deploy_job(db: Session, job: PublishJob) -> PublishJob | None:
    return db.scalar(
        select(PublishJob).where(PublishJob.approval_id == job.approval_id, PublishJob.platform == "website")
    )


def promo_url(db: Session, job: PublishJob) -> str:
    """URL situs untuk posting promosi: deploy approval ini, atau deploy sungguhan/manual sebelumnya."""
    deploy = _deploy_job(db, job)
    if deploy is not None and deploy.status == "published" and deploy.external_url:
        return deploy.external_url
    return project_service.live_url(db, job.artifact_id)


def _release_promos(db: Session, deploy: PublishJob) -> int:
    """Deploy selesai → posting promosi yang menunggu boleh jalan di tick berikutnya."""
    now = _now()
    count = 0
    for promo_job in db.scalars(
        select(PublishJob).where(
            PublishJob.approval_id == deploy.approval_id,
            PublishJob.status == "scheduled",
            PublishJob.scheduled_at > now,
        )
    ):
        if PLATFORMS.get(promo_job.platform, {}).get("kind") == "social":
            promo_job.scheduled_at = now
            count += 1
    return count


def _promo_dependency(db: Session, job: PublishJob, review: Approval, now: datetime) -> Check | None:
    """Posting sosial yang memuat `{url}` menunggu deploy website selesai (urutan: deploy → promosi)."""
    if PLATFORMS.get(job.platform, {}).get("kind") != "social":
        return None
    version = db.get(ArtifactVersion, job.version_id)
    text = (_platform_entries(version).get(job.platform) or {}).get("caption", "") if version else ""
    if promo.URL_PLACEHOLDER not in text:
        return None
    deploy = _deploy_job(db, job)
    if deploy is not None and deploy.status in ACTIVE_JOB_STATUSES + ("manual_ready", "uploading"):
        when = now + timedelta(seconds=PROMO_WAIT_SECONDS)
        if review.expires_at is not None and when >= review.expires_at:
            return Check(False, "expire", "Deploy website belum selesai sebelum approval kedaluwarsa.")
        return Check(False, "reschedule", "Menunggu deploy website selesai (tautan situs belum ada).", when)
    if not promo_url(db, job):
        return Check(
            False,
            "block",
            "Belum ada URL situs yang online untuk tautan promosi. Deploy website (sungguhan/manual) dulu — "
            "deploy MOCK tidak menghasilkan URL.",
        )
    return None


def _published_on(db: Session, platform: str, day: date, tz: ZoneInfo, *, exclude: uuid.UUID) -> int:
    start = datetime.combine(day, time(0, 0), tz).astimezone(UTC)
    return int(
        db.scalar(
            select(func.count())
            .select_from(PublishJob)
            .where(
                PublishJob.id != exclude,
                PublishJob.platform == platform,
                PublishJob.status.in_(("published", "uploading")),
                PublishJob.mode == "api",
                func.coalesce(PublishJob.published_at, PublishJob.started_at) >= start,
                func.coalesce(PublishJob.published_at, PublishJob.started_at) < start + timedelta(days=1),
            )
        )
        or 0
    )


def build_adapter(db: Session, settings: Settings, job: PublishJob, *, http: Any = None) -> Any:
    row = channel(db, job.platform)
    kind = PLATFORMS[job.platform].get("kind", "video")
    if job.adapter == "mock" and kind == "deploy":
        return MockDeployAdapter(settings.storage_root / "published-mock")
    if job.adapter == "mock" and kind == "social":
        return MockPostAdapter(settings.storage_root / "published-mock")
    if job.adapter == "netlify":
        return netlify_hosting.NetlifyAdapter(
            settings.netlify_auth_token.get_secret_value(),
            api_base=settings.netlify_api_base,
            timeout_seconds=settings.netlify_deploy_timeout_seconds,
            http=http,
        )
    if job.adapter == "mock":
        return MockAdapter(settings.storage_root / "published-mock")
    if job.adapter == "youtube":
        credentials = crypto.decrypt_json(settings, row.credentials_encrypted)

        def save(updated: dict[str, Any]) -> None:
            fresh = db.get(PublishingChannel, job.platform)
            if fresh is not None:
                fresh.credentials_encrypted = crypto.encrypt_json(settings, updated)
                fresh.token_expires_at = datetime.fromtimestamp(int(updated["expires_at"]), UTC)
                db.commit()

        return youtube.YouTubeAdapter(
            _oauth_client(settings, job.platform), credentials, on_credentials=save, http=http
        )
    raise PublishError(f"Adapter '{job.adapter}' tidak dikenal.", permanent=True)


#: diganti di tes untuk menyuntikkan transport HTTP palsu ke adapter YouTube
HTTP_OVERRIDE: Any = None


def execute_job(job_id: uuid.UUID, *, settings: Settings | None = None) -> str:
    from backend.app.core.config import get_settings
    from backend.app.database.session import get_session_factory

    settings = settings or get_settings()
    with get_session_factory()() as db:
        job = _claim(db, job_id)
        if job is None:
            current = db.get(PublishJob, job_id)
            return current.status if current else "missing"
        return _execute(db, settings, job)


def _execute(db: Session, settings: Settings, job: PublishJob) -> str:
    label = PLATFORMS[job.platform]["label"]
    artifact = db.get(Artifact, job.artifact_id)
    title = artifact.title if artifact else "-"
    check = validate_before_upload(db, settings, job)
    if not check.ok:
        return _handle_check(db, settings, job, check, label, title)
    if job.external_id:  # sudah pernah berhasil (idempotensi): jangan unggah ulang
        job.status = "published"
        db.commit()
        return "published"
    version = db.get(ArtifactVersion, job.version_id)
    assert version is not None
    kind = PLATFORMS[job.platform].get("kind", "video")
    primary = _video_asset(db, version)
    thumb = _video_asset(db, version, "thumbnail")
    try:
        adapter = build_adapter(db, settings, job, http=HTTP_OVERRIDE)
        assert primary is not None
        entry = _platform_entries(version)[job.platform]
        if kind == "deploy":
            assert artifact is not None
            existing = db.scalar(
                select(HostedSite).where(
                    HostedSite.artifact_id == artifact.id, HostedSite.provider == job.adapter
                )
            )
            result: PublishResult = adapter.deploy(
                DeployRequest(
                    bundle_path=content_service.asset_file(settings, primary),
                    bundle_sha256=job.video_sha256,
                    site_name=existing.site_name if existing else project_service.site_name(artifact),
                    site_id=existing.external_site_id if existing else "",
                    idempotency_key=job.idempotency_key,
                )
            )
        elif kind == "social":
            url = promo_url(db, job)
            text = promo.render_caption(entry.get("caption", ""), url)
            if promo.URL_PLACEHOLDER in entry.get("caption", "") and not url:
                raise PublishError("URL situs belum ada untuk tautan promosi.", permanent=True)
            result = adapter.post(job.platform, text, job.idempotency_key)
        else:
            result = adapter.publish(
                PublishRequest(
                    platform=job.platform,
                    video_path=content_service.asset_file(settings, primary),
                    thumbnail_path=content_service.asset_file(settings, thumb) if thumb else None,
                    metadata=entry,
                    idempotency_key=job.idempotency_key,
                    visibility=channel(db, job.platform).visibility,
                )
            )
    except (PublishError, crypto.CredentialError, NotFoundError, ConflictError) as exc:
        permanent = getattr(exc, "permanent", True)
        return _fail(db, settings, job, str(exc), permanent=permanent, label=label, title=title)
    except Exception as exc:  # noqa: BLE001
        log.exception("Upload %s gagal tak terduga", job.id)
        return _fail(
            db,
            settings,
            job,
            f"Error tak terduga: {type(exc).__name__}",
            permanent=False,
            label=label,
            title=title,
        )
    job = db.get(PublishJob, job.id) or job
    job.status = "published"
    job.published_at = _now()
    job.external_id = result.external_id[:256]
    job.external_url = result.url[:512]
    job.is_mock = result.mock
    job.last_error = ""
    if kind == "deploy":
        project_service.record_deploy(
            db,
            job.artifact_id,
            job.adapter,
            site_id=str(result.detail.get("site_id", "")),
            site_name=str(result.detail.get("site_name", "")),
            url=result.url,
            deploy_id=result.external_id,
        )
        _release_promos(db, job)
    _sync_version_status(db, job)
    _notify(
        db,
        "publish.succeeded",
        f"{'MOCK — ' if result.mock else ''}Terunggah ke {label}: {title}",
        (
            "Simulasi MOCK: situs TIDAK online di mana pun."
            if kind == "deploy"
            else "Simulasi MOCK: tidak tayang di platform mana pun."
        )
        if result.mock
        else f"Tautan: {result.url}"
        + (
            f" (status YouTube: {result.detail.get('privacy_status')})"
            if result.detail.get("privacy_status")
            else ""
        ),
        level="success",
        link="/publishing",
        mission_id=job.mission_id,
    )
    db.commit()
    audit(
        PolicyActor(kind="system", label="publishing-agent", user_id=None, permissions=frozenset()),
        "publishing.upload",
        resource_type="publish_job",
        resource_id=job.id,
        details={
            "platform": job.platform,
            "adapter": job.adapter,
            "mock": result.mock,
            "external_id": job.external_id,
            "video_sha256": job.video_sha256,
            "attempt": job.attempts,
        },
    )
    _emit_safe(
        db,
        "publish.succeeded",
        f"{'[MOCK] ' if result.mock else ''}'{title}' terunggah ke {label}.",
        level="success",
        mission_id=job.mission_id,
        actor_label="Publishing Agent",
        data={"job_id": str(job.id), "platform": job.platform, "mock": result.mock},
    )
    return "published"


def _handle_check(
    db: Session, settings: Settings, job: PublishJob, check: Check, label: str, title: str
) -> str:
    review = db.get(Approval, job.approval_id)
    if check.action == "reschedule" and check.when is not None:
        job.status = "scheduled"
        job.scheduled_at = check.when
        job.attempts = max(0, job.attempts - 1)
        job.last_error = check.reason
        db.commit()
        return "scheduled"
    if check.action == "invalidate" and review is not None:
        invalidate(db, settings, review, check.reason)
        job.status = "cancelled"
    elif check.action == "expire":
        job.status = "cancelled"
        if review is not None:
            review.expires_at = min(review.expires_at or _now(), _now() - timedelta(seconds=1))
    else:
        job.status = "blocked" if check.action == "block" else "cancelled"
    job.attempts = max(0, job.attempts - 1)
    job.last_error = check.reason
    _notify(
        db,
        "publish.blocked",
        f"Upload ditahan: {label} — {title}",
        check.reason,
        level="warning",
        link="/publishing",
        mission_id=job.mission_id,
    )
    db.commit()
    if check.action == "expire":
        expire_approvals(db, settings)
    audit(
        PolicyActor(kind="system", label="publishing-agent", user_id=None, permissions=frozenset()),
        "publishing.blocked",
        "denied",
        resource_type="publish_job",
        resource_id=job.id,
        details={"platform": job.platform, "reason": check.reason, "action": check.action},
    )
    return job.status


def _fail(
    db: Session, settings: Settings, job: PublishJob, message: str, *, permanent: bool, label: str, title: str
) -> str:
    db.rollback()
    job = db.get(PublishJob, job.id) or job
    job.last_error = message[:2000]
    if not permanent and job.attempts < job.max_attempts:
        delay = settings.publish_retry_backoff_seconds * (2 ** (job.attempts - 1))
        job.status = "scheduled"
        job.scheduled_at = _now() + timedelta(seconds=delay)
        db.commit()
        return "scheduled"
    job.status = "failed"
    _notify(
        db,
        "publish.failed",
        f"Upload gagal: {label} — {title}",
        message[:500],
        level="error",
        link="/publishing",
        mission_id=job.mission_id,
    )
    db.commit()
    audit(
        PolicyActor(kind="system", label="publishing-agent", user_id=None, permissions=frozenset()),
        "publishing.upload",
        "failure",
        resource_type="publish_job",
        resource_id=job.id,
        details={"platform": job.platform, "error": message[:300], "attempts": job.attempts},
    )
    _emit_safe(
        db,
        "publish.failed",
        f"Upload '{title}' ke {label} gagal: {message[:140]}",
        level="error",
        mission_id=job.mission_id,
        actor_label="Publishing Agent",
        data={"job_id": str(job.id)},
    )
    return "failed"


# ---------------------------------------------------------------------------- notifications


def list_notifications(db: Session, *, limit: int = 30) -> tuple[list[Notification], int]:
    rows = list(db.scalars(select(Notification).order_by(Notification.created_at.desc()).limit(limit)))
    unread = int(
        db.scalar(select(func.count()).select_from(Notification).where(Notification.read_at.is_(None))) or 0
    )
    return rows, unread


def mark_read(db: Session, ids: list[uuid.UUID] | None) -> int:
    stmt = select(Notification).where(Notification.read_at.is_(None))
    if ids:
        stmt = stmt.where(Notification.id.in_(ids))
    count = 0
    for row in db.scalars(stmt):
        row.read_at = _now()
        count += 1
    db.commit()
    return count


# ---------------------------------------------------------------------------- Review Package


def _read_text(settings: Settings, db: Session, version: ArtifactVersion, kind: str) -> str:
    asset = _video_asset(db, version, kind)
    if asset is None:
        return ""
    try:
        return content_service.asset_file(settings, asset).read_text(encoding="utf-8")[:20000]
    except (NotFoundError, OSError, UnicodeDecodeError):
        return ""


def _diff(prev: ArtifactVersion | None, version: ArtifactVersion) -> dict[str, Any] | None:
    if prev is None:
        return None
    old = {s.get("index"): s for s in (prev.script or {}).get("scenes", [])}
    new = {s.get("index"): s for s in (version.script or {}).get("scenes", [])}
    scenes = []
    for idx in sorted(set(old) | set(new), key=lambda x: x or 0):
        a, b = old.get(idx), new.get(idx)
        if (a or {}).get("narration") != (b or {}).get("narration"):
            scenes.append(
                {
                    "index": idx,
                    "before": (a or {}).get("narration", ""),
                    "after": (b or {}).get("narration", ""),
                }
            )
    meta = []
    pa, pb = _platform_entries(prev), _platform_entries(version)
    for key in sorted(set(pa) | set(pb)):
        for field_ in ("title", "caption", "hashtags"):
            if (pa.get(key) or {}).get(field_) != (pb.get(key) or {}).get(field_):
                meta.append({"platform": key, "field": field_})
    return {
        "previous_version": prev.version,
        "revision_note": version.revision_note,
        "qc_before": prev.qc_score,
        "qc_after": version.qc_score,
        "duration_before": prev.duration_seconds,
        "duration_after": version.duration_seconds,
        "video_changed": prev.video_sha256 != version.video_sha256,
        "scenes": scenes,
        "metadata_changes": meta,
    }


def review_package(db: Session, settings: Settings, review: Approval) -> dict[str, Any]:
    artifact, version, mission = _parts(db, review)
    prev = db.scalar(
        select(ArtifactVersion)
        .where(
            ArtifactVersion.artifact_id == artifact.id,
            ArtifactVersion.version < version.version,
            ArtifactVersion.status.notin_(("producing", "cancelled", "failed")),
        )
        .order_by(ArtifactVersion.version.desc())
        .limit(1)
    )
    assets = content_service.assets_of(db, version.id)
    by_kind = {a.kind: a for a in assets}
    check = db.scalar(select(QualityCheck).where(QualityCheck.version_id == version.id))
    claims = list(
        db.scalars(select(FactClaim).where(FactClaim.version_id == version.id).order_by(FactClaim.key))
    )
    sources = list(
        db.scalars(
            select(ResearchSource).where(ResearchSource.version_id == version.id).order_by(ResearchSource.key)
        )
    )
    channels = {c.platform: c for c in ensure_channels(db)}
    entries = _platform_entries(version)
    now = _now()
    plan = []
    for platform in artifact.platforms:
        row = channels[platform]
        api = row.mode == "api" and channel_connected(row) and settings.auto_upload_after_approval
        plan.append(
            {
                "platform": platform,
                "label": PLATFORMS[platform]["label"],
                "mode": "api" if api else "manual",
                "adapter": row.adapter if api else "manual",
                "mock": api and row.adapter == "mock",
                "account_label": row.account_label,
                "proposed_at": next_slot(db, settings, row, now) if api else None,
                "window": f"{row.window_start}–{row.window_end}",
                "daily_limit": row.daily_limit,
                "reason": "" if api else MANUAL_REASON[platform],
                "hash": platform_hash(entries[platform]) if platform in entries else "",
            }
        )
    runs = list(
        db.scalars(
            select(TaskRun)
            .join(Task, Task.id == TaskRun.task_id)
            .where(Task.artifact_version_id == version.id)
        )
    )
    providers = sorted({r.provider for r in runs if r.provider})
    revisions = list(
        db.scalars(
            select(MetadataRevision)
            .where(MetadataRevision.version_id == version.id)
            .order_by(MetadataRevision.revision)
        )
    )
    history = list(
        db.scalars(
            select(Approval).where(Approval.artifact_id == artifact.id).order_by(Approval.created_at.desc())
        )
    )
    versions = list(
        db.scalars(
            select(ArtifactVersion)
            .where(ArtifactVersion.artifact_id == artifact.id)
            .order_by(ArtifactVersion.version.desc())
        )
    )
    jobs = list(db.scalars(select(PublishJob).where(PublishJob.approval_id == review.id)))
    problem = (
        binding_problem(db, settings, review, version, None)
        if review.status in ("pending_review", "approved")
        else None
    )
    project = (
        project_service.project_view(db, settings, artifact, version) if artifact.kind != "video" else None
    )
    return {
        "review": review,
        "artifact": artifact,
        "version": version,
        "mission": mission,
        "project": project,
        "assets": assets,
        "video_asset_id": by_kind["video"].id if "video" in by_kind else None,
        "preview_asset_id": by_kind["preview"].id if "preview" in by_kind else None,
        "thumbnail_asset_id": by_kind["thumbnail"].id if "thumbnail" in by_kind else None,
        "subtitles_srt": _read_text(settings, db, version, "subtitle_srt"),
        "qc": check,
        "claims": claims,
        "sources": sources,
        "plan": plan,
        "cost": {
            "total": 0.0,
            "currency": "USD",
            "runs": len(runs),
            "providers": providers,
            "voice": (version.voice or {}).get("label", ""),
            "note": "Semua tahap memakai provider lokal/MOCK tanpa biaya API. Pencatatan biaya nyata per "
            "provider berbayar dimulai Phase 10.",
            **(
                {"voice": "", "hosting": "Netlify (paket gratis/berbayar sesuai akun Anda)"}
                if artifact.kind != "video"
                else {}
            ),
        },
        "diff": _diff(prev, version),
        "metadata_revisions": revisions,
        "history": history,
        "versions": versions,
        "jobs": jobs,
        "checklist": checklist(db, artifact.kind),
        "integrity": {
            "ok": problem is None,
            "problem": problem or "",
            "video_sha256": review.video_sha256,
            "metadata_hash": version.metadata_hash,
        },
        "expiry_days": int(effective_settings(db, settings)["approval_expiry_days"].value or 7),
        "publishing_enabled": settings.publishing_enabled,
        "auto_upload_after_approval": settings.auto_upload_after_approval,
        "kill_switch_active": policy_service.evaluate(
            db, settings, risk_level_code="R3", mission=mission
        ).kill_switch_active,
    }


def queue_summary(db: Session) -> dict[str, Any]:
    pending = int(
        db.scalar(select(func.count()).select_from(Approval).where(Approval.status == "pending_review")) or 0
    )
    jobs = dict(db.execute(select(PublishJob.status, func.count()).group_by(PublishJob.status)).all())
    return {"pending_reviews": pending, "jobs": {k: int(v) for k, v in jobs.items()}}


def published_path(settings: Settings) -> Path:
    return settings.storage_root / "published-mock"
