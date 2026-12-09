"""Analytics Center (Phase 10): statistik nyata per misi / platform + rekomendasi berbasis aturan.

Semua angka dihitung dari database (artefak, approval, job publishing, task run, buku besar biaya) — tidak
ada angka karangan. Statistik platform eksternal (views, klik) **belum** tersedia karena belum ada adapter
analytics resmi yang terhubung; hal itu dinyatakan terang-terangan di `external`.

Rekomendasi dibuat oleh aturan deterministik `rules-v1` (bukan LLM), berlabel jelas, dan setiap laporan
ditulis ke Brain `05-learnings/analytics/` agar AI Employee membacanya lewat Context Builder.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import (
    AnalyticsReport,
    AnalyticsSnapshot,
    Approval,
    Artifact,
    ArtifactVersion,
    CostRecord,
    Mission,
    PublishingChannel,
    PublishJob,
    TaskRun,
)
from backend.app.services import budget
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.brain.service import BrainActor, BrainNotFound, BrainService
from backend.app.services.errors import NotFoundError, ValidationFailed
from backend.app.services.policy import PolicyActor

log = logging.getLogger("aicos.analytics")

METHOD = "rules-v1"
METHOD_LABEL = "Aturan deterministik (rules-v1) — bukan LLM"
MAX_DAYS = 90


def _window(settings: Settings, days: int, end: date | None = None) -> tuple[date, date, datetime, datetime]:
    tz = budget._tz(settings)
    end_day = end or datetime.now(UTC).astimezone(tz).date()
    start_day = end_day - timedelta(days=days - 1)
    since = datetime.combine(start_day, time.min, tz).astimezone(UTC)
    until = datetime.combine(end_day + timedelta(days=1), time.min, tz).astimezone(UTC)
    return start_day, end_day, since, until


def _scoped(query: Any, column: Any, mission_id: uuid.UUID | None) -> Any:
    return query.where(column == mission_id) if mission_id is not None else query


def _counts(db: Session, query: Any) -> dict[str, int]:
    return {str(k): int(v) for k, v in db.execute(query)}


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def compute(
    db: Session,
    settings: Settings,
    *,
    days: int = 30,
    mission_id: uuid.UUID | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    """Metrik periode `days` hari terakhir (zona waktu aplikasi), opsional untuk satu misi."""
    if not 1 <= days <= MAX_DAYS:
        raise ValidationFailed(f"Periode harus 1–{MAX_DAYS} hari.")
    start_day, end_day, since, until = _window(settings, days, end)

    # --- output (artefak dibuat pada periode)
    art_q = select(Artifact.kind, func.count()).where(
        Artifact.created_at >= since, Artifact.created_at < until
    )
    outputs_by_kind = _counts(db, _scoped(art_q, Artifact.mission_id, mission_id).group_by(Artifact.kind))
    status_q = select(Artifact.status, func.count()).where(
        Artifact.created_at >= since, Artifact.created_at < until
    )
    outputs_by_status = _counts(
        db, _scoped(status_q, Artifact.mission_id, mission_id).group_by(Artifact.status)
    )

    ver_q = (
        select(
            func.count(ArtifactVersion.id),
            func.avg(ArtifactVersion.qc_score),
            func.count(ArtifactVersion.id).filter(ArtifactVersion.qc_passed.is_(False)),
            func.count(ArtifactVersion.id).filter(ArtifactVersion.version > 1),
        )
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .where(ArtifactVersion.created_at >= since, ArtifactVersion.created_at < until)
    )
    versions, qc_avg, qc_failed, revisions_made = db.execute(
        _scoped(ver_q, Artifact.mission_id, mission_id)
    ).one()

    # --- keputusan review Manager
    appr_q = select(Approval.status, func.count()).where(
        Approval.decided_at >= since, Approval.decided_at < until
    )
    decisions = _counts(db, _scoped(appr_q, Approval.mission_id, mission_id).group_by(Approval.status))
    approved = decisions.get("approved", 0) + decisions.get("superseded", 0) + decisions.get("expired", 0)
    revision = decisions.get("revision_requested", 0)
    rejected = decisions.get("rejected", 0)
    decided = approved + revision + rejected

    # --- publishing per platform
    job_q = select(PublishJob.platform, PublishJob.status, PublishJob.is_mock, func.count()).where(
        PublishJob.created_at >= since, PublishJob.created_at < until
    )
    platforms: dict[str, dict[str, Any]] = {}
    for platform, status, is_mock, count in db.execute(
        _scoped(job_q, PublishJob.mission_id, mission_id).group_by(
            PublishJob.platform, PublishJob.status, PublishJob.is_mock
        )
    ):
        row = platforms.setdefault(platform, {"platform": platform, "total": 0, "mock": 0, "by_status": {}})
        row["total"] += count
        row["mock"] += count if is_mock else 0
        row["by_status"][status] = row["by_status"].get(status, 0) + count
    for row in platforms.values():
        st = row["by_status"]
        row["published"] = st.get("published", 0)
        row["failed"] = st.get("failed", 0) + st.get("blocked", 0)
        row["manual"] = st.get("manual_ready", 0)
        row["success_rate"] = _rate(row["published"], row["published"] + row["failed"])

    # --- runtime agent
    run_q = select(TaskRun.status, func.count()).where(
        TaskRun.finished_at >= since, TaskRun.finished_at < until
    )
    runs = _counts(db, _scoped(run_q, TaskRun.mission_id, mission_id).group_by(TaskRun.status))
    dur_q = select(func.avg(func.extract("epoch", TaskRun.finished_at - TaskRun.started_at))).where(
        TaskRun.finished_at >= since,
        TaskRun.finished_at < until,
        TaskRun.status == "succeeded",
        TaskRun.started_at.is_not(None),
    )
    avg_run_seconds = db.scalar(_scoped(dur_q, TaskRun.mission_id, mission_id))
    runs_done = runs.get("succeeded", 0) + runs.get("failed", 0)

    # --- biaya
    cost_q = select(
        func.coalesce(func.sum(CostRecord.cost), 0),
        func.coalesce(func.sum(CostRecord.input_tokens + CostRecord.output_tokens), 0),
        func.count(CostRecord.id),
        func.count(CostRecord.id).filter(CostRecord.is_mock.is_(True)),
    ).where(CostRecord.created_at >= since, CostRecord.created_at < until)
    cost, tokens, calls, mock_calls = db.execute(_scoped(cost_q, CostRecord.mission_id, mission_id)).one()

    # --- deret harian
    tz = settings.app_timezone

    def daily(column: Any, model_mission: Any, *where: Any) -> dict[date, int]:
        day = func.date(func.timezone(tz, column))
        q = select(day, func.count()).where(column >= since, column < until, *where).group_by(day)
        return {d: int(n) for d, n in db.execute(_scoped(q, model_mission, mission_id))}

    made = daily(Artifact.created_at, Artifact.mission_id)
    published = daily(PublishJob.published_at, PublishJob.mission_id, PublishJob.status == "published")
    failed_runs = daily(TaskRun.finished_at, TaskRun.mission_id, TaskRun.status == "failed")
    series = []
    for i in range(days):
        d = start_day + timedelta(days=i)
        series.append(
            {
                "day": d.isoformat(),
                "outputs": made.get(d, 0),
                "published": published.get(d, 0),
                "failed_runs": failed_runs.get(d, 0),
            }
        )

    # --- per misi
    missions_q = select(Mission).order_by(Mission.status == "archived", Mission.name)
    if mission_id is not None:
        missions_q = select(Mission).where(Mission.id == mission_id)
    per_mission_outputs = _counts(
        db,
        select(Artifact.mission_id, func.count())
        .where(Artifact.created_at >= since, Artifact.created_at < until)
        .group_by(Artifact.mission_id),
    )
    per_mission_published = _counts(
        db,
        select(PublishJob.mission_id, func.count())
        .where(
            PublishJob.published_at >= since,
            PublishJob.published_at < until,
            PublishJob.status == "published",
        )
        .group_by(PublishJob.mission_id),
    )
    per_mission_failed = _counts(
        db,
        select(TaskRun.mission_id, func.count())
        .where(TaskRun.finished_at >= since, TaskRun.finished_at < until, TaskRun.status == "failed")
        .group_by(TaskRun.mission_id),
    )
    per_mission_cost = {
        str(k): float(v)
        for k, v in db.execute(
            select(CostRecord.mission_id, func.coalesce(func.sum(CostRecord.cost), 0))
            .where(CostRecord.created_at >= since, CostRecord.created_at < until)
            .group_by(CostRecord.mission_id)
        )
    }
    by_mission = [
        {
            "mission_id": str(m.id),
            "name": m.name,
            "slug": m.slug,
            "status": m.status,
            "outputs": per_mission_outputs.get(str(m.id), 0),
            "published": per_mission_published.get(str(m.id), 0),
            "failed_runs": per_mission_failed.get(str(m.id), 0),
            "cost": per_mission_cost.get(str(m.id), 0.0),
        }
        for m in db.scalars(missions_q)
        # misi arsip tetap tampil bila punya aktivitas pada periode → baris menjumlah ke total
        if m.status != "archived"
        or any(
            src.get(str(m.id))
            for src in (per_mission_outputs, per_mission_published, per_mission_failed, per_mission_cost)
        )
    ]

    channels = {c.platform: c for c in db.scalars(select(PublishingChannel))}
    connected_api = sorted(
        p for p, c in channels.items() if c.adapter not in ("none", "mock") and c.connected_at
    )

    return {
        "period": {"start": start_day.isoformat(), "end": end_day.isoformat(), "days": days},
        "mission_id": str(mission_id) if mission_id else None,
        "outputs": {
            "total": sum(outputs_by_kind.values()),
            "by_kind": outputs_by_kind,
            "by_status": outputs_by_status,
            "versions": int(versions),
            "revisions": int(revisions_made),
            "qc_failed": int(qc_failed),
            "qc_avg": round(float(qc_avg), 1) if qc_avg is not None else None,
        },
        "reviews": {
            "decided": decided,
            "approved": approved,
            "revision_requested": revision,
            "rejected": rejected,
            "approval_rate": _rate(approved, decided),
            "revision_rate": _rate(revision, decided),
            "pending": int(
                db.scalar(
                    _scoped(
                        select(func.count()).select_from(Approval).where(Approval.status == "pending_review"),
                        Approval.mission_id,
                        mission_id,
                    )
                )
                or 0
            ),
        },
        "publishing": {
            "platforms": sorted(platforms.values(), key=lambda r: -r["total"]),
            "published": sum(r["published"] for r in platforms.values()),
            "failed": sum(r["failed"] for r in platforms.values()),
            "mock": sum(r["mock"] for r in platforms.values()),
            "api_connected": connected_api,
        },
        "runs": {
            "by_status": runs,
            "succeeded": runs.get("succeeded", 0),
            "failed": runs.get("failed", 0),
            "failure_rate": _rate(runs.get("failed", 0), runs_done),
            "avg_seconds": round(float(avg_run_seconds), 1) if avg_run_seconds is not None else None,
        },
        "cost": {
            "total": float(cost),
            "tokens": int(tokens),
            "calls": int(calls),
            "mock_calls": int(mock_calls),
        },
        "series": series,
        "by_mission": by_mission,
        "external": {
            "connected": False,
            "note": (
                "Statistik platform (views, watch time, klik, trafik situs) belum tersedia: belum "
                "ada adapter "
                "analytics resmi yang terhubung. Angka di halaman ini berasal dari data internal AI "
                "Company OS."
            ),
        },
    }


# ---------------------------------------------------------------------------- rekomendasi (rules-v1)


def _rec(rid: str, severity: str, title: str, detail: str, evidence: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": rid,
        "severity": severity,
        "title": title,
        "detail": detail,
        "evidence": evidence,
        "method": METHOD,
    }


def recommend(metrics: dict[str, Any]) -> list[dict[str, Any]]:
    """Aturan deterministik; setiap rekomendasi membawa bukti angka yang memicunya."""
    recs: list[dict[str, Any]] = []
    out, rev, pub, runs, cost = (
        metrics["outputs"],
        metrics["reviews"],
        metrics["publishing"],
        metrics["runs"],
        metrics["cost"],
    )
    if rev["decided"] >= 3 and (rev["revision_rate"] or 0) >= 0.3:
        recs.append(
            _rec(
                "high-revision-rate",
                "warning",
                "Banyak konten diminta revisi",
                "Lebih dari 30% keputusan review adalah revisi. Tinjau catatan revisi di `05-learnings/` dan "
                "perketat checklist QC / fact-check sebelum konten masuk Approval Center.",
                {"revision_rate": rev["revision_rate"], "decided": rev["decided"]},
            )
        )
    if rev["rejected"] >= 2:
        recs.append(
            _rec(
                "rejections",
                "warning",
                "Beberapa konten ditolak",
                "Alasan penolakan sudah tercatat di `05-learnings/content-rejections/`. Pastikan "
                "Content Planner "
                "menghindari topik/pola yang sama.",
                {"rejected": rev["rejected"]},
            )
        )
    if out["qc_avg"] is not None and out["qc_avg"] < 85:
        recs.append(
            _rec(
                "low-qc",
                "warning",
                "Rata-rata skor QC di bawah ambang 85",
                "Periksa temuan QC yang paling sering muncul (durasi, subtitle, audio) dan perbaiki "
                "template produksi.",
                {"qc_avg": out["qc_avg"], "qc_failed": out["qc_failed"]},
            )
        )
    if (runs["failure_rate"] or 0) >= 0.2 and runs["failed"] >= 2:
        recs.append(
            _rec(
                "run-failures",
                "warning",
                "Tingkat kegagalan task run tinggi",
                "Buka Production Monitor untuk pesan error; cek provider AI, batas anggaran, dan "
                "Kill Switch.",
                {"failure_rate": runs["failure_rate"], "failed": runs["failed"]},
            )
        )
    for row in pub["platforms"]:
        if row["failed"] >= 2 and (row["success_rate"] or 0) < 0.8:
            recs.append(
                _rec(
                    f"publish-failures-{row['platform']}",
                    "warning",
                    f"Upload ke {row['platform']} sering gagal",
                    "Periksa koneksi OAuth / token kanal di Publishing Center dan pesan error job.",
                    {"platform": row["platform"], "failed": row["failed"], "published": row["published"]},
                )
            )
    manual = sum(r["manual"] for r in pub["platforms"])
    if manual >= 3:
        recs.append(
            _rec(
                "manual-backlog",
                "info",
                "Paket upload manual menumpuk",
                "Beberapa job menunggu upload manual. Hubungkan kanal lewat OAuth resmi bila ingin otomatis, "
                "atau selesaikan paket manual di Publishing Center.",
                {"manual": manual},
            )
        )
    if pub["mock"] and pub["mock"] == pub["published"] + pub["failed"] and pub["published"]:
        recs.append(
            _rec(
                "mock-publishing",
                "info",
                "Semua publikasi masih MOCK",
                "Belum ada konten yang benar-benar tayang di platform. Hubungkan akun resmi (OAuth) "
                "saat siap.",
                {"mock": pub["mock"]},
            )
        )
    if cost["calls"] and cost["mock_calls"] == cost["calls"]:
        recs.append(
            _rec(
                "mock-ai",
                "info",
                "Semua panggilan AI masih MOCK",
                "Kualitas teks/suara belum mencerminkan provider asli. Tetapkan batas anggaran di "
                "Finance & Budget "
                "sebelum mengaktifkan provider berbayar.",
                {"calls": cost["calls"]},
            )
        )
    for m in metrics["by_mission"]:
        if m["status"] == "running" and m["outputs"] == 0 and metrics["period"]["days"] >= 7:
            recs.append(
                _rec(
                    f"idle-mission-{m['slug']}",
                    "info",
                    f"Misi {m['name']} belum menghasilkan output",
                    "Misi berjalan tetapi tidak ada konten/situs baru pada periode ini. Cek "
                    "Workflow Studio dan antrean.",
                    {"mission": m["slug"], "days": metrics["period"]["days"]},
                )
            )
    best = max(pub["platforms"], key=lambda r: r["published"], default=None)
    if best and best["published"] >= 3:
        recs.append(
            _rec(
                f"best-platform-{best['platform']}",
                "good",
                f"{best['platform']} paling konsisten",
                "Platform ini punya publikasi berhasil terbanyak pada periode ini; pertahankan jadwalnya.",
                {"platform": best["platform"], "published": best["published"]},
            )
        )
    if not recs:
        recs.append(
            _rec(
                "no-issues",
                "good",
                "Tidak ada masalah yang terdeteksi aturan",
                "Data periode ini tidak memicu aturan peringatan. Data yang sedikit juga bisa "
                "berarti belum ada cukup "
                "aktivitas untuk dinilai.",
                {"outputs": out["total"], "decided": rev["decided"]},
            )
        )
    return recs


# ---------------------------------------------------------------------------- snapshot & laporan


def snapshot_day(db: Session, settings: Settings, day: date) -> int:
    """Simpan metrik satu hari (semua misi + per misi aktif). Idempotent per (day, scope)."""
    scopes: list[uuid.UUID | None] = [None] + list(
        db.scalars(select(Mission.id).where(Mission.status.in_(("running", "paused", "completed"))))
    )
    for mission_id in scopes:
        metrics = compute(db, settings, days=1, mission_id=mission_id, end=day)
        metrics.pop("series", None)
        stmt = pg_insert(AnalyticsSnapshot).values(
            id=uuid.uuid4(),
            day=day,
            scope=str(mission_id) if mission_id else "all",
            mission_id=mission_id,
            metrics=metrics,
        )
        db.execute(
            stmt.on_conflict_do_update(
                constraint="uq_analytics_snapshots_day_scope",
                set_={"metrics": stmt.excluded.metrics, "created_at": func.now()},
            )
        )
    db.commit()
    return len(scopes)


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.0f}%"


def _note(metrics: dict[str, Any], recs: list[dict[str, Any]], scope_name: str, actor_label: str) -> str:
    p, out, rev, pub, runs, cost = (
        metrics["period"],
        metrics["outputs"],
        metrics["reviews"],
        metrics["publishing"],
        metrics["runs"],
        metrics["cost"],
    )
    platform_lines = (
        "\n".join(
            f"| {r['platform']} | {r['published']} | {r['failed']} | {r['manual']} | {r['mock']} |"
            for r in pub["platforms"]
        )
        or "| — | 0 | 0 | 0 | 0 |"
    )
    rec_lines = "\n".join(
        f"- **[{r['severity']}] {r['title']}** — {r['detail']} _(bukti: "
        + ", ".join(f"{k}={v}" for k, v in r["evidence"].items())
        + ")_"
        for r in recs
    )
    title = f"Analytics {scope_name} {p['start']} s.d. {p['end']}"
    return (
        "---\n"
        f'title: "{title}"\n'
        "type: learning\n"
        "tags: [analytics, learning]\n"
        "source: analytics\n"
        "trust: verified\n"
        f"method: {METHOD}\n"
        "---\n\n"
        f"# {title}\n\n"
        f"_Dibuat {datetime.now(UTC):%Y-%m-%d %H:%M} UTC oleh {actor_label}. Metode rekomendasi: "
        f"{METHOD_LABEL}._\n\n"
        "## Ringkasan\n\n"
        f"- Output baru: {out['total']} "
        f"({', '.join(f'{k}: {v}' for k, v in out['by_kind'].items()) or '-'})\n"
        f"- Rata-rata QC: {out['qc_avg'] if out['qc_avg'] is not None else '—'} · versi gagal QC: "
        f"{out['qc_failed']}\n"
        f"- Review Manager: {rev['decided']} keputusan · disetujui {_pct(rev['approval_rate'])} · "
        f"revisi {_pct(rev['revision_rate'])} · ditolak {rev['rejected']}\n"
        f"- Task run: {runs['succeeded']} berhasil, {runs['failed']} gagal ({_pct(runs['failure_rate'])})\n"
        f"- Biaya: ${cost['total']:.4f} · {cost['tokens']} token · "
        f"{cost['mock_calls']}/{cost['calls']} panggilan MOCK\n\n"
        "## Publikasi per platform\n\n"
        "| Platform | Terpublikasi | Gagal/Ditahan | Manual | MOCK |\n|---|---|---|---|---|\n"
        f"{platform_lines}\n\n"
        "## Rekomendasi\n\n"
        f"{rec_lines}\n\n"
        "## Batasan data\n\n"
        f"{metrics['external']['note']}\n"
    )


def generate_report(
    db: Session,
    settings: Settings,
    actor: PolicyActor | None,
    *,
    days: int = 7,
    mission_id: uuid.UUID | None = None,
    context: RequestContext | None = None,
) -> AnalyticsReport:
    """Hitung metrik + rekomendasi, simpan `AnalyticsReport`, tulis catatan ke `05-learnings/analytics/`.

    `actor=None` = laporan terjadwal (sistem). Dari UI hanya manusia dengan `missions:manage`.
    """
    if actor is not None:
        require_human(
            actor, "missions:manage", "analytics.report", resource_type="analytics_report", context=context
        )
    mission = None
    if mission_id is not None:
        mission = db.get(Mission, mission_id)
        if mission is None:
            raise NotFoundError("Misi tidak ditemukan.")
    metrics = compute(db, settings, days=days, mission_id=mission_id)
    recs = recommend(metrics)
    label = actor.label if actor else "analytics (terjadwal)"
    scope_slug = mission.slug if mission else "perusahaan"
    scope_name = f"misi {mission.name}" if mission else "perusahaan"
    path = f"05-learnings/analytics/{metrics['period']['end']}-{scope_slug}-{days}h.md"
    brain_path = ""
    brain = BrainService(settings)
    writer = (
        BrainActor("human", actor.label, actor.user_id)
        if actor is not None
        else BrainActor("agent", "ai-brain-keeper")
    )
    try:
        try:
            base = brain.read_note(db, path).content_hash
        except BrainNotFound:
            base = None
        brain.write_note(
            db,
            writer,
            path,
            _note(metrics, recs, scope_name, label),
            base_hash=base,
            message=f"laporan analytics {scope_slug}",
            context=context,
        )
        brain_path = path
    except Exception:  # noqa: BLE001 — Brain gagal tidak membatalkan laporan
        log.exception("Catatan analytics gagal ditulis ke Brain")
    summary = {k: metrics[k] for k in ("outputs", "reviews", "runs", "cost")}
    summary["publishing"] = {k: v for k, v in metrics["publishing"].items() if k != "platforms"}
    report = AnalyticsReport(
        mission_id=mission_id,
        period_start=date.fromisoformat(metrics["period"]["start"]),
        period_end=date.fromisoformat(metrics["period"]["end"]),
        method=METHOD,
        summary=summary,
        recommendations=recs,
        brain_path=brain_path,
        created_by_label=label,
    )
    db.add(report)
    db.flush()
    if actor is not None:
        audit(
            actor,
            "analytics.report",
            resource_type="analytics_report",
            resource_id=report.id,
            details={
                "days": days,
                "mission_id": str(mission_id) if mission_id else None,
                "brain_path": brain_path,
                "recommendations": len(recs),
            },
            context=context,
        )
    db.commit()
    return report


def report_out(r: AnalyticsReport) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "mission_id": str(r.mission_id) if r.mission_id else None,
        "period_start": r.period_start.isoformat(),
        "period_end": r.period_end.isoformat(),
        "method": r.method,
        "method_label": METHOD_LABEL,
        "summary": r.summary,
        "recommendations": r.recommendations,
        "brain_path": r.brain_path,
        "created_by_label": r.created_by_label,
    }


def list_reports(
    db: Session, *, mission_id: uuid.UUID | None = None, limit: int = 20
) -> list[AnalyticsReport]:
    q = select(AnalyticsReport).order_by(AnalyticsReport.created_at.desc()).limit(limit)
    if mission_id is not None:
        q = q.where(AnalyticsReport.mission_id == mission_id)
    return list(db.scalars(q))


def snapshots(db: Session, *, scope: str = "all", days: int = 30) -> list[dict[str, Any]]:
    since = date.today() - timedelta(days=days)
    rows = db.scalars(
        select(AnalyticsSnapshot)
        .where(AnalyticsSnapshot.scope == scope, AnalyticsSnapshot.day >= since)
        .order_by(AnalyticsSnapshot.day)
    )
    return [{"day": s.day.isoformat(), "metrics": s.metrics} for s in rows]
