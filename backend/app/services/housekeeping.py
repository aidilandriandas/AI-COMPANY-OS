"""Housekeeping terjadwal (Phase 10): satu `tick()` dipanggil berkala oleh backend.

| Tugas              | Jadwal                                   | Penulis                    |
|--------------------|------------------------------------------|----------------------------|
| temp_cleanup       | tiap jam                                 | sistem (hanya storage/temp)|
| analytics_snapshot | sekali sehari (metrik hari kemarin)      | sistem (tabel snapshot)    |
| brain_keeper       | sekali sehari                            | agent `ai-brain-keeper`    |
| daily_standup      | sekali sehari bila OFFICE_DAILY_STANDUP  | agent `ai-operations-manager` |
| weekly_report      | sekali per minggu ISO (7 hari terakhir)  | agent `ai-brain-keeper`    |
| backup             | tiap BACKUP_INTERVAL_HOURS (0 = mati)    | sistem                     |

Status terakhir tiap tugas disimpan di `system_settings["housekeeping"]` untuk halaman Monitoring.
Satu tugas gagal tidak menghentikan tugas lain; tugas gagal dicoba lagi pada tick berikutnya
(backup gagal ditunda 1 jam agar tidak berulang terus).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import SystemSetting
from backend.app.services import analytics, backups, budget, meetings, storage
from backend.app.services.brain.explorer import keeper_daily
from backend.app.services.brain.service import BrainService

log = logging.getLogger("aicos.housekeeping")
STATE_KEY = "housekeeping"
JOBS = ("temp_cleanup", "analytics_snapshot", "brain_keeper", "daily_standup", "weekly_report", "backup")


def load_state(db: Session) -> dict[str, dict[str, Any]]:
    row = db.get(SystemSetting, STATE_KEY)
    return dict(row.value) if row and isinstance(row.value, dict) else {}


def _save_state(db: Session, state: dict[str, dict[str, Any]]) -> None:
    row = db.get(SystemSetting, STATE_KEY)
    if row is None:
        db.add(SystemSetting(key=STATE_KEY, value=state))
    else:
        row.value = state
    db.commit()


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def tick(db: Session, settings: Settings, *, now: datetime | None = None) -> dict[str, str]:
    now = now or datetime.now(UTC)
    local = now.astimezone(budget._tz(settings))  # noqa: SLF001 — zona waktu aplikasi bersama
    today = local.date().isoformat()
    iso = local.isocalendar()
    week = f"{iso.year}-W{iso.week:02d}"
    state = load_state(db)
    ran: dict[str, str] = {}

    def run(job: str, period: str | None, due: bool, action: Callable[[], str]) -> None:
        entry = state.get(job, {})
        if not due or (period is not None and entry.get("period") == period and entry.get("ok")):
            return
        try:
            message = action()
            entry = {"ok": True, "message": message, "period": period}
        except Exception as exc:  # noqa: BLE001 — satu tugas gagal tidak menghentikan yang lain
            db.rollback()
            log.warning("Housekeeping '%s' gagal", job, exc_info=True)
            entry = {"ok": False, "message": f"{type(exc).__name__}: {exc}"[:500], "period": period}
        entry["last_run"] = now.isoformat()
        state[job] = entry
        ran[job] = entry["message"]

    last_cleanup = _parse(state.get("temp_cleanup", {}).get("last_run"))

    def cleanup() -> str:
        result = storage.cleanup_temp(settings, now=now.timestamp())
        return f"{result['files']} file temp dihapus ({result['bytes']} byte)."

    run("temp_cleanup", None, last_cleanup is None or now - last_cleanup >= timedelta(hours=1), cleanup)

    def snapshot() -> str:
        day = local.date() - timedelta(days=1)
        return f"Snapshot {day}: {analytics.snapshot_day(db, settings, day)} cakupan."

    run("analytics_snapshot", today, True, snapshot)

    def keeper() -> str:
        result = keeper_daily(db, BrainService(settings), now=now)
        return f"{result.path}: {result.changes} perubahan, {result.stale} usang, {result.inbox} inbox."

    run("brain_keeper", today, True, keeper)

    def standup() -> str:
        result = meetings.run_standup(db, settings, day=local.date())
        return f"{len(result['reports'])} AI Employee · {result['brain_path'] or 'tanpa catatan'}"

    run("daily_standup", today, settings.office_daily_standup, standup)

    def weekly() -> str:
        report = analytics.generate_report(db, settings, None, days=7)
        return f"Laporan mingguan → {report.brain_path}"

    run("weekly_report", week, True, weekly)

    if settings.backup_interval_hours > 0:
        last_ok = backups.last_success(db)
        entry = state.get("backup", {})
        last_try = _parse(entry.get("last_run"))
        interval = timedelta(hours=settings.backup_interval_hours)
        due = (last_ok is None or now - last_ok.created_at >= interval) and (
            entry.get("ok", True) or last_try is None or now - last_try >= timedelta(hours=1)
        )

        def backup() -> str:
            record = backups.run_backup(db, settings, trigger="schedule")
            if record.status != "succeeded":
                raise backups.BackupError(record.error)
            return f"{record.file_name} ({record.size_bytes} byte)"

        run("backup", None, due, backup)

    if ran:
        _save_state(db, state)
    return ran


def status(db: Session, settings: Settings) -> list[dict[str, Any]]:
    state = load_state(db)
    enabled = {
        "daily_standup": settings.office_daily_standup,
        "backup": settings.backup_interval_hours > 0,
    }
    return [{"job": job, "enabled": enabled.get(job, True), **state.get(job, {})} for job in JOBS]
