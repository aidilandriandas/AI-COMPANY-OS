"""Content Factory (Phase 7): produksi video 9:16 oleh AI Employee lewat runtime Phase 6.

Alur satu produksi (= satu `artifact_versions`):
    research → fact-check → script → voice → visual → subtitle → edit (FFmpeg) → qc → metadata
Setiap tahap adalah `Task` biasa (terikat `artifact_version_id`) yang dijalankan runtime LangGraph; langkah
`produce` di graph memanggil `produce_step()` di sini — alat sungguhan (TTS, Pillow, FFmpeg, ffprobe).

* File: `storage/videos/<misi>/<konten>/v<N>/` (lihat `integrations/media/pipeline.py`).
* QC gagal / hard-fail → versi `qc_failed`, tahap sisa dibatalkan, TIDAK masuk antrean review.
* QC lulus + metadata selesai → `ready_for_review` + Review Package di Approval Center (Phase 8).
* Tidak ada upload di Phase 7. File final tidak pernah dihapus otomatis (arsip saja).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import mimetypes
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ai_engine.content import metadata as md
from ai_engine.content import qc as qc_engine
from ai_engine.content import writer
from backend.app.core.config import Settings
from backend.app.models import (
    AiEmployee,
    Artifact,
    ArtifactVersion,
    FactClaim,
    MediaAsset,
    Mission,
    QualityCheck,
    ResearchSource,
    Task,
)
from backend.app.models.orchestration import ACTIVE_RUN_STATUSES, TaskRun
from backend.app.realtime.events import emit
from backend.app.services import budget, storage
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.brain import index as brain_index
from backend.app.services.brain.service import BrainActor, BrainConflict, BrainNotFound, BrainService
from backend.app.services.errors import ConflictError, NotFoundError, ValidationFailed
from backend.app.services.missions import slugify
from backend.app.services.policy import PolicyActor
from backend.app.services.tasks import TaskInput, create_task
from brain_engine.security.secret_scanner import scan_text
from integrations.media import ffmpeg, pipeline, tts

log = logging.getLogger(__name__)

#: Tahap produksi (key workflow content-factory) dalam urutan wajib.
PRODUCTION_STAGES: tuple[str, ...] = (
    "research",
    "fact-check",
    "script",
    "voice",
    "visual",
    "subtitle",
    "edit",
    "qc",
    "metadata",
)
STAGE_TITLES = {
    "research": "Riset topik & sumber",
    "fact-check": "Cek fakta",
    "script": "Tulis naskah & hook",
    "voice": "Voice over (TTS)",
    "visual": "Visual adegan & thumbnail",
    "subtitle": "Subtitle",
    "edit": "Render video (FFmpeg)",
    "qc": "QC skor & hard-fail",
    "metadata": "Metadata per platform",
}
MAX_FACTS = 8
ACTIVE_VERSION_STATUSES = ("producing",)


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------- input


@dataclass
class FactInput:
    claim: str
    source_url: str = ""
    source_title: str = ""
    important: bool = True


@dataclass
class ProductionInput:
    title: str
    topic: str = ""
    angle: str = ""
    facts: list[FactInput] = field(default_factory=list)
    platforms: list[str] = field(default_factory=list)


def _validate(data: ProductionInput, settings: Settings) -> dict[str, Any]:
    title = writer.clean(data.title, 200)
    if len(title) < 3:
        raise ValidationFailed("Judul video minimal 3 karakter.")
    if len(data.facts) > MAX_FACTS:
        raise ValidationFailed(f"Maksimal {MAX_FACTS} klaim fakta per video.")
    facts: list[dict[str, Any]] = []
    for i, fact in enumerate(data.facts, 1):
        claim = writer.clean(fact.claim, 400)
        if not claim:
            continue
        url = writer.clean(fact.source_url, 500)
        if url and not re.match(r"^https?://", url, re.IGNORECASE):
            raise ValidationFailed(f"Sumber fakta {i} harus URL http/https (atau dikosongkan).")
        facts.append(
            {
                "claim": claim,
                "source_url": url,
                "source_title": writer.clean(fact.source_title, 200),
                "important": bool(fact.important),
            }
        )
    platforms = list(dict.fromkeys(data.platforms or md.DEFAULT_PLATFORMS))
    unknown = [p for p in platforms if p not in md.PLATFORMS]
    if unknown:
        raise ValidationFailed(f"Platform tidak dikenal: {', '.join(unknown)}.")
    brief = {
        "title": title,
        "topic": writer.clean(data.topic, 300) or title,
        "angle": writer.clean(data.angle, 300),
        "facts": facts,
    }
    text = "\n".join([brief["title"], brief["topic"], brief["angle"], *(f["claim"] for f in facts)])
    if scan_text(text, settings.secret_values()):
        raise ValidationFailed("Brief tampak berisi rahasia (API key/token). Hapus dulu.")
    return {"brief": brief, "platforms": platforms}


# ---------------------------------------------------------------------------- tools status


def tools_status(settings: Settings) -> dict[str, Any]:
    tools = ffmpeg.find_tools(settings.ffmpeg_path)
    try:
        voice = tts.resolve(
            settings.tts_provider,
            voice=settings.tts_voice,
            piper_model=settings.tts_piper_model,
            piper_path=settings.tts_piper_path,
        )
        tts_info = {
            "provider": voice.provider,
            "label": voice.label,
            "mock": voice.mock,
            "detail": voice.detail,
        }
    except ffmpeg.MediaToolMissing as exc:
        tts_info = {
            "provider": settings.tts_provider,
            "label": "Tidak tersedia",
            "mock": False,
            "detail": str(exc),
        }
    videos = settings.storage_root / "videos"
    used = sum(p.stat().st_size for p in videos.rglob("*") if p.is_file()) if videos.exists() else 0
    return {
        "ffmpeg": {"available": tools is not None, "version": ffmpeg.version(tools) if tools else None},
        "tts": tts_info,
        "script_writer": {"name": writer.SCRIPT_WRITER, "mock": True},
        "metadata_writer": {"name": md.METADATA_WRITER, "mock": True},
        "search": {"provider": settings.search_provider, "mock": settings.search_provider == "mock"},
        "visuals": {"name": "Pillow (prosedural)", "mock": False},
        "render_preset": settings.render_preset,
        "storage_videos_bytes": used,
        "storage_videos_path": "storage/videos",
        "platforms": {k: v["label"] for k, v in md.PLATFORMS.items()},
    }


# ---------------------------------------------------------------------------- create / reproduce


def _production_stages(mission: Mission) -> list[dict[str, Any]]:
    by_key = {s.get("key"): s for s in mission.workflow or []}
    missing = [k for k in PRODUCTION_STAGES if k not in by_key]
    if missing:
        raise ValidationFailed(
            "Workflow misi ini bukan Content Factory (tahap hilang: "
            + ", ".join(missing)
            + "). Buat misi dari template Content Factory."
        )
    return [by_key[k] for k in PRODUCTION_STAGES]


def _pick_employees(db: Session, mission: Mission, stages: list[dict[str, Any]]) -> dict[str, AiEmployee]:
    employees = list(
        db.scalars(
            select(AiEmployee).where(AiEmployee.mission_id == mission.id, AiEmployee.status != "disabled")
        )
    )
    load = dict(
        db.execute(
            select(Task.assignee_id, func.count())
            .where(Task.mission_id == mission.id, Task.status.in_(("assigned", "in_progress", "waiting")))
            .group_by(Task.assignee_id)
        ).all()
    )
    picked: dict[str, AiEmployee] = {}
    missing: list[str] = []
    for stage in stages:
        roles = list(stage.get("roles") or [])
        candidates = [e for e in employees if e.template and e.template.key in roles]
        if not candidates:
            missing.append(f"{stage['key']} ({', '.join(roles) or 'tanpa peran'})")
            continue
        candidates.sort(key=lambda e: (roles.index(e.template.key), load.get(e.id, 0), e.code))  # type: ignore[union-attr]
        picked[stage["key"]] = candidates[0]
    if missing:
        raise ValidationFailed(
            "Belum ada AI Employee aktif untuk tahap: " + "; ".join(missing) + ". Rekrut di Employee Center."
        )
    return picked


def _create_version(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    mission: Mission,
    artifact: Artifact,
    version_no: int,
    *,
    revision_note: str = "",
    context: RequestContext | None = None,
) -> ArtifactVersion:
    storage.ensure_quota(settings, mission)
    stages = _production_stages(mission)
    team = _pick_employees(db, mission, stages)
    version = ArtifactVersion(
        id=uuid.uuid4(),
        artifact_id=artifact.id,
        version=version_no,
        status="producing",
        stage=PRODUCTION_STAGES[0],
        storage_dir=f"videos/{mission.slug}/{artifact.slug}/v{version_no}",
        revision_note=revision_note,
        created_by_label=actor.label[:128],
    )
    db.add(version)
    db.flush()
    for stage in stages:
        key = stage["key"]
        employee = team[key]
        task = create_task(
            db,
            settings,
            actor,
            mission,
            TaskInput(
                title=f"{STAGE_TITLES[key]} — {artifact.title}"[:200],
                description=(
                    f"Produksi video '{artifact.title}' v{version_no}, tahap {key}. "
                    f"Alat sungguhan dijalankan di langkah 'Jalankan alat produksi'. "
                    f"Brief: [[{artifact.brain_path.removesuffix('.md')}]]"
                    + (f"\nCatatan revisi Manager: {revision_note}" if revision_note else "")
                ),
                priority=2,
                risk_level=str(stage.get("risk_level") or "R1"),
                assignee_id=employee.id,
                stage=key,
            ),
            commit=False,
            write_note=False,
            context=context,
        )
        task.artifact_version_id = version.id
    return version


def create_production(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    mission: Mission,
    data: ProductionInput,
    *,
    start: bool = True,
    context: RequestContext | None = None,
) -> Artifact:
    require_human(actor, "missions:manage", "content.create", resource_type="artifact", context=context)
    if mission.status != "running":
        raise ConflictError(
            f"Misi berstatus '{mission.status}'. Produksi hanya bisa dimulai saat misi running."
        )
    clean = _validate(data, settings)
    base = slugify(clean["brief"]["title"], 60) or "video"
    slug, n = base, 2
    while db.scalar(select(Artifact.id).where(Artifact.mission_id == mission.id, Artifact.slug == slug)):
        slug, n = f"{base}-{n}", n + 1
    artifact = Artifact(
        id=uuid.uuid4(),
        mission_id=mission.id,
        kind="video",
        title=clean["brief"]["title"],
        slug=slug,
        topic=clean["brief"]["topic"],
        brief=clean["brief"],
        platforms=clean["platforms"],
        status="producing",
        current_version=1,
        brain_path=f"01-missions/{mission.slug}/content/{slug}.md",
        created_by_label=actor.label[:128],
    )
    db.add(artifact)
    db.flush()
    version = _create_version(db, settings, actor, mission, artifact, 1, context=context)
    db.commit()
    _write_brief_note(db, settings, actor, mission, artifact, context)
    audit(
        actor,
        "content.create",
        resource_type="artifact",
        resource_id=artifact.id,
        details={"mission": mission.slug, "slug": slug, "facts": len(clean["brief"]["facts"])},
        context=context,
    )
    emit(
        db,
        "content.created",
        f"Produksi video '{artifact.title}' v1 dibuat — {len(PRODUCTION_STAGES)} tahap untuk tim.",
        mission_id=mission.id,
        actor_label=actor.label,
        data={"artifact_id": str(artifact.id), "version_id": str(version.id)},
    )
    if start:
        _start_version(db, settings, mission, version, requested_by=actor.label)
    return artifact


def _start_version(
    db: Session, settings: Settings, mission: Mission, version: ArtifactVersion, *, requested_by: str
) -> None:
    from backend.app.services import orchestration

    orchestration.dispatch_mission(db, settings, mission, requested_by=requested_by, only_version=version.id)


def reproduce(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    artifact: Artifact,
    note: str,
    *,
    context: RequestContext | None = None,
) -> ArtifactVersion:
    """Produksi ulang (versi baru) — mis. setelah QC gagal atau Manager ingin revisi."""
    require_human(
        actor, "missions:manage", "content.reproduce", resource_type="artifact", resource_id=artifact.id
    )
    mission = db.get(Mission, artifact.mission_id)
    assert mission is not None
    if artifact.status == "archived":
        raise ConflictError("Konten sudah diarsipkan.")
    if mission.status != "running":
        raise ConflictError(f"Misi berstatus '{mission.status}'. Produksi ulang hanya saat misi running.")
    current = _version(db, artifact, artifact.current_version)
    if current.status == "producing":
        raise ConflictError("Versi saat ini masih diproduksi. Tunggu selesai atau batalkan dulu.")
    note = writer.clean(note, 1000)
    if scan_text(note, settings.secret_values()):
        raise ValidationFailed("Catatan tampak berisi rahasia.")
    from backend.app.services import publishing  # impor lokal: publishing mengimpor modul ini

    publishing.supersede_open(db, artifact, reason=f"Digantikan produksi ulang v{current.version + 1}.")
    if current.status in ("ready_for_review", "approved"):
        current.status = "superseded"
    if artifact.kind == "video":
        version = _create_version(
            db, settings, actor, mission, artifact, current.version + 1, revision_note=note, context=context
        )
    else:
        from backend.app.services import projects  # impor lokal: projects mengimpor modul ini

        version = projects.create_version(
            db, settings, actor, mission, artifact, current.version + 1, revision_note=note, context=context
        )
    artifact.current_version = version.version
    artifact.status = "producing"
    db.commit()
    audit(
        actor,
        "content.reproduce",
        resource_type="artifact",
        resource_id=artifact.id,
        details={"version": version.version, "note": note[:200]},
        context=context,
    )
    emit(
        db,
        "content.created",
        f"Produksi ulang '{artifact.title}' v{version.version}" + (f": {note[:120]}" if note else "."),
        mission_id=mission.id,
        actor_label=actor.label,
        data={"artifact_id": str(artifact.id), "version_id": str(version.id)},
    )
    _start_version(db, settings, mission, version, requested_by=actor.label)
    return version


def archive(
    db: Session, actor: PolicyActor, artifact: Artifact, *, context: RequestContext | None = None
) -> Artifact:
    require_human(
        actor, "missions:manage", "content.archive", resource_type="artifact", resource_id=artifact.id
    )
    open_tasks = list(
        db.scalars(
            select(Task)
            .join(ArtifactVersion, Task.artifact_version_id == ArtifactVersion.id)
            .where(
                ArtifactVersion.artifact_id == artifact.id,
                Task.status.not_in(("done", "cancelled", "failed")),
            )
        )
    )
    active = db.scalar(
        select(func.count())
        .select_from(TaskRun)
        .where(TaskRun.task_id.in_([t.id for t in open_tasks]), TaskRun.status.in_(ACTIVE_RUN_STATUSES))
    )
    if active:
        raise ConflictError("Masih ada tahap yang berjalan. Batalkan run-nya di Production Monitor dulu.")
    from backend.app.services import publishing  # impor lokal: publishing mengimpor modul ini

    publishing.supersede_open(db, artifact, reason="Konten diarsipkan.")
    for task in open_tasks:
        task.status = "cancelled"
    for version in artifact.versions:
        if version.status == "producing":
            version.status = "cancelled"
    artifact.status = "archived"
    artifact.archived_at = _now()
    db.commit()
    audit(actor, "content.archive", resource_type="artifact", resource_id=artifact.id, context=context)
    return artifact


def close_for_mission(db: Session, mission: Mission, *, reason: str) -> int:
    """Misi diarsipkan/diselesaikan → produksi yang belum selesai ditutup (tidak menggantung "producing").

    Tugas terbuka dibatalkan, versi `producing` menjadi `cancelled`. Video yang sudah jadi tidak diubah.
    Tidak melakukan commit — dipanggil di dalam transaksi perubahan status misi.
    """
    versions = list(
        db.scalars(
            select(ArtifactVersion)
            .join(Artifact, ArtifactVersion.artifact_id == Artifact.id)
            .where(Artifact.mission_id == mission.id, ArtifactVersion.status == "producing")
        )
    )
    for version in versions:
        for task in db.scalars(
            select(Task).where(
                Task.artifact_version_id == version.id, Task.status.not_in(("done", "cancelled", "failed"))
            )
        ):
            task.status = "cancelled"
            # Run yang belum/tidak sedang berjalan ikut ditutup; run `running` berhenti sendiri karena
            # misi tidak lagi `running` (StopRequested) dan tidak akan dilanjutkan.
            for run in db.scalars(
                select(TaskRun).where(
                    TaskRun.task_id == task.id, TaskRun.status.in_(("queued", "paused", "waiting_approval"))
                )
            ):
                run.status = "cancelled"
                run.last_error = reason
        version.status = "cancelled"
        version.last_error = reason
        artifact = version.artifact
        if artifact.status == "producing" and artifact.current_version == version.version:
            artifact.status = "cancelled"
    from backend.app.services import publishing  # impor lokal: publishing mengimpor modul ini

    for artifact in db.scalars(select(Artifact).where(Artifact.mission_id == mission.id)):
        publishing.supersede_open(db, artifact, reason=reason)
    return len(versions)


# ---------------------------------------------------------------------------- read


def get_artifact(db: Session, artifact_id: uuid.UUID) -> Artifact:
    artifact = db.get(Artifact, artifact_id)
    if artifact is None:
        raise NotFoundError("Konten tidak ditemukan.")
    return artifact


def _version(db: Session, artifact: Artifact, number: int) -> ArtifactVersion:
    version = db.scalar(
        select(ArtifactVersion).where(
            ArtifactVersion.artifact_id == artifact.id, ArtifactVersion.version == number
        )
    )
    if version is None:
        raise NotFoundError(f"Versi {number} tidak ditemukan.")
    return version


def list_artifacts(
    db: Session,
    *,
    mission_id: uuid.UUID | None = None,
    status: str | None = None,
    include_archived: bool = False,
    kinds: tuple[str, ...] | None = ("video",),
) -> list[Artifact]:
    query = select(Artifact).order_by(Artifact.created_at.desc())
    if kinds:
        query = query.where(Artifact.kind.in_(kinds))
    if mission_id:
        query = query.where(Artifact.mission_id == mission_id)
    if status:
        query = query.where(Artifact.status == status)
    elif not include_archived:
        query = query.where(Artifact.status != "archived")
    return list(db.scalars(query))


def assets_of(db: Session, version_id: uuid.UUID) -> list[MediaAsset]:
    return list(
        db.scalars(select(MediaAsset).where(MediaAsset.version_id == version_id).order_by(MediaAsset.path))
    )


def version_tasks(db: Session, version_id: uuid.UUID) -> list[Task]:
    from backend.app.services import projects  # impor lokal: projects mengimpor modul ini

    tasks = list(db.scalars(select(Task).where(Task.artifact_version_id == version_id)))
    kind = db.scalar(
        select(Artifact.kind)
        .join(ArtifactVersion, ArtifactVersion.artifact_id == Artifact.id)
        .where(ArtifactVersion.id == version_id)
    )
    keys = PRODUCTION_STAGES if kind in (None, "video") else projects.STAGES[kind]
    order = {k: i for i, k in enumerate(keys)}
    return sorted(tasks, key=lambda t: order.get(t.stage, 99))


# ---------------------------------------------------------------------------- storage helpers


def version_dir(settings: Settings, version: ArtifactVersion) -> Path:
    root = settings.storage_root.resolve()
    path = (root / version.storage_dir).resolve()
    if root not in path.parents:
        raise ValidationFailed("Path storage tidak sah.")
    path.mkdir(parents=True, exist_ok=True)
    return path


def asset_file(settings: Settings, asset: MediaAsset) -> Path:
    root = settings.storage_root.resolve()
    path = (root / asset.path).resolve()
    if root not in path.parents or not path.is_file():
        raise NotFoundError("File media tidak ditemukan di storage.")
    return path


_MIME = {
    ".mp4": "video/mp4",
    ".wav": "audio/wav",
    ".png": "image/png",
    ".srt": "text/plain",
    ".ass": "text/plain",
}


def _register(
    db: Session,
    settings: Settings,
    artifact: Artifact,
    version: ArtifactVersion,
    path: Path,
    kind: str,
    *,
    origin: str,
    license_: str,
    provider: str,
    is_mock: bool,
    employee: AiEmployee | None,
    meta: dict[str, Any] | None = None,
    duration: float | None = None,
) -> MediaAsset:
    rel = path.resolve().relative_to(settings.storage_root.resolve()).as_posix()
    asset = db.scalar(select(MediaAsset).where(MediaAsset.version_id == version.id, MediaAsset.path == rel))
    if asset is None:
        asset = MediaAsset(artifact_id=artifact.id, version_id=version.id, path=rel, kind=kind)
        db.add(asset)
    asset.kind = kind
    asset.sha256 = pipeline.sha256_file(path)
    asset.size_bytes = path.stat().st_size
    asset.mime = (
        _MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    )
    asset.origin, asset.license, asset.provider, asset.is_mock = origin, license_, provider, is_mock
    asset.producer_employee_id = employee.id if employee else None
    asset.meta = meta or {}
    asset.duration_seconds = duration
    return asset


# ---------------------------------------------------------------------------- produce (dipanggil runtime)


#: semua kunci tahap produksi (video + website/startup Phase 9)
def _all_stages() -> set[str]:
    from backend.app.services import projects  # impor lokal: projects mengimpor modul ini

    return set(PRODUCTION_STAGES).union(*projects.STAGES.values())


def is_production_task(task: Task) -> bool:
    return task.artifact_version_id is not None and task.stage in _all_stages()


def produce_step(db: Session, settings: Settings, task: Task, employee: AiEmployee) -> str:
    """Jalankan alat sungguhan untuk tahap `task.stage`. Idempoten: retry menimpa hasil tahap yang sama."""
    version = db.get(ArtifactVersion, task.artifact_version_id)
    if version is None:
        raise RuntimeError("Versi konten untuk tugas ini sudah tidak ada.")
    artifact = db.get(Artifact, version.artifact_id)
    mission = db.get(Mission, task.mission_id)
    assert artifact is not None and mission is not None
    if version.status != "producing":
        raise ffmpeg.MediaToolMissing(
            f"Versi v{version.version} berstatus '{version.status}' — tidak diproduksi lagi."
        )
    workdir = version_dir(settings, version)
    version.stage = task.stage
    db.flush()
    if artifact.kind == "video":
        handler = _HANDLERS[task.stage]
    else:
        from backend.app.services import projects  # impor lokal: projects mengimpor modul ini

        handler = projects.HANDLERS[artifact.kind][task.stage]
    summary = handler(db, settings, mission, artifact, version, workdir, employee)
    version.last_error = ""
    db.commit()
    return summary


def _research(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    hits = brain_index.keyword_search(db, artifact.topic, 5, brain_index.SearchFilters())
    brain_hits = [
        {"path": h.path, "title": h.title, "trust": h.trust} for h in hits if not h.path.startswith("_")
    ]
    sources, claims = writer.research(artifact.brief, brain_hits)
    db.execute(delete(FactClaim).where(FactClaim.version_id == version.id))
    db.execute(delete(ResearchSource).where(ResearchSource.version_id == version.id))
    for s in sources:
        db.add(
            ResearchSource(
                version_id=version.id,
                key=s["key"],
                title=s.get("title", "")[:300],
                url=s.get("url", "")[:600],
                kind=s.get("kind", ""),
                trust=s.get("trust", "unverified"),
                note_path=s.get("note_path", ""),
            )
        )
    for c in claims:
        db.add(
            FactClaim(
                version_id=version.id,
                key=c["key"],
                text=c["text"],
                source_key=c.get("source_key", ""),
                important=bool(c.get("important", True)),
            )
        )
    web = "Pencarian web: provider MOCK (belum ada hasil web)." if settings.search_provider == "mock" else ""
    return (
        f"Riset '{artifact.topic}': {len(claims)} klaim dari brief Manager, {len(brain_hits)} catatan Brain "
        f"terkait sebagai sumber pendukung. {web}"
    ).strip()


def _claims(db: Session, version: ArtifactVersion) -> list[FactClaim]:
    return list(
        db.scalars(select(FactClaim).where(FactClaim.version_id == version.id).order_by(FactClaim.key))
    )


def _sources(db: Session, version: ArtifactVersion) -> list[ResearchSource]:
    return list(
        db.scalars(
            select(ResearchSource).where(ResearchSource.version_id == version.id).order_by(ResearchSource.key)
        )
    )


def _claim_dicts(rows: list[FactClaim]) -> list[writer.Claim]:
    return [
        {
            "key": c.key,
            "text": c.text,
            "source_key": c.source_key,
            "important": c.important,
            "status": c.status,
            "confidence": c.confidence,
            "method": c.method,
        }
        for c in rows
    ]


def _source_dicts(rows: list[ResearchSource]) -> list[writer.Source]:
    return [
        {
            "key": s.key,
            "title": s.title,
            "url": s.url,
            "kind": s.kind,
            "trust": s.trust,
            "note_path": s.note_path,
        }
        for s in rows
    ]


def _fact_check(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    rows = _claims(db, version)
    checked = {
        c["key"]: c for c in writer.fact_check(_source_dicts(_sources(db, version)), _claim_dicts(rows))
    }
    for row in rows:
        c = checked[row.key]
        row.status, row.confidence = c["status"], float(c.get("confidence", 0))
        row.method, row.reason = c.get("method", ""), c.get("reason", "")
    ok = sum(1 for r in rows if r.status == "verified")
    bad_important = [r.key for r in rows if r.important and r.status != "verified"]
    note = (
        f" Fakta penting tanpa sumber: {', '.join(bad_important)} (akan hard-fail di QC)."
        if bad_important
        else ""
    )
    return f"Cek fakta: {ok}/{len(rows)} klaim terverifikasi (bersumber).{note}"


def _script(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    rows = _claims(db, version)
    script = writer.write_script(artifact.brief, _claim_dicts(rows))
    if version.revision_note:
        script["revision_note"] = version.revision_note
    used = set(script["claims_used"])
    for row in rows:
        row.used_in_script = row.key in used
    version.script = script
    path = workdir / "script.json"
    pipeline.write_json(path, script)
    _register(
        db,
        settings,
        artifact,
        version,
        path,
        "script",
        origin="generated",
        license_="owned-generated",
        provider=writer.SCRIPT_WRITER,
        is_mock=True,
        employee=employee,
    )
    return (
        f"Naskah MOCK (template) ditulis: {len(script['scenes'])} adegan, {script['word_count']} kata "
        f"(perkiraan {script['estimated_seconds']} dtk), {len(used)} klaim terverifikasi dipakai."
    )


def _voice(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    tools = ffmpeg.require_tools(settings.ffmpeg_path)
    voice = tts.resolve(
        settings.tts_provider,
        voice=settings.tts_voice,
        piper_model=settings.tts_piper_model,
        piper_path=settings.tts_piper_path,
    )
    result = pipeline.produce_voice(
        workdir, version.script, voice, tools, words_per_minute=settings.tts_words_per_minute
    )
    version.voice = result
    license_ = "owned-tts"
    _register(
        db,
        settings,
        artifact,
        version,
        workdir / "audio" / "voice.wav",
        "voice",
        origin="tts",
        license_=license_,
        provider=voice.provider,
        is_mock=voice.mock,
        employee=employee,
        duration=result["total_seconds"],
        meta={"label": voice.label},
    )
    for i, timing in enumerate(result["timings"], 1):
        _register(
            db,
            settings,
            artifact,
            version,
            workdir / "audio" / f"scene-{i:02d}.wav",
            "voice_scene",
            origin="tts",
            license_=license_,
            provider=voice.provider,
            is_mock=voice.mock,
            employee=employee,
            duration=timing["duration"],
        )
    budget.record_safely(
        db,
        kind="tts",
        provider="mock" if voice.mock else voice.provider,
        model=voice.label[:128],
        purpose="voice",
        mission_id=mission.id,
        employee_id=employee.id,
        artifact_version_id=version.id,
        units=float(result["total_seconds"]),
        unit_label="dtk audio",
    )
    mock = " — MOCK: nada sintetis, BUKAN ucapan" if voice.mock else ""
    scenes, total = len(result["timings"]), result["total_seconds"]
    return f"Voice over {voice.label}{mock}: {scenes} adegan, total {total:.1f} dtk."


def _visual(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    paths = pipeline.produce_visuals(workdir, version.script, seed=mission.slug, footer=mission.name)
    for path in paths:
        kind = "thumbnail" if path.name == "thumbnail.png" else "visual"
        _register(
            db,
            settings,
            artifact,
            version,
            path,
            kind,
            origin="procedural",
            license_="owned-procedural",
            provider="pillow",
            is_mock=False,
            employee=employee,
        )
    return f"Visual prosedural orisinal dibuat: {len(paths) - 1} kartu adegan 1080×1920 + thumbnail."


def _subtitle(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    if not version.voice.get("timings"):
        raise RuntimeError("Timing voice over belum ada — tahap voice harus selesai dulu.")
    result = pipeline.produce_subtitles(workdir, version.script, version.voice["timings"])
    for name, kind in (("subtitles.srt", "subtitle_srt"), ("subtitles.ass", "subtitle_ass")):
        _register(
            db,
            settings,
            artifact,
            version,
            workdir / "subtitles" / name,
            kind,
            origin="generated",
            license_="owned-generated",
            provider="aicos",
            is_mock=False,
            employee=employee,
        )
    return f"Subtitle dibuat dari narasi + timing audio nyata: {result['cue_count']} baris (SRT & ASS)."


def _edit(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    tools = ffmpeg.require_tools(settings.ffmpeg_path)
    started = time.monotonic()
    probe = pipeline.render(
        workdir, version.script, version.voice["timings"], tools, preset=settings.render_preset
    )
    elapsed = time.monotonic() - started
    video = workdir / "video.mp4"
    asset = _register(
        db,
        settings,
        artifact,
        version,
        video,
        "video",
        origin="generated",
        license_="owned-generated",
        provider="ffmpeg",
        is_mock=bool(version.voice.get("mock")),
        employee=employee,
        duration=probe["duration"],
        meta=probe,
    )
    _register(
        db,
        settings,
        artifact,
        version,
        workdir / "preview.mp4",
        "preview",
        origin="generated",
        license_="owned-generated",
        provider="ffmpeg",
        is_mock=bool(version.voice.get("mock")),
        employee=employee,
        duration=probe["duration"],
    )
    budget.record_safely(
        db,
        kind="render",
        provider="ffmpeg",
        model=settings.render_preset,
        purpose="render",
        mission_id=mission.id,
        employee_id=employee.id,
        artifact_version_id=version.id,
        units=elapsed,
        unit_label="dtk render",
    )
    version.video_sha256 = asset.sha256
    version.duration_seconds = probe["duration"]
    version.width, version.height, version.size_bytes = probe["width"], probe["height"], probe["size_bytes"]
    return (
        f"Render FFmpeg selesai dalam {elapsed:.0f} dtk: {probe['width']}×{probe['height']} "
        f"{probe['video_codec']}/{probe['audio_codec']} {probe['fps']:.0f} fps, {probe['duration']:.1f} dtk, "
        f"{probe['size_bytes'] / 1_000_000:.1f} MB. SHA-256 {asset.sha256[:12]}…"
    )


def _qc(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    tools = ffmpeg.require_tools(settings.ffmpeg_path)
    current = pipeline.sha256_file(workdir / "video.mp4")
    if current != version.video_sha256:
        raise RuntimeError("Hash video tidak cocok dengan hasil render — file berubah di luar pipeline.")
    measured = pipeline.measure(workdir, version.script, tools)
    measured["audio"].update(provider=version.voice.get("label"), mock=bool(version.voice.get("mock")))
    measured["visual"]["procedural"] = True
    assets = assets_of(db, version.id)
    rows = _claims(db, version)
    result = qc_engine.evaluate(
        {
            **measured,
            "script": version.script,
            "facts": {"claims": _claim_dicts(rows), "used_keys": version.script.get("claims_used", [])},
            "assets": [{"kind": a.kind, "license": a.license} for a in assets],
        }
    )
    db.execute(delete(QualityCheck).where(QualityCheck.version_id == version.id))
    db.add(
        QualityCheck(
            version_id=version.id,
            total=result["total"],
            passed=result["passed"],
            hard_fail=result["hard_fail"],
            scores=result["scores"],
            hard_fails=result["hard_fails"],
            findings=result["findings"],
            measurements=measured,
            checked_by_label=f"{employee.name} ({employee.code})",
        )
    )
    version.qc_score, version.qc_passed = result["total"], result["passed"]
    if not result["passed"]:
        reason = "; ".join(result["hard_fails"]) or f"skor {result['total']} < {qc_engine.PASS_SCORE}"
        version.status = "qc_failed"
        version.last_error = f"QC gagal: {reason}"[:2000]
        version.completed_at = _now()
        artifact.status = "qc_failed"
        for task in version_tasks(db, version.id):
            if task.stage != "qc" and task.status in ("todo", "assigned"):
                task.status = "cancelled"
        db.flush()
        emit(
            db,
            "content.qc_failed",
            f"QC '{artifact.title}' v{version.version} GAGAL ({result['total']}): {reason[:200]}. "
            "Tidak masuk antrean review.",
            level="error",
            mission_id=mission.id,
            employee_id=employee.id,
            actor_label=f"{employee.name} ({employee.code})",
            data={
                "artifact_id": str(artifact.id),
                "score": result["total"],
                "hard_fails": result["hard_fails"],
            },
        )
        _append_content_note(
            db, settings, employee, mission, artifact, _result_section(version, result, "GAGAL")
        )
        return (
            f"QC GAGAL — skor {result['total']}/100. {reason}. "
            "Tahap sisa dibatalkan; konten tidak masuk review."
        )
    return f"QC lulus — skor {result['total']}/100 (ambang {qc_engine.PASS_SCORE}), tanpa hard-fail."


def _metadata(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    if not version.qc_passed:
        raise ffmpeg.MediaToolMissing("QC belum lulus — metadata tidak dibuat.")
    result = md.build_metadata(
        version.script, _source_dicts(_sources(db, version)), platforms=artifact.platforms
    )
    problems = md.validate_metadata(result["platforms"])
    if problems:
        raise RuntimeError("Metadata tidak valid: " + "; ".join(problems))
    version.platform_metadata = result
    version.metadata_hash = result["hash"]
    path = workdir / "metadata.json"
    pipeline.write_json(path, result)
    _register(
        db,
        settings,
        artifact,
        version,
        path,
        "metadata",
        origin="generated",
        license_="owned-generated",
        provider=md.METADATA_WRITER,
        is_mock=True,
        employee=employee,
    )
    version.status = "ready_for_review"
    version.completed_at = _now()
    artifact.status = "ready_for_review"
    db.flush()
    from backend.app.services import publishing  # impor lokal: publishing mengimpor modul ini

    publishing.open_review(db, version, artifact, actor_label=f"{employee.name} ({employee.code})")
    check = db.scalar(select(QualityCheck).where(QualityCheck.version_id == version.id))
    emit(
        db,
        "content.ready",
        f"Video '{artifact.title}' v{version.version} siap direview Manager (QC {version.qc_score}). "
        "Lihat di Content & Asset Library.",
        mission_id=mission.id,
        employee_id=employee.id,
        actor_label=f"{employee.name} ({employee.code})",
        data={"artifact_id": str(artifact.id), "version_id": str(version.id), "score": version.qc_score},
    )
    _append_content_note(
        db,
        settings,
        employee,
        mission,
        artifact,
        _result_section(
            version, {"total": version.qc_score, "findings": check.findings if check else []}, "LULUS"
        ),
    )
    return (
        f"Metadata MOCK untuk {len(result['platforms'])} platform dibuat (hash {result['hash'][:12]}…). "
        "Video SIAP DIREVIEW Manager — upload tetap menunggu approval di Approval Center."
    )


_HANDLERS = {
    "research": _research,
    "fact-check": _fact_check,
    "script": _script,
    "voice": _voice,
    "visual": _visual,
    "subtitle": _subtitle,
    "edit": _edit,
    "qc": _qc,
    "metadata": _metadata,
}


# ---------------------------------------------------------------------------- failure hooks (runtime)


def on_task_failed(db: Session, task: Task, message: str) -> None:
    if not is_production_task(task):
        return
    version = db.get(ArtifactVersion, task.artifact_version_id)
    if version is None or version.status != "producing":
        return
    version.status = "failed"
    version.last_error = f"Tahap {task.stage} gagal: {message}"[:2000]
    artifact = db.get(Artifact, version.artifact_id)
    if artifact is not None and artifact.current_version == version.version:
        artifact.status = "failed"


def on_task_retried(db: Session, task: Task) -> None:
    """Manager Retry run yang gagal → versi kembali diproduksi."""
    if not is_production_task(task):
        return
    version = db.get(ArtifactVersion, task.artifact_version_id)
    if version is None or version.status != "failed":
        return
    version.status = "producing"
    artifact = db.get(Artifact, version.artifact_id)
    if artifact is not None and artifact.current_version == version.version:
        artifact.status = "producing"


# ---------------------------------------------------------------------------- Brain


def _brief_note(mission: Mission, artifact: Artifact) -> str:
    facts = "\n".join(
        f"- {f['claim']}"
        + (f" — sumber: {f['source_url']}" if f.get("source_url") else " — **tanpa sumber**")
        for f in artifact.brief.get("facts", [])
    )
    return f"""---
type: content
mission: {mission.slug}
tags: [content, video]
---

# {artifact.title}

- Misi: [[01-missions/{mission.slug}/mission|{mission.name}]]
- Topik: {artifact.topic}
- Sudut cerita: {artifact.brief.get("angle") or "-"}
- Platform: {", ".join(artifact.platforms)}
- File: `storage/{"/".join(("videos", mission.slug, artifact.slug))}/v<N>/`

## Klaim fakta dari Manager

{facts or "- (tidak ada)"}

## Hasil produksi

_Ditambahkan otomatis oleh AI Employee setelah QC._
"""


def _write_brief_note(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    mission: Mission,
    artifact: Artifact,
    context: RequestContext | None,
) -> None:
    try:
        BrainService(settings).write_note(
            db,
            BrainActor(kind="human", label=actor.label, user_id=actor.user_id),
            artifact.brain_path,
            _brief_note(mission, artifact),
            base_hash=None,
            message=f"konten {artifact.slug}",
            context=context,
        )
    except BrainConflict:
        pass
    except Exception:  # noqa: BLE001 — catatan Brain tidak boleh membatalkan produksi
        log.exception("Catatan Brain konten gagal ditulis")


def _result_section(version: ArtifactVersion, result: dict[str, Any], verdict: str) -> str:
    findings = (
        "\n".join(f"  - [{f['severity']}] {f['message']}" for f in result.get("findings", [])) or "  - -"
    )
    return (
        f"### v{version.version} — QC {verdict} ({result.get('total')})\n\n"
        f"- Durasi: {version.duration_seconds or 0:.1f} dtk · {version.width}×{version.height}\n"
        f"- SHA-256 video: `{version.video_sha256}`\n"
        f"- Folder: `storage/{version.storage_dir}/`\n"
        f"- Suara: {version.voice.get('label', '-')}\n"
        f"- Temuan:\n{findings}\n"
    )


def _append_content_note(
    db: Session, settings: Settings, employee: AiEmployee, mission: Mission, artifact: Artifact, section: str
) -> None:
    brain = BrainService(settings)
    actor = BrainActor(kind="agent", label=employee.code)
    for _ in range(3):
        try:
            try:
                doc = brain.read_note(db, artifact.brain_path)
                content, base = doc.content, doc.content_hash
            except BrainNotFound:
                content, base = _brief_note(mission, artifact), None
            brain.write_note(
                db,
                actor,
                artifact.brain_path,
                content.rstrip("\n") + "\n\n" + section.strip() + "\n",
                base_hash=base,
                message=f"hasil konten {artifact.slug}",
            )
            return
        except BrainConflict:
            continue
        except Exception:  # noqa: BLE001
            log.exception("Catatan hasil konten gagal ditulis")
            return


# ---------------------------------------------------------------------------- signed media URL


def _media_key(settings: Settings) -> bytes:
    return hashlib.sha256(b"aicos-media:" + settings.jwt_secret.get_secret_value().encode()).digest()


def sign_media(settings: Settings, asset_id: uuid.UUID, *, now: float | None = None) -> tuple[str, int]:
    """Tanda tangan HMAC per file, berumur pendek — BUKAN token sesi (token sesi tidak pernah di URL)."""
    expires = int((now or time.time()) + settings.media_url_ttl_seconds)
    mac = hmac.new(_media_key(settings), f"{asset_id}:{expires}".encode(), hashlib.sha256).digest()
    return f"{expires}.{base64.urlsafe_b64encode(mac).decode().rstrip('=')}", expires


def verify_media(settings: Settings, asset_id: uuid.UUID, signature: str) -> bool:
    try:
        expires_raw, mac_raw = signature.split(".", 1)
        expires = int(expires_raw)
    except ValueError:
        return False
    if expires < time.time():
        return False
    expected = hmac.new(_media_key(settings), f"{asset_id}:{expires}".encode(), hashlib.sha256).digest()
    given = base64.urlsafe_b64decode(mac_raw + "=" * (-len(mac_raw) % 4))
    return hmac.compare_digest(expected, given)
