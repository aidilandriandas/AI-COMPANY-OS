"""Budget Engine (Phase 10): buku besar biaya + penegakan batas anggaran.

Aturan (MASTER_PROMPT §10):
* Setiap panggilan provider dicatat di `cost_records` (token, unit, biaya, MOCK atau bukan).
* Batas: global harian/bulanan (Settings), per misi harian/bulanan/total (Mission Center), per AI Employee
  harian/bulanan, dan per output (satu versi artefak).
* Batas tercapai → pekerjaan **berbiaya** yang belum dimulai tidak dijalankan (run dijeda "menunggu budget"),
  notifikasi dikirim, tidak ada panggilan API berbayar diam-diam. Manager dapat mengubah batas kapan saja.
* Provider MOCK tidak berbiaya, jadi tidak pernah diblokir — tetapi pemakaiannya tetap dicatat & berlabel.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import AiEmployee, CostRecord, Mission, Notification
from backend.app.services.runtime_settings import effective_settings
from integrations.llm.registry import is_mock_provider

log = logging.getLogger(__name__)

#: alat lokal gratis yang bukan MOCK (biaya 0 karena berjalan di komputer sendiri)
LOCAL_FREE_PROVIDERS = frozenset(
    {"espeak", "espeak-ng", "piper", "ffmpeg", "pillow", "static-site", "git", "node"}
)
WARN_RATIO = Decimal("0.8")
ZERO = Decimal("0")


def _now() -> datetime:
    return datetime.now(UTC)


def _tz(settings: Settings) -> ZoneInfo:
    try:
        return ZoneInfo(settings.app_timezone)
    except Exception:  # noqa: BLE001 — zona waktu salah → UTC
        return ZoneInfo("UTC")


def period_start(settings: Settings, period: str, now: datetime | None = None) -> datetime | None:
    """Awal hari / bulan di zona waktu aplikasi (dalam UTC). `total` / `output` → None (tanpa batas waktu)."""
    local = (now or _now()).astimezone(_tz(settings))
    if period == "daily":
        start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "monthly":
        start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        return None
    return start.astimezone(UTC)


# ---------------------------------------------------------------------------- pencatatan


def is_mock(kind: str, provider: str) -> bool:
    name = (provider or "").strip().lower()
    if name in LOCAL_FREE_PROVIDERS:
        return False
    return is_mock_provider(name) or name.startswith("mock")


def record_cost(
    db: Session,
    *,
    kind: str,
    provider: str,
    model: str = "",
    purpose: str = "",
    mission_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    artifact_version_id: uuid.UUID | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    units: float = 0.0,
    unit_label: str = "",
    cost: float | Decimal = 0.0,
    currency: str = "USD",
) -> CostRecord:
    """Tambah satu baris buku besar (flush, tanpa commit — ikut transaksi pemanggil)."""
    row = CostRecord(
        kind=kind,
        provider=(provider or "")[:64],
        model=(model or "")[:128],
        purpose=(purpose or "")[:64],
        mission_id=mission_id,
        employee_id=employee_id,
        run_id=run_id,
        artifact_version_id=artifact_version_id,
        input_tokens=max(0, int(input_tokens)),
        output_tokens=max(0, int(output_tokens)),
        units=Decimal(str(round(max(0.0, float(units)), 3))),
        unit_label=unit_label[:16],
        cost=Decimal(str(max(0.0, float(cost)))),
        currency=currency[:3] or "USD",
        is_mock=is_mock(kind, provider),
    )
    db.add(row)
    db.flush()
    return row


def record_safely(db: Session, **kwargs: Any) -> None:
    """Pencatatan biaya tidak boleh menggagalkan pekerjaan utama (savepoint)."""
    try:
        with db.begin_nested():
            record_cost(db, **kwargs)
    except Exception:  # noqa: BLE001
        log.warning("Gagal mencatat biaya %s", kwargs.get("kind"), exc_info=True)


# ---------------------------------------------------------------------------- agregasi


def spent(
    db: Session,
    *,
    since: datetime | None = None,
    mission_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
    artifact_version_id: uuid.UUID | None = None,
) -> Decimal:
    query = select(func.coalesce(func.sum(CostRecord.cost), 0))
    if since is not None:
        query = query.where(CostRecord.created_at >= since)
    if mission_id is not None:
        query = query.where(CostRecord.mission_id == mission_id)
    if employee_id is not None:
        query = query.where(CostRecord.employee_id == employee_id)
    if artifact_version_id is not None:
        query = query.where(CostRecord.artifact_version_id == artifact_version_id)
    return Decimal(str(db.scalar(query) or 0))


@dataclass(frozen=True)
class LimitStatus:
    scope: str  # global | mission | employee | output
    label: str
    period: str  # daily | monthly | total | output
    limit: Decimal
    spent: Decimal

    @property
    def remaining(self) -> Decimal:
        return max(ZERO, self.limit - self.spent)

    @property
    def ratio(self) -> float:
        if self.limit <= 0:
            return 1.0 if self.spent >= self.limit else 0.0
        return float(self.spent / self.limit)

    @property
    def exhausted(self) -> bool:
        return self.spent >= self.limit

    def as_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "label": self.label,
            "period": self.period,
            "limit": float(self.limit),
            "spent": float(self.spent),
            "remaining": float(self.remaining),
            "ratio": round(self.ratio, 4),
            "exhausted": self.exhausted,
        }


PERIOD_LABEL = {"daily": "harian", "monthly": "bulanan", "total": "total", "output": "per output"}


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


def global_limits(db: Session, settings: Settings) -> dict[str, Decimal | None]:
    eff = effective_settings(db, settings)
    return {
        "daily": _dec(eff["daily_budget_limit"].value),
        "monthly": _dec(eff["monthly_budget_limit"].value),
        "output": _dec(eff["output_budget_limit"].value),
    }


def limit_statuses(
    db: Session,
    settings: Settings,
    *,
    mission: Mission | None = None,
    employee: AiEmployee | None = None,
    artifact_version_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> list[LimitStatus]:
    """Semua batas yang berlaku untuk satu pekerjaan, dengan pemakaian saat ini."""
    result: list[LimitStatus] = []
    glob = global_limits(db, settings)
    for period in ("daily", "monthly"):
        limit = glob[period]
        if limit is not None:
            since = period_start(settings, period, now)
            result.append(
                LimitStatus("global", f"Global {PERIOD_LABEL[period]}", period, limit, spent(db, since=since))
            )
    if mission is not None:
        for period, limit in (
            ("daily", mission.budget_daily),
            ("monthly", mission.budget_monthly),
            ("total", mission.budget_total),
        ):
            if limit is None:
                continue
            since = period_start(settings, period, now)
            result.append(
                LimitStatus(
                    "mission",
                    f"Misi {mission.name} — {PERIOD_LABEL[period]}",
                    period,
                    Decimal(str(limit)),
                    spent(db, since=since, mission_id=mission.id),
                )
            )
    if employee is not None:
        for period, limit in (("daily", employee.budget_daily), ("monthly", employee.budget_monthly)):
            if limit is None:
                continue
            since = period_start(settings, period, now)
            result.append(
                LimitStatus(
                    "employee",
                    f"{employee.name} — {PERIOD_LABEL[period]}",
                    period,
                    Decimal(str(limit)),
                    spent(db, since=since, employee_id=employee.id),
                )
            )
    if artifact_version_id is not None and glob["output"] is not None:
        result.append(
            LimitStatus(
                "output",
                "Per output (satu versi)",
                "output",
                glob["output"],
                spent(db, artifact_version_id=artifact_version_id),
            )
        )
    return result


@dataclass(frozen=True)
class BudgetCheck:
    ok: bool
    reason: str
    limits: list[LimitStatus]


def check(
    db: Session,
    settings: Settings,
    *,
    provider: str,
    kind: str = "llm",
    mission: Mission | None = None,
    employee: AiEmployee | None = None,
    artifact_version_id: uuid.UUID | None = None,
    estimated_cost: float = 0.0,
    notify: bool = True,
) -> BudgetCheck:
    """Boleh menjalankan pekerjaan ini? MOCK/alat lokal gratis selalu boleh (tidak berbiaya)."""
    if is_mock(kind, provider) or (provider or "").lower() in LOCAL_FREE_PROVIDERS:
        return BudgetCheck(True, "Provider MOCK / lokal — tidak berbiaya.", [])
    limits = limit_statuses(
        db, settings, mission=mission, employee=employee, artifact_version_id=artifact_version_id
    )
    estimate = Decimal(str(max(0.0, estimated_cost)))
    blocked = [s for s in limits if s.spent + estimate > s.limit or s.exhausted]
    if not blocked:
        return BudgetCheck(True, "Dalam batas anggaran.", limits)
    first = blocked[0]
    reason = (
        f"Menunggu budget: batas {first.label} tercapai "
        f"({float(first.spent):.2f}/{float(first.limit):.2f} USD). Pekerjaan berbiaya tidak dijalankan; "
        "ubah batas di Finance & Budget atau tunggu periode berikutnya."
    )
    if notify:
        notify_exceeded(db, first, mission)
    return BudgetCheck(False, reason, limits)


def notify_exceeded(db: Session, status: LimitStatus, mission: Mission | None) -> None:
    """Satu notifikasi per batas per hari (tidak membanjiri lonceng)."""
    title = f"Budget tercapai: {status.label}"[:200]
    since = _now() - timedelta(hours=24)
    exists = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.kind == "budget.exceeded",
            Notification.title == title,
            Notification.created_at >= since,
        )
    )
    if exists:
        return
    db.add(
        Notification(
            kind="budget.exceeded",
            level="warning",
            title=title,
            message=(
                f"Terpakai {float(status.spent):.2f} dari {float(status.limit):.2f} USD. Pekerjaan berbiaya "
                "berikutnya ditahan sampai batas diubah atau periode baru dimulai."
            ),
            link="/finance",
            mission_id=mission.id if mission else None,
        )
    )
    db.flush()


# ---------------------------------------------------------------------------- laporan


def _group(db: Session, column: Any, since: datetime | None, mission_id: uuid.UUID | None) -> list[Any]:
    query = select(
        column,
        func.count(CostRecord.id),
        func.coalesce(func.sum(CostRecord.input_tokens + CostRecord.output_tokens), 0),
        func.coalesce(func.sum(CostRecord.cost), 0),
        func.bool_and(CostRecord.is_mock),
    ).group_by(column)
    if since is not None:
        query = query.where(CostRecord.created_at >= since)
    if mission_id is not None:
        query = query.where(CostRecord.mission_id == mission_id)
    return list(db.execute(query))


def report(
    db: Session, settings: Settings, *, period: str = "monthly", mission_id: uuid.UUID | None = None
) -> dict[str, Any]:
    """Ringkasan biaya untuk halaman Finance & Budget (dari buku besar nyata, tanpa angka karangan)."""
    from backend.app.models import Artifact, ArtifactVersion  # noqa: PLC0415 — hindari impor melingkar

    since = period_start(settings, period) if period in ("daily", "monthly") else None
    base = select(
        func.count(CostRecord.id),
        func.coalesce(func.sum(CostRecord.input_tokens), 0),
        func.coalesce(func.sum(CostRecord.output_tokens), 0),
        func.coalesce(func.sum(CostRecord.cost), 0),
    )
    if since is not None:
        base = base.where(CostRecord.created_at >= since)
    if mission_id is not None:
        base = base.where(CostRecord.mission_id == mission_id)
    calls, tin, tout, total = db.execute(base).one()
    mock_calls = db.scalar(
        select(func.count(CostRecord.id)).where(
            CostRecord.is_mock.is_(True),
            *([CostRecord.created_at >= since] if since is not None else []),
            *([CostRecord.mission_id == mission_id] if mission_id is not None else []),
        )
    )

    def rows(column: Any) -> list[dict[str, Any]]:
        return [
            {
                "key": str(k) if k is not None else "",
                "calls": c,
                "tokens": int(t),
                "cost": float(v),
                "mock": bool(m),
            }
            for k, c, t, v, m in _group(db, column, since, mission_id)
        ]

    by_mission = rows(CostRecord.mission_id)
    names = {m.id: m.name for m in db.scalars(select(Mission))}
    for row in by_mission:
        row["label"] = (
            names.get(uuid.UUID(row["key"]), "Tanpa misi") if row["key"] else "Tanpa misi (eksekutif)"
        )
    by_employee = rows(CostRecord.employee_id)
    people = {e.id: e for e in db.scalars(select(AiEmployee))}
    for row in by_employee:
        person = people.get(uuid.UUID(row["key"])) if row["key"] else None
        row["label"] = f"{person.name} ({person.title})" if person else "—"
    by_kind = rows(CostRecord.kind)
    for row in by_kind:
        row["label"] = row["key"]
    by_provider = rows(CostRecord.provider)
    for row in by_provider:
        row["label"] = row["key"] or "—"
    by_output = rows(CostRecord.artifact_version_id)
    by_output = [r for r in by_output if r["key"]]
    versions = {
        v.id: (v, a)
        for v, a in db.execute(
            select(ArtifactVersion, Artifact)
            .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
            .where(ArtifactVersion.id.in_([uuid.UUID(r["key"]) for r in by_output] or [uuid.uuid4()]))
        )
    }
    for row in by_output:
        pair = versions.get(uuid.UUID(row["key"]))
        row["label"] = f"{pair[1].title} v{pair[0].version}" if pair else "—"
        row["artifact_id"] = str(pair[1].id) if pair else ""
    by_output.sort(key=lambda r: (-r["cost"], -r["tokens"]))

    # deret harian 30 hari terakhir (zona waktu aplikasi)
    tz = _tz(settings)
    start_day = (_now().astimezone(tz) - timedelta(days=29)).date()
    day_col = func.date(func.timezone(settings.app_timezone, CostRecord.created_at))
    series_q = (
        select(
            day_col,
            func.coalesce(func.sum(CostRecord.cost), 0),
            func.coalesce(func.sum(CostRecord.input_tokens + CostRecord.output_tokens), 0),
            func.count(CostRecord.id),
        )
        .where(CostRecord.created_at >= datetime.combine(start_day, datetime.min.time(), tz).astimezone(UTC))
        .group_by(day_col)
    )
    if mission_id is not None:
        series_q = series_q.where(CostRecord.mission_id == mission_id)
    found = {d: (float(c), int(t), int(n)) for d, c, t, n in db.execute(series_q)}
    series = []
    for i in range(30):
        day = start_day + timedelta(days=i)
        cost, tokens, count = found.get(day, (0.0, 0, 0))
        series.append({"day": day.isoformat(), "cost": cost, "tokens": tokens, "calls": count})

    mission = db.get(Mission, mission_id) if mission_id else None
    limits = limit_statuses(db, settings, mission=mission)
    if mission is None:
        for m in db.scalars(select(Mission).where(Mission.status.in_(("running", "paused")))):
            limits += [s for s in limit_statuses(db, settings, mission=m) if s.scope == "mission"]
    employees_with_limits = [
        e for e in people.values() if e.budget_daily is not None or e.budget_monthly is not None
    ]
    for e in employees_with_limits:
        if mission_id is None or e.mission_id == mission_id:
            limits += [s for s in limit_statuses(db, settings, employee=e) if s.scope == "employee"]
    return {
        "period": period,
        "since": since.isoformat() if since else None,
        "currency": "USD",
        "calls": int(calls),
        "mock_calls": int(mock_calls or 0),
        "input_tokens": int(tin),
        "output_tokens": int(tout),
        "total_cost": float(total),
        "by_mission": sorted(by_mission, key=lambda r: -r["cost"]),
        "by_employee": sorted(by_employee, key=lambda r: (-r["cost"], -r["tokens"]))[:50],
        "by_kind": sorted(by_kind, key=lambda r: -r["tokens"]),
        "by_provider": sorted(by_provider, key=lambda r: -r["tokens"]),
        "by_output": by_output[:50],
        "series": series,
        "limits": [s.as_dict() for s in limits],
        "global_limits": {
            k: (float(v) if v is not None else None) for k, v in global_limits(db, settings).items()
        },
        "note": (
            "Semua provider yang aktif saat ini MOCK atau alat lokal gratis — biaya nyata 0. "
            "Token MOCK dihitung dari panjang teks (perkiraan), bukan tagihan provider."
            if not total
            else "Biaya dari tarif yang dilaporkan provider per panggilan."
        ),
    }


# ---------------------------------------------------------------------------- ubah batas (Manager)


def _money(value: float | None, label: str) -> Decimal | None:
    from backend.app.services.errors import ValidationFailed  # noqa: PLC0415

    if value is None:
        return None
    if value < 0 or value > 10_000_000:
        raise ValidationFailed(f"{label} harus antara 0 dan 10.000.000.")
    return Decimal(str(round(float(value), 2)))


def set_mission_limits(
    db: Session,
    actor: Any,
    mission: Mission,
    *,
    daily: float | None,
    monthly: float | None,
    total: float | None,
    context: Any = None,
) -> Mission:
    from backend.app.services.actors import audit, require_human  # noqa: PLC0415

    require_human(
        actor,
        "budget:manage",
        "budget.update",
        resource_type="mission",
        resource_id=mission.id,
        context=context,
    )
    before = [mission.budget_daily, mission.budget_monthly, mission.budget_total]
    mission.budget_daily = _money(daily, "Batas harian")
    mission.budget_monthly = _money(monthly, "Batas bulanan")
    mission.budget_total = _money(total, "Batas total")
    db.commit()
    audit(
        actor,
        "budget.update",
        resource_type="mission",
        resource_id=mission.id,
        details={
            "before": [float(v) if v is not None else None for v in before],
            "after": [daily, monthly, total],
        },
        context=context,
    )
    return mission


def set_employee_limits(
    db: Session,
    actor: Any,
    employee: AiEmployee,
    *,
    daily: float | None,
    monthly: float | None,
    context: Any = None,
) -> AiEmployee:
    from backend.app.services.actors import audit, require_human  # noqa: PLC0415

    require_human(
        actor,
        "budget:manage",
        "budget.update",
        resource_type="ai_employee",
        resource_id=employee.id,
        context=context,
    )
    before = [employee.budget_daily, employee.budget_monthly]
    employee.budget_daily = _money(daily, "Batas harian")
    employee.budget_monthly = _money(monthly, "Batas bulanan")
    db.commit()
    audit(
        actor,
        "budget.update",
        resource_type="ai_employee",
        resource_id=employee.id,
        details={"before": [float(v) if v is not None else None for v in before], "after": [daily, monthly]},
        context=context,
    )
    return employee


def recent_records(
    db: Session, *, mission_id: uuid.UUID | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    query = select(CostRecord).order_by(CostRecord.created_at.desc()).limit(max(1, min(limit, 500)))
    if mission_id is not None:
        query = query.where(CostRecord.mission_id == mission_id)
    people = {e.id: e.name for e in db.scalars(select(AiEmployee))}
    return [
        {
            "id": str(r.id),
            "created_at": r.created_at.isoformat(),
            "kind": r.kind,
            "provider": r.provider,
            "model": r.model,
            "purpose": r.purpose,
            "employee": people.get(r.employee_id, "") if r.employee_id else "",
            "mission_id": str(r.mission_id) if r.mission_id else None,
            "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens,
            "units": float(r.units),
            "unit_label": r.unit_label,
            "cost": float(r.cost),
            "is_mock": r.is_mock,
        }
        for r in db.scalars(query)
    ]
