"""Website + Growth & Startup Builder (Phase 9): produksi oleh AI Employee lewat runtime Phase 6.

Satu produksi = satu `artifact_versions` (artefak `website` / `startup`). Tahap = `Task` biasa terikat versi;
langkah `produce` runtime memanggil `content.produce_step()` yang meneruskan ke `HANDLERS` di sini.

Website  : research → fact-check → plan → write → build → qa → promo
Startup  : market → fact-check → validate → business-plan → prd → mvp → landing → test → pitch

* File: `storage/websites|startups/<misi>/<proyek>/v<N>/` — `site/` (HTML), `site.zip` (bundle deterministik
  yang SHA-256-nya diikat approval), `documents/`, `mvp/` (repository git lokal), `mvp.zip`.
* QA gagal / hard-fail → `qc_failed`, tidak masuk review. Lulus + posting promosi → `ready_for_review`.
* Deploy publik & posting media sosial = R3: hanya lewat Approval Center + job publishing (Phase 8).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ai_engine.content import writer as content_writer
from ai_engine.web import audit as web_audit
from ai_engine.web import builder, bundle, mvp, promo, startup
from ai_engine.web import writer as web_writer
from backend.app.core.config import Settings
from backend.app.models import (
    AiEmployee,
    Artifact,
    ArtifactVersion,
    FactClaim,
    HostedSite,
    Mission,
    QualityCheck,
    ResearchSource,
    Task,
)
from backend.app.realtime.events import emit
from backend.app.services import content, storage
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.brain import index as brain_index
from backend.app.services.brain.service import BrainActor, BrainConflict, BrainNotFound, BrainService
from backend.app.services.errors import ConflictError, NotFoundError, ValidationFailed
from backend.app.services.missions import slugify
from backend.app.services.policy import PolicyActor
from backend.app.services.tasks import TaskInput, create_task
from brain_engine.security.secret_scanner import scan_text
from integrations.media import ffmpeg, pipeline
from integrations.web import og, repo

log = logging.getLogger(__name__)

KINDS = ("website", "startup")
TEMPLATE_OF = {"website": "website-growth", "startup": "startup-builder"}
STAGES: dict[str, tuple[str, ...]] = {
    "website": ("research", "fact-check", "plan", "write", "build", "qa", "promo"),
    "startup": (
        "market",
        "fact-check",
        "validate",
        "business-plan",
        "prd",
        "mvp",
        "landing",
        "test",
        "pitch",
    ),
}
STAGE_TITLES = {
    "research": "Riset topik & fakta artikel",
    "market": "Riset pasar",
    "fact-check": "Cek fakta",
    "plan": "Arsitektur situs & SEO",
    "write": "Tulis artikel",
    "build": "Bangun website statis",
    "qa": "QA: SEO, teknis, aksesibilitas",
    "promo": "Posting promosi per platform",
    "validate": "Validasi ide",
    "business-plan": "Business plan (Lean Canvas)",
    "prd": "PRD & user stories",
    "mvp": "Kode MVP + repository git",
    "landing": "Landing page",
    "test": "QA: test MVP + audit landing page",
    "pitch": "Pitch & posting peluncuran",
}
DEFAULT_PLATFORMS = {"website": ["website", "x", "linkedin"], "startup": ["website", "x", "linkedin"]}
MAX_FEATURES = startup.MAX_FEATURES
MAX_FACTS = 12
STORAGE_DIR = {"website": "websites", "startup": "startups"}
SITE_DIR = "site"
SITE_BUNDLE = "site.zip"
MVP_DIR = "mvp"
MVP_BUNDLE = "mvp.zip"
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-zA-Z]{2,}$")
_URL = re.compile(r"^https?://", re.IGNORECASE)


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------- input


@dataclass
class FactIn:
    claim: str
    source_url: str = ""
    source_title: str = ""
    important: bool = True


@dataclass
class ArticleIn:
    title: str
    summary: str = ""
    facts: list[FactIn] = field(default_factory=list)


@dataclass
class FeatureIn:
    title: str
    description: str = ""


@dataclass
class ProjectInput:
    kind: str
    name: str
    tagline: str = ""
    description: str = ""
    topic: str = ""
    base_url: str = ""
    contact_email: str = ""
    articles: list[ArticleIn] = field(default_factory=list)
    problem: str = ""
    solution: str = ""
    audience: str = ""
    differentiation: str = ""
    revenue_model: str = ""
    features: list[FeatureIn] = field(default_factory=list)
    facts: list[FactIn] = field(default_factory=list)
    platforms: list[str] = field(default_factory=list)


def _clean_facts(facts: list[FactIn], where: str) -> list[dict[str, Any]]:
    out = []
    for i, fact in enumerate(facts, 1):
        claim = content_writer.clean(fact.claim, 400)
        if not claim:
            continue
        url = content_writer.clean(fact.source_url, 500)
        if url and not _URL.match(url):
            raise ValidationFailed(f"Sumber fakta {i} {where} harus URL http/https (atau dikosongkan).")
        out.append(
            {
                "claim": claim,
                "source_url": url,
                "source_title": content_writer.clean(fact.source_title, 200),
                "important": bool(fact.important),
            }
        )
    return out


def validate_input(data: ProjectInput, settings: Settings) -> dict[str, Any]:
    if data.kind not in KINDS:
        raise ValidationFailed("Jenis proyek harus 'website' atau 'startup'.")
    c = content_writer.clean
    name = c(data.name, 80)
    if len(name) < 3:
        raise ValidationFailed("Nama minimal 3 karakter.")
    base_url = c(data.base_url, 200).rstrip("/")
    if base_url and not re.match(r"^https://[a-z0-9.-]+\.[a-z]{2,}(/[\w./-]*)?$", base_url, re.IGNORECASE):
        raise ValidationFailed("Alamat situs harus https://domain (atau dikosongkan).")
    email = c(data.contact_email, 254)
    if email and not _EMAIL.match(email):
        raise ValidationFailed("Email kontak tidak valid.")
    brief: dict[str, Any] = {
        "kind": data.kind,
        "name": name,
        "tagline": c(data.tagline, 160),
        "description": c(data.description, 300),
        "topic": c(data.topic, 200) or name,
        "language": "id",
        "base_url": base_url,
        "contact_email": email,
    }
    if data.kind == "website":
        if not data.articles:
            raise ValidationFailed("Isi minimal satu artikel (judul + fakta bersumber).")
        if len(data.articles) > web_writer.MAX_ARTICLES:
            raise ValidationFailed(f"Maksimal {web_writer.MAX_ARTICLES} artikel per produksi.")
        articles = []
        for i, art in enumerate(data.articles, 1):
            title = c(art.title, 120)
            if len(title) < 3:
                raise ValidationFailed(f"Judul artikel {i} minimal 3 karakter.")
            if len(art.facts) > web_writer.MAX_FACTS_PER_ARTICLE:
                raise ValidationFailed(f"Artikel {i}: maksimal {web_writer.MAX_FACTS_PER_ARTICLE} fakta.")
            articles.append(
                {
                    "title": title,
                    "summary": c(art.summary, 300),
                    "facts": _clean_facts(art.facts, f"artikel {i}"),
                }
            )
        brief["articles"] = articles
    else:
        for key, label in (("problem", "Masalah"), ("solution", "Solusi"), ("audience", "Target pengguna")):
            if len(c(getattr(data, key), 400)) < 3:
                raise ValidationFailed(f"{label} wajib diisi.")
        features = [
            {"title": c(f.title, 80), "description": c(f.description, 240) or c(f.title, 80)}
            for f in data.features
            if c(f.title, 80)
        ]
        if not features:
            raise ValidationFailed("Isi minimal satu fitur MVP.")
        if len(features) > MAX_FEATURES:
            raise ValidationFailed(f"Maksimal {MAX_FEATURES} fitur MVP.")
        if len(data.facts) > MAX_FACTS:
            raise ValidationFailed(f"Maksimal {MAX_FACTS} fakta pasar.")
        brief.update(
            problem=c(data.problem, 400),
            solution=c(data.solution, 400),
            audience=c(data.audience, 160),
            differentiation=c(data.differentiation, 300),
            revenue_model=c(data.revenue_model, 300),
            features=features,
            facts=_clean_facts(data.facts, "pasar"),
        )
    platforms = list(dict.fromkeys(data.platforms or DEFAULT_PLATFORMS[data.kind]))
    unknown = [p for p in platforms if p not in promo.PLATFORMS]
    if unknown:
        raise ValidationFailed(f"Platform tidak dikenal: {', '.join(unknown)}.")
    if "website" not in platforms:
        platforms.insert(0, "website")
    blob = json.dumps(brief, ensure_ascii=False)
    if scan_text(blob, settings.secret_values()):
        raise ValidationFailed("Brief tampak berisi rahasia (API key/token). Hapus dulu.")
    return {"brief": brief, "platforms": platforms}


# ---------------------------------------------------------------------------- tools status


def _which_node() -> str | None:
    return shutil.which("node")


def tools_status(settings: Settings) -> dict[str, Any]:
    node = _which_node()
    node_version = ""
    if node:
        try:
            node_version = subprocess.run(
                [node, "--version"], capture_output=True, text=True, timeout=10
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            node_version = ""
    root = settings.storage_root
    used = sum(
        p.stat().st_size
        for d in STORAGE_DIR.values()
        if (root / d).exists()
        for p in (root / d).rglob("*")
        if p.is_file()
    )
    return {
        "site_builder": {"name": builder.BUILDER, "mock": False},
        "article_writer": {"name": web_writer.ARTICLE_WRITER, "mock": True},
        "startup_writer": {"name": startup.DOC_WRITER, "mock": True},
        "mvp_generator": {"name": mvp.MVP_GENERATOR, "mock": True},
        "promo_writer": {"name": promo.PROMO_WRITER, "mock": True},
        "git": {"available": repo.git_path() is not None},
        "node": {"available": node is not None, "version": node_version},
        "netlify": {"configured": bool(settings.netlify_auth_token.get_secret_value())},
        "search": {"provider": settings.search_provider, "mock": settings.search_provider == "mock"},
        "storage_bytes": used,
        "platforms": {k: v["label"] for k, v in promo.PLATFORMS.items()},
    }


# ---------------------------------------------------------------------------- create / version


def _stages(mission: Mission, kind: str) -> list[dict[str, Any]]:
    by_key = {s.get("key"): s for s in mission.workflow or []}
    missing = [k for k in STAGES[kind] if k not in by_key]
    if missing:
        name = "Website + Growth" if kind == "website" else "Startup Builder"
        raise ValidationFailed(
            f"Workflow misi ini bukan {name} versi Phase 9 (tahap hilang: {', '.join(missing)}). "
            f"Buat misi baru dari template {name}."
        )
    return [by_key[k] for k in STAGES[kind]]


def create_version(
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
    stages = _stages(mission, artifact.kind)
    team = content._pick_employees(db, mission, stages)  # noqa: SLF001 — pemilihan tim bersama
    version = ArtifactVersion(
        id=uuid.uuid4(),
        artifact_id=artifact.id,
        version=version_no,
        status="producing",
        stage=STAGES[artifact.kind][0],
        storage_dir=f"{STORAGE_DIR[artifact.kind]}/{mission.slug}/{artifact.slug}/v{version_no}",
        revision_note=revision_note,
        created_by_label=actor.label[:128],
    )
    db.add(version)
    db.flush()
    label = "website" if artifact.kind == "website" else "startup"
    for stage in stages:
        key = stage["key"]
        task = create_task(
            db,
            settings,
            actor,
            mission,
            TaskInput(
                title=f"{STAGE_TITLES[key]} — {artifact.title}"[:200],
                description=(
                    f"Produksi {label} '{artifact.title}' v{version_no}, tahap {key}. "
                    "Alat sungguhan dijalankan di langkah 'Jalankan alat produksi'. "
                    f"Brief: [[{artifact.brain_path.removesuffix('.md')}]]"
                    + (f"\nCatatan revisi Manager: {revision_note}" if revision_note else "")
                ),
                priority=2,
                risk_level=str(stage.get("risk_level") or "R1"),
                assignee_id=team[key].id,
                stage=key,
            ),
            commit=False,
            write_note=False,
            context=context,
        )
        task.artifact_version_id = version.id
    return version


def create_project(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    mission: Mission,
    data: ProjectInput,
    *,
    start: bool = True,
    context: RequestContext | None = None,
) -> Artifact:
    require_human(actor, "missions:manage", "project.create", resource_type="artifact", context=context)
    if mission.status != "running":
        raise ConflictError(
            f"Misi berstatus '{mission.status}'. Produksi hanya bisa dimulai saat misi running."
        )
    clean = validate_input(data, settings)
    brief = clean["brief"]
    kind = brief["kind"]
    base = slugify(brief["name"], 60) or kind
    slug, n = base, 2
    while db.scalar(select(Artifact.id).where(Artifact.mission_id == mission.id, Artifact.slug == slug)):
        slug, n = f"{base}-{n}", n + 1
    folder = "websites" if kind == "website" else "startups"
    artifact = Artifact(
        id=uuid.uuid4(),
        mission_id=mission.id,
        kind=kind,
        title=brief["name"],
        slug=slug,
        topic=brief["topic"],
        brief=brief,
        platforms=clean["platforms"],
        status="producing",
        current_version=1,
        brain_path=f"01-missions/{mission.slug}/{folder}/{slug}.md",
        created_by_label=actor.label[:128],
    )
    db.add(artifact)
    db.flush()
    version = create_version(db, settings, actor, mission, artifact, 1, context=context)
    db.commit()
    _write_brief_note(db, settings, actor, mission, artifact, context)
    audit(
        actor,
        "project.create",
        resource_type="artifact",
        resource_id=artifact.id,
        details={"mission": mission.slug, "slug": slug, "kind": kind},
        context=context,
    )
    emit(
        db,
        "content.created",
        f"Produksi {kind} '{artifact.title}' v1 dibuat — {len(STAGES[kind])} tahap untuk tim.",
        mission_id=mission.id,
        actor_label=actor.label,
        data={"artifact_id": str(artifact.id), "version_id": str(version.id)},
    )
    if start:
        content._start_version(db, settings, mission, version, requested_by=actor.label)  # noqa: SLF001
    return artifact


# ---------------------------------------------------------------------------- helpers


def _write_file(workdir: Path, rel: str, data: bytes) -> Path:
    path = (workdir / rel).resolve()
    if workdir.resolve() not in path.parents:
        raise ValidationFailed(f"Path tidak aman: {rel}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return path


def _reg(
    db: Session,
    settings: Settings,
    artifact: Artifact,
    version: ArtifactVersion,
    path: Path,
    kind: str,
    employee: AiEmployee | None,
    *,
    provider: str,
    mock: bool,
    origin: str = "generated",
    license_: str = "owned-generated",
    meta: dict[str, Any] | None = None,
) -> Any:
    return content._register(  # noqa: SLF001 — registrasi aset bersama Content Factory
        db,
        settings,
        artifact,
        version,
        path,
        kind,
        origin=origin,
        license_=license_,
        provider=provider,
        is_mock=mock,
        employee=employee,
        meta=meta,
    )


def _claims_full(db: Session, version: ArtifactVersion) -> list[dict[str, Any]]:
    mapping = (version.script or {}).get("claim_articles", {})
    rows = content._claims(db, version)  # noqa: SLF001
    out = []
    for c in content._claim_dicts(rows):  # noqa: SLF001
        d = dict(c)
        d["article"] = mapping.get(d["key"], -1)
        reason = next((r.reason for r in rows if r.key == d["key"]), "")
        d["reason"] = reason
        out.append(d)
    return out


def _sources(db: Session, version: ArtifactVersion) -> list[dict[str, Any]]:
    return [dict(s) for s in content._source_dicts(content._sources(db, version))]  # noqa: SLF001


def _update_script(version: ArtifactVersion, **values: Any) -> None:
    data = dict(version.script or {})
    data.update(values)
    version.script = data


def _site_meta(artifact: Artifact, version: ArtifactVersion) -> dict[str, Any]:
    brief = dict(artifact.brief)
    brief["built_on"] = (version.created_at or _now()).date().isoformat()
    return brief


def _doc(
    db: Session,
    settings: Settings,
    artifact: Artifact,
    version: ArtifactVersion,
    workdir: Path,
    employee: AiEmployee,
    name: str,
    text: str,
    title: str,
) -> None:
    path = _write_file(workdir, f"documents/{name}", text.encode("utf-8"))
    _reg(
        db,
        settings,
        artifact,
        version,
        path,
        "document",
        employee,
        provider=startup.DOC_WRITER,
        mock=True,
        meta={"title": title},
    )
    docs = list((version.script or {}).get("documents", []))
    docs = [d for d in docs if d["name"] != name] + [{"name": name, "title": title}]
    _update_script(version, documents=docs)


# ---------------------------------------------------------------------------- stage handlers (shared)


def _research(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    hits = brain_index.keyword_search(db, artifact.topic, 5, brain_index.SearchFilters())
    brain_hits = [
        {"path": h.path, "title": h.title, "trust": h.trust} for h in hits if not h.path.startswith("_")
    ]
    sources, claims = web_writer.research(artifact.brief, brain_hits)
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
    _update_script(version, claim_articles={c["key"]: c.get("article", -1) for c in claims})  # type: ignore[union-attr]
    web = " Pencarian web: provider MOCK (belum ada hasil web)." if settings.search_provider == "mock" else ""
    return (
        f"Riset '{artifact.topic}': {len(claims)} klaim dari brief Manager, {len(brain_hits)} catatan Brain "
        f"terkait sebagai sumber pendukung.{web}"
    )


def _fact_check(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    summary = content._fact_check(db, settings, mission, artifact, version, workdir, employee)  # noqa: SLF001
    db.flush()
    if artifact.kind == "startup":
        text = startup.market_research(artifact.brief, _claims_full(db, version), _sources(db, version))
        _doc(db, settings, artifact, version, workdir, employee, "riset-pasar.md", text, "Riset pasar")
        summary += " Dokumen riset pasar ditulis."
    return summary


# ---------------------------------------------------------------------------- website handlers


def _plan(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    plan = web_writer.plan_site(artifact.brief)
    _update_script(version, plan=plan)
    return (
        f"Arsitektur situs: {len(plan['pages'])} halaman inti + {len(plan['articles'])} artikel "
        f"(slug unik: {', '.join(a['slug'] for a in plan['articles'][:5])}"
        f"{'…' if len(plan['articles']) > 5 else ''})."
    )


def _write(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    plan = (version.script or {}).get("plan")
    if not plan:
        raise RuntimeError("Rencana situs belum ada — tahap plan harus selesai dulu.")
    claims, sources = _claims_full(db, version), _sources(db, version)
    brief_articles = artifact.brief.get("articles", [])
    articles = [
        web_writer.write_article(artifact.brief, brief_articles[p["index"]], p, claims, sources)
        for p in plan["articles"]
    ]
    used = {k for a in articles for k in a.get("claim_keys", [])}
    for row in content._claims(db, version):  # noqa: SLF001
        row.used_in_script = row.key in used
    _update_script(version, articles=articles)
    path = _write_file(workdir, "articles.json", json.dumps(articles, ensure_ascii=False, indent=2).encode())
    _reg(
        db,
        settings,
        artifact,
        version,
        path,
        "document",
        employee,
        provider=web_writer.ARTICLE_WRITER,
        mock=True,
        meta={"title": "Artikel (JSON)"},
    )
    written = [a for a in articles if a.get("written")]
    skipped = [a["title"] for a in articles if not a.get("written")]
    note = f" Tidak ditulis (tanpa fakta terverifikasi): {', '.join(skipped)}." if skipped else ""
    words = sum(a.get("word_count", 0) for a in written)
    return (
        f"Artikel MOCK (template) ditulis: {len(written)}/{len(articles)} artikel, {words} kata, "
        f"hanya dari fakta bersumber.{note}"
    )


def _build_site(
    db: Session,
    settings: Settings,
    artifact: Artifact,
    version: ArtifactVersion,
    workdir: Path,
    employee: AiEmployee,
    articles: list[dict[str, Any]],
    facts: list[dict[str, str]] | None,
) -> dict[str, Any]:
    site = _site_meta(artifact, version)
    files = builder.build_site(site, articles, facts=facts)
    for item in builder.og_images(site, articles):
        files[item["path"]] = og.render(item["title"], item["subtitle"], seed=artifact.slug)
    site_root = workdir / SITE_DIR
    if site_root.exists():
        shutil.rmtree(site_root)
    for rel, data in files.items():
        _write_file(site_root, bundle.safe_path(rel), data)
    zip_bytes = bundle.make_zip(files)
    zip_path = _write_file(workdir, SITE_BUNDLE, zip_bytes)
    manifest = bundle.manifest(files)
    asset = _reg(
        db,
        settings,
        artifact,
        version,
        zip_path,
        "site_bundle",
        employee,
        provider=builder.BUILDER,
        mock=False,
        meta={"files": len(files), "tree_hash": bundle.tree_hash(files)},
    )
    for rel in files:
        if rel.endswith(".html"):
            _reg(
                db,
                settings,
                artifact,
                version,
                site_root / rel,
                "page",
                employee,
                provider=builder.BUILDER,
                mock=False,
                meta={"path": rel},
            )
        elif rel.startswith("assets/og/"):
            _reg(
                db,
                settings,
                artifact,
                version,
                site_root / rel,
                "og_image",
                employee,
                provider="pillow",
                mock=False,
                origin="procedural",
                license_="owned-procedural",
                meta={"path": rel},
            )
    version.video_sha256 = asset.sha256
    version.size_bytes = len(zip_bytes)
    pages = sorted(p for p in files if p.endswith(".html"))
    _update_script(version, site={"manifest": manifest, "tree_hash": bundle.tree_hash(files), "pages": pages})
    return {"files": files, "pages": pages, "sha256": asset.sha256, "bytes": len(zip_bytes)}


def _build(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    articles = (version.script or {}).get("articles")
    if articles is None:
        raise RuntimeError("Artikel belum ditulis — tahap write harus selesai dulu.")
    result = _build_site(db, settings, artifact, version, workdir, employee, articles, None)
    return (
        f"Website statis dibangun ({builder.BUILDER}): {len(result['pages'])} halaman HTML, "
        f"{len(result['files'])} file, bundle {result['bytes'] / 1000:.0f} KB, "
        f"SHA-256 {result['sha256'][:12]}…"
    )


def _verify_bundle(settings: Settings, version: ArtifactVersion, workdir: Path) -> dict[str, bytes]:
    path = workdir / SITE_BUNDLE
    if not path.is_file():
        raise RuntimeError("Bundle situs belum dibangun.")
    if pipeline.sha256_file(path) != version.video_sha256:
        raise RuntimeError("Hash bundle tidak cocok dengan hasil build — file berubah di luar pipeline.")
    return bundle.read_zip(path.read_bytes())


def _store_qc(
    db: Session,
    settings: Settings,
    mission: Mission,
    artifact: Artifact,
    version: ArtifactVersion,
    employee: AiEmployee,
    result: dict[str, Any],
    measurements: dict[str, Any],
    stage: str,
) -> str | None:
    """Simpan hasil QA. Gagal → versi `qc_failed`, tahap sisa dibatalkan; mengembalikan ringkasan gagal."""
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
            measurements=measurements,
            checked_by_label=f"{employee.name} ({employee.code})",
        )
    )
    version.qc_score, version.qc_passed = result["total"], result["passed"]
    if result["passed"]:
        return None
    reason = "; ".join(result["hard_fails"]) or f"skor {result['total']} < {web_audit.PASS_SCORE}"
    version.status = "qc_failed"
    version.last_error = f"QA gagal: {reason}"[:2000]
    version.completed_at = _now()
    artifact.status = "qc_failed"
    for task in version_tasks(db, version):
        if task.stage != stage and task.status in ("todo", "assigned"):
            task.status = "cancelled"
    db.flush()
    emit(
        db,
        "content.qc_failed",
        f"QA '{artifact.title}' v{version.version} GAGAL ({result['total']}): {reason[:200]}. "
        "Tidak masuk antrean review.",
        level="error",
        mission_id=mission.id,
        employee_id=employee.id,
        actor_label=f"{employee.name} ({employee.code})",
        data={"artifact_id": str(artifact.id), "score": result["total"], "hard_fails": result["hard_fails"]},
    )
    _append_note(db, settings, employee, mission, artifact, _result_section(version, result, "GAGAL"))
    return (
        f"QA GAGAL — skor {result['total']}/100. {reason[:300]}. Tahap sisa dibatalkan; tidak masuk review."
    )


def _qa(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    files = _verify_bundle(settings, version, workdir)
    report = web_audit.audit_site(
        files, base_url=artifact.brief.get("base_url", ""), known_secrets=tuple(settings.secret_values())
    )
    articles = (version.script or {}).get("articles", [])
    result = web_audit.evaluate(report, _claims_full(db, version), articles, kind="website")
    failed = _store_qc(db, settings, mission, artifact, version, employee, result, {"audit": report}, "qa")
    if failed:
        return failed
    return (
        f"QA lulus — skor {result['total']}/100 (ambang {web_audit.PASS_SCORE}), tanpa hard-fail. "
        "Tautan internal rusak: 0."
    )


def _finish(
    db: Session,
    settings: Settings,
    mission: Mission,
    artifact: Artifact,
    version: ArtifactVersion,
    workdir: Path,
    employee: AiEmployee,
) -> str:
    """Posting promosi per platform → versi siap direview Manager."""
    if not version.qc_passed:
        raise ffmpeg.MediaToolMissing("QA belum lulus — posting promosi tidak dibuat.")
    articles = (version.script or {}).get("articles", []) if artifact.kind == "website" else []
    entries = promo.build_metadata(artifact.brief, articles, platforms=artifact.platforms)
    problems = promo.validate_metadata(entries)
    if problems:
        raise RuntimeError("Posting promosi tidak valid: " + "; ".join(problems))
    meta = {
        "platforms": entries,
        "hash": promo.metadata_hash(entries),
        "writer": promo.PROMO_WRITER,
        "mock": True,
    }
    version.platform_metadata = meta
    version.metadata_hash = meta["hash"]
    path = _write_file(workdir, "metadata.json", json.dumps(meta, ensure_ascii=False, indent=2).encode())
    _reg(db, settings, artifact, version, path, "metadata", employee, provider=promo.PROMO_WRITER, mock=True)
    version.status = "ready_for_review"
    version.completed_at = _now()
    artifact.status = "ready_for_review"
    db.flush()
    from backend.app.services import publishing  # impor lokal: publishing mengimpor modul ini

    publishing.open_review(db, version, artifact, actor_label=f"{employee.name} ({employee.code})")
    check = db.scalar(select(QualityCheck).where(QualityCheck.version_id == version.id))
    label = "Website" if artifact.kind == "website" else "Startup"
    emit(
        db,
        "content.ready",
        f"{label} '{artifact.title}' v{version.version} siap direview Manager (QA {version.qc_score}). "
        "Deploy & promosi menunggu approval.",
        mission_id=mission.id,
        employee_id=employee.id,
        actor_label=f"{employee.name} ({employee.code})",
        data={"artifact_id": str(artifact.id), "version_id": str(version.id), "score": version.qc_score},
    )
    _append_note(
        db,
        settings,
        employee,
        mission,
        artifact,
        _result_section(
            version, {"total": version.qc_score, "findings": check.findings if check else []}, "LULUS"
        ),
    )
    social = [p for p in entries if promo.PLATFORMS[p]["kind"] == "social"]
    return (
        f"Posting promosi MOCK untuk {len(social)} platform sosial + metadata website dibuat "
        f"(hash {meta['hash'][:12]}…). "
        "SIAP DIREVIEW Manager — deploy publik & posting hanya setelah approval (R3)."
    )


def _promo(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    return _finish(db, settings, mission, artifact, version, workdir, employee)


# ---------------------------------------------------------------------------- startup handlers


def _validate(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    result = startup.validate_idea(artifact.brief, _claims_full(db, version))
    _update_script(version, validation=result)
    _doc(
        db,
        settings,
        artifact,
        version,
        workdir,
        employee,
        "validasi-ide.md",
        startup.validation_doc(artifact.brief, result),
        "Validasi ide",
    )
    return f"Validasi ide: skor {result['score']}/100 → {result['verdict']} ({result['method']})."


def _business_plan(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    text = startup.business_plan(artifact.brief, _claims_full(db, version), _sources(db, version))
    _doc(
        db,
        settings,
        artifact,
        version,
        workdir,
        employee,
        "business-plan.md",
        text,
        "Business plan (Lean Canvas)",
    )
    return "Business plan (Lean Canvas) MOCK ditulis dari brief + fakta terverifikasi."


def _prd(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    spec = startup.prd(artifact.brief)
    _update_script(version, prd=spec)
    _doc(
        db,
        settings,
        artifact,
        version,
        workdir,
        employee,
        "prd.md",
        startup.prd_doc(artifact.brief, spec),
        "PRD",
    )
    return f"PRD MOCK ditulis: {len(spec['stories'])} user story dengan kriteria penerimaan."


def _mvp(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    spec = (version.script or {}).get("prd")
    if not spec:
        raise RuntimeError("PRD belum ada — tahap prd harus selesai dulu.")
    files = mvp.build_mvp(artifact.brief, spec)
    info = repo.write_and_commit(
        workdir / MVP_DIR, files, f"MVP {artifact.title} v{version.version} (AI Company OS)"
    )
    zip_bytes = bundle.make_zip(files)
    path = _write_file(workdir, MVP_BUNDLE, zip_bytes)
    _reg(
        db,
        settings,
        artifact,
        version,
        path,
        "code_bundle",
        employee,
        provider=mvp.MVP_GENERATOR,
        mock=True,
        meta={"commit": info["commit"], "files": len(files)},
    )
    _update_script(
        version,
        mvp={
            "manifest": bundle.manifest(files),
            "tree_hash": bundle.tree_hash(files),
            "commit": info["commit"],
            "branch": info["branch"],
            "note": info.get("note", ""),
            "sha256": hashlib.sha256(zip_bytes).hexdigest(),
        },
    )
    commit = f"commit {info['commit'][:10]}" if info["commit"] else info.get("note", "")
    return f"Kode MVP (template MOCK, JS murni) ditulis ke repository git lokal: {len(files)} file, {commit}."


def _landing(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    facts = startup.verified_facts(_claims_full(db, version), _sources(db, version))
    result = _build_site(db, settings, artifact, version, workdir, employee, [], facts)
    return (
        f"Landing page dibangun: {len(result['pages'])} halaman, {len(facts)} fakta bersumber, "
        f"SHA-256 {result['sha256'][:12]}…"
    )


def run_mvp_tests(repo_dir: Path, *, timeout: int = 90) -> dict[str, Any]:
    node = _which_node()
    if node is None:
        return {
            "ran": False,
            "passed": None,
            "output": "Node.js tidak terpasang — test MVP tidak dijalankan.",
        }
    try:
        run = subprocess.run(
            [node, "--test"],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={"PATH": str(Path(node).parent), "NODE_ENV": "test"},
        )
    except subprocess.TimeoutExpired:
        return {"ran": True, "passed": False, "output": f"Test MVP melebihi {timeout} dtk."}
    out = (run.stdout + run.stderr)[-4000:]
    stats = {k: int(v) for k, v in re.findall(r"^# (tests|pass|fail) (\d+)$", run.stdout, re.MULTILINE)}
    return {"ran": True, "passed": run.returncode == 0, "output": out, **stats}


def _test(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    info = (version.script or {}).get("mvp") or {}
    mvp_zip = workdir / MVP_BUNDLE
    if not mvp_zip.is_file() or pipeline.sha256_file(mvp_zip) != info.get("sha256"):
        raise RuntimeError("Bundle kode MVP hilang atau berubah di luar pipeline.")
    tests = run_mvp_tests(workdir / MVP_DIR)
    files = _verify_bundle(settings, version, workdir)
    report = web_audit.audit_site(
        files, base_url=artifact.brief.get("base_url", ""), known_secrets=tuple(settings.secret_values())
    )
    result = web_audit.evaluate(report, _claims_full(db, version), [], kind="startup")
    code_scan = scan_text(
        "\n".join(b.decode("utf-8", "replace") for b in bundle.read_zip(mvp_zip.read_bytes()).values()),
        settings.secret_values(),
    )
    if code_scan:
        result["hard_fails"].append("Kode MVP tampak berisi rahasia (API key/token).")
    if tests["ran"] and not tests["passed"]:
        result["hard_fails"].append("Test otomatis MVP gagal (node --test).")
    elif not tests["ran"]:
        result["findings"].append(
            {"category": "technical", "severity": "warning", "message": tests["output"]}
        )
    result["hard_fail"] = bool(result["hard_fails"])
    result["passed"] = result["total"] >= web_audit.PASS_SCORE and not result["hard_fails"]
    _update_script(version, mvp={**info, "tests": tests})
    failed = _store_qc(
        db,
        settings,
        mission,
        artifact,
        version,
        employee,
        result,
        {"audit": report, "mvp_tests": tests},
        "test",
    )
    if failed:
        return failed
    test_txt = (
        f"test MVP {tests.get('pass', 0)}/{tests.get('tests', 0)} lulus"
        if tests["ran"]
        else "test MVP TIDAK dijalankan (Node.js tidak ada)"
    )
    return f"QA lulus — landing page {result['total']}/100 tanpa hard-fail; {test_txt}."


def _pitch(db, settings, mission, artifact, version, workdir, employee) -> str:  # type: ignore[no-untyped-def]
    validation = (version.script or {}).get("validation") or startup.validate_idea(artifact.brief, [])
    text = startup.pitch(artifact.brief, _claims_full(db, version), _sources(db, version), validation)
    _doc(db, settings, artifact, version, workdir, employee, "pitch.md", text, "Pitch")
    return "Pitch ditulis. " + _finish(db, settings, mission, artifact, version, workdir, employee)


HANDLERS: dict[str, dict[str, Any]] = {
    "website": {
        "research": _research,
        "fact-check": _fact_check,
        "plan": _plan,
        "write": _write,
        "build": _build,
        "qa": _qa,
        "promo": _promo,
    },
    "startup": {
        "market": _research,
        "fact-check": _fact_check,
        "validate": _validate,
        "business-plan": _business_plan,
        "prd": _prd,
        "mvp": _mvp,
        "landing": _landing,
        "test": _test,
        "pitch": _pitch,
    },
}


def version_tasks(db: Session, version: ArtifactVersion) -> list[Task]:
    return content.version_tasks(db, version.id)


# ---------------------------------------------------------------------------- read helpers


def site_files(settings: Settings, version: ArtifactVersion) -> Path:
    root = content.version_dir(settings, version) / SITE_DIR
    return root


def site_file(settings: Settings, version: ArtifactVersion, rel: str) -> Path:
    root = site_files(settings, version).resolve()
    rel = rel or "index.html"
    if rel.endswith("/"):
        rel += "index.html"
    try:
        bundle.safe_path(rel)
    except ValueError as exc:
        raise NotFoundError("Halaman tidak ditemukan.") from exc
    path = (root / rel).resolve()
    if root not in path.parents:
        raise NotFoundError("Halaman tidak ditemukan.")
    if path.is_dir():
        path = path / "index.html"
    if not path.is_file():
        raise NotFoundError("Halaman tidak ditemukan.")
    return path


def document_text(settings: Settings, version: ArtifactVersion, name: str) -> str:
    root = (content.version_dir(settings, version) / "documents").resolve()
    path = (root / name).resolve()
    if root not in path.parents or not path.is_file():
        raise NotFoundError("Dokumen tidak ditemukan.")
    return path.read_text(encoding="utf-8")[:100_000]


def mvp_file(settings: Settings, version: ArtifactVersion, rel: str) -> str:
    root = (content.version_dir(settings, version) / MVP_DIR).resolve()
    try:
        bundle.safe_path(rel)
    except ValueError as exc:
        raise NotFoundError("File tidak ditemukan.") from exc
    path = (root / rel).resolve()
    if root not in path.parents or ".git" in path.relative_to(root).parts or not path.is_file():
        raise NotFoundError("File tidak ditemukan.")
    return path.read_text(encoding="utf-8", errors="replace")[:100_000]


def hosted(db: Session, artifact: Artifact) -> list[HostedSite]:
    return list(db.scalars(select(HostedSite).where(HostedSite.artifact_id == artifact.id)))


def live_url(db: Session, artifact_id: uuid.UUID) -> str:
    """URL situs yang sudah ter-deploy (sungguhan atau manual) — "" bila belum ada."""
    rows = db.scalars(
        select(HostedSite)
        .where(HostedSite.artifact_id == artifact_id, HostedSite.provider != "mock", HostedSite.url != "")
        .order_by(HostedSite.last_deployed_at.desc().nulls_last())
    )
    row = next(iter(rows), None)
    return row.url if row else ""


def record_deploy(
    db: Session,
    artifact_id: uuid.UUID,
    provider: str,
    *,
    site_id: str,
    site_name: str,
    url: str,
    deploy_id: str,
) -> HostedSite:
    row = db.scalar(
        select(HostedSite).where(HostedSite.artifact_id == artifact_id, HostedSite.provider == provider)
    )
    if row is None:
        row = HostedSite(artifact_id=artifact_id, provider=provider)
        db.add(row)
    row.external_site_id = site_id[:128]
    row.site_name = site_name[:128]
    row.url = url[:512]
    row.last_deploy_id = deploy_id[:128]
    row.last_deployed_at = _now()
    return row


def site_name(artifact: Artifact) -> str:
    suffix = hashlib.sha256(str(artifact.id).encode()).hexdigest()[:6]
    return f"{artifact.slug[:40].strip('-')}-{suffix}"


def project_view(
    db: Session, settings: Settings, artifact: Artifact, version: ArtifactVersion
) -> dict[str, Any]:
    """Data khusus website/startup untuk Studio & Review Package."""
    script = version.script or {}
    mvp_info = dict(script.get("mvp") or {})
    commits: list[dict[str, str]] = []
    if mvp_info:
        try:
            commits = repo.log(content.version_dir(settings, version) / MVP_DIR)
        except repo.RepoError:
            commits = []
    articles = [
        {k: a.get(k) for k in ("slug", "title", "written", "word_count", "reason", "description")}
        for a in script.get("articles", [])
    ]
    site = script.get("site") or {}
    return {
        "kind": artifact.kind,
        "brief": artifact.brief,
        "pages": site.get("pages", []),
        "site_files": sorted((site.get("manifest") or {}).items()),
        "tree_hash": site.get("tree_hash", ""),
        "articles": articles,
        "documents": script.get("documents", []),
        "validation": script.get("validation"),
        "prd": script.get("prd"),
        "mvp": {
            "files": sorted((mvp_info.get("manifest") or {}).keys()),
            "commit": mvp_info.get("commit", ""),
            "branch": mvp_info.get("branch", ""),
            "note": mvp_info.get("note", ""),
            "tests": mvp_info.get("tests"),
            "commits": commits,
            "repo_path": f"storage/{version.storage_dir}/{MVP_DIR}",
        }
        if mvp_info
        else None,
        "hosted": [
            {
                "provider": h.provider,
                "url": h.url,
                "site_name": h.site_name,
                "last_deployed_at": h.last_deployed_at,
            }
            for h in hosted(db, artifact)
        ],
        "storage_path": f"storage/{version.storage_dir}",
    }


# ---------------------------------------------------------------------------- signed site preview


def _key(settings: Settings) -> bytes:
    return content._media_key(settings)  # noqa: SLF001


def sign_site(settings: Settings, version_id: uuid.UUID, *, now: float | None = None) -> tuple[str, int]:
    """Tanda tangan HMAC berumur pendek untuk pratinjau situs (path-based agar tautan relatif tetap jalan)."""
    expires = int((now or time.time()) + settings.media_url_ttl_seconds)
    mac = hmac.new(_key(settings), f"site:{version_id}:{expires}".encode(), hashlib.sha256).digest()
    return f"{expires}.{base64.urlsafe_b64encode(mac).decode().rstrip('=')}", expires


def verify_site(settings: Settings, version_id: uuid.UUID, signature: str) -> bool:
    try:
        expires_raw, mac_raw = signature.split(".", 1)
        expires = int(expires_raw)
        given = base64.urlsafe_b64decode(mac_raw + "=" * (-len(mac_raw) % 4))
    except (ValueError, TypeError):
        return False
    if expires < time.time():
        return False
    expected = hmac.new(_key(settings), f"site:{version_id}:{expires}".encode(), hashlib.sha256).digest()
    return hmac.compare_digest(expected, given)


# ---------------------------------------------------------------------------- Brain


def _brief_note(mission: Mission, artifact: Artifact) -> str:
    b = artifact.brief
    if artifact.kind == "website":
        body = "\n".join(
            f"- **{a['title']}** — {len(a.get('facts', []))} fakta" for a in b.get("articles", [])
        )
        section = f"## Artikel yang direncanakan\n\n{body or '- (tidak ada)'}"
    else:
        feats = "\n".join(f"- {f['title']}: {f['description']}" for f in b.get("features", []))
        section = (
            f"## Masalah\n\n{b.get('problem', '')}\n\n## Solusi\n\n{b.get('solution', '')}\n\n"
            f"## Target pengguna\n\n{b.get('audience', '')}\n\n## Fitur MVP\n\n{feats}"
        )
    return f"""---
type: {artifact.kind}
mission: {mission.slug}
tags: [{artifact.kind}, phase9]
---

# {artifact.title}

- Misi: [[01-missions/{mission.slug}/mission|{mission.name}]]
- Tagline: {b.get("tagline") or "-"}
- Alamat situs: {b.get("base_url") or "(belum diisi)"}
- Platform: {", ".join(artifact.platforms)}
- File: `storage/{STORAGE_DIR[artifact.kind]}/{mission.slug}/{artifact.slug}/v<N>/`

{section}

## Hasil produksi

_Ditambahkan otomatis oleh AI Employee setelah QA._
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
            message=f"{artifact.kind} {artifact.slug}",
            context=context,
        )
    except BrainConflict:
        pass
    except Exception:  # noqa: BLE001 — catatan Brain tidak boleh membatalkan produksi
        log.exception("Catatan Brain proyek gagal ditulis")


def _result_section(version: ArtifactVersion, result: dict[str, Any], verdict: str) -> str:
    findings = (
        "\n".join(f"  - [{f['severity']}] {f['message']}" for f in result.get("findings", [])) or "  - -"
    )
    return (
        f"### v{version.version} — QA {verdict} ({result.get('total')})\n\n"
        f"- SHA-256 bundle situs: `{version.video_sha256}`\n"
        f"- Folder: `storage/{version.storage_dir}/`\n"
        f"- Temuan:\n{findings}\n"
    )


def _append_note(
    db: Session, settings: Settings, employee: AiEmployee, mission: Mission, artifact: Artifact, section: str
) -> None:
    brain = BrainService(settings)
    actor = BrainActor(kind="agent", label=employee.code)
    for _ in range(3):
        try:
            try:
                doc = brain.read_note(db, artifact.brain_path)
                text, base = doc.content, doc.content_hash
            except BrainNotFound:
                text, base = _brief_note(mission, artifact), None
            brain.write_note(
                db,
                actor,
                artifact.brain_path,
                text.rstrip("\n") + "\n\n" + section.strip() + "\n",
                base_hash=base,
                message=f"hasil {artifact.kind} {artifact.slug}",
            )
            return
        except BrainConflict:
            continue
        except Exception:  # noqa: BLE001
            log.exception("Catatan hasil proyek gagal ditulis")
            return
