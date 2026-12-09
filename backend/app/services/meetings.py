"""AI Office v3 (Phase 10): Meeting Room + notulen, Daily Standup, Office Editor, Replay.

* **Rapat**: Manager memanggil 2–8 AI Employee dengan agenda. Peserta bicara bergiliran lewat provider
  masing-masing (MOCK berlabel jelas), dibatasi `OFFICE_MEETING_MAX_ROUNDS`. Budget Engine dicek sebelum
  setiap giliran berbayar; Kill Switch menghentikan rapat di giliran berikutnya. Notulen ditulis ke
  `brain/07-daily/`, keputusan ke `brain/04-decisions/`. Keputusan berisiko R3–R5 diajukan ke Policy Engine
  (Approval Center) — rapat tidak pernah mengeksekusi apa pun.
* **Daily Standup**: disusun dari data runtime (tugas & run), bukan LLM — tanpa karangan.
* **Office Editor**: tata letak ruangan/meja/avatar per lantai (misi), versi untuk mencegah tumpang tindih.
* **Replay**: event kantor nyata dari `office_events` untuk diputar ulang (time-lapse) di frontend.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.models import (
    AiEmployee,
    Meeting,
    MeetingParticipant,
    MeetingTurn,
    Mission,
    OfficeEvent,
    OfficeLayout,
    StandupReport,
    Task,
    TaskRun,
)
from backend.app.realtime.events import emit
from backend.app.services import budget, run_queue
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.brain.service import BrainActor, BrainConflict, BrainNotFound, BrainService
from backend.app.services.errors import ConflictError, NotFoundError, ValidationFailed
from backend.app.services.llm import chat_model, record_billed_failure
from backend.app.services.messages import classify
from backend.app.services.orchestration import agent_actor, employee_label
from backend.app.services.policy import PolicyActor, kill_switch_state, request_action
from integrations.llm.chat import ProviderError, ProviderUnavailable

log = logging.getLogger("aicos.meetings")

MIN_PARTICIPANTS, MAX_PARTICIPANTS = 2, 8
DECISION_LINE = re.compile(r"^\s*(?:[-*•]\s*)?(USUL|KEPUTUSAN)\s*:\s*(.+)$", re.I | re.M)
OPS_CODE = "ai-operations-manager"


def _now() -> datetime:
    return datetime.now(UTC)


def _tz(settings: Settings) -> ZoneInfo:
    return budget._tz(settings)


# ---------------------------------------------------------------------------- rapat


def start_meeting(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    *,
    agenda: str,
    participant_ids: list[uuid.UUID],
    mission_id: uuid.UUID | None = None,
    max_rounds: int | None = None,
    context: RequestContext | None = None,
) -> Meeting:
    require_human(actor, "missions:manage", "office.meeting.start", resource_type="meeting", context=context)
    agenda = agenda.strip()
    if not 5 <= len(agenda) <= 1000:
        raise ValidationFailed("Agenda rapat harus 5–1000 karakter.")
    ids = list(dict.fromkeys(participant_ids))
    if not MIN_PARTICIPANTS <= len(ids) <= MAX_PARTICIPANTS:
        raise ValidationFailed(f"Rapat butuh {MIN_PARTICIPANTS}–{MAX_PARTICIPANTS} peserta.")
    rounds = max_rounds or min(2, settings.office_meeting_max_rounds)
    if not 1 <= rounds <= settings.office_meeting_max_rounds:
        limit = settings.office_meeting_max_rounds
        raise ValidationFailed(f"Jumlah ronde 1–{limit} (OFFICE_MEETING_MAX_ROUNDS).")
    mission = db.get(Mission, mission_id) if mission_id else None
    if mission_id and mission is None:
        raise NotFoundError("Misi tidak ditemukan.")
    if kill_switch_state(db, settings).active or (mission and mission.kill_switch):
        raise ConflictError("Kill Switch aktif: rapat tidak dapat dimulai.")
    people = {e.id: e for e in db.scalars(select(AiEmployee).where(AiEmployee.id.in_(ids)))}
    for pid in ids:
        e = people.get(pid)
        if e is None or e.status == "disabled":
            raise ValidationFailed("Peserta tidak ditemukan atau nonaktif.")
        if mission and e.mission_id not in (None, mission.id):
            raise ValidationFailed(f"{e.name} bukan anggota misi ini.")
        if e.status == "meeting":
            raise ConflictError(f"{e.name} sedang rapat lain.")
    meeting = Meeting(
        mission_id=mission.id if mission else None,
        agenda=agenda,
        status="running",
        max_rounds=rounds,
        called_by_label=actor.label,
        called_by_user_id=actor.user_id,
    )
    db.add(meeting)
    db.flush()
    for position, pid in enumerate(ids):
        e = people[pid]
        db.add(MeetingParticipant(meeting_id=meeting.id, employee_id=pid, position=position,
                                  previous_status=e.status))
        e.status = "meeting"
        e.status_message = f"Rapat: {agenda[:80]}"
    db.commit()
    audit(actor, "office.meeting.start", resource_type="meeting", resource_id=meeting.id,
          details={"agenda": agenda[:200], "participants": [str(i) for i in ids], "rounds": rounds},
          context=context)
    emit(db, "meeting.started", f"Rapat dimulai: {agenda[:160]}", mission_id=meeting.mission_id,
         actor_label=actor.label, data={"meeting_id": str(meeting.id),
                                        "participants": [str(i) for i in ids]})
    if not run_queue.enqueue_meeting(meeting.id):
        _finish(db, meeting, "failed", error="Antrean worker tidak dapat dihubungi; rapat tidak berjalan.")
    return meeting


def cancel_meeting(
    db: Session, actor: PolicyActor, meeting_id: uuid.UUID, context: RequestContext | None = None
) -> Meeting:
    require_human(actor, "missions:manage", "office.meeting.cancel", resource_type="meeting",
                  resource_id=meeting_id, context=context)
    meeting = get_meeting(db, meeting_id)
    if meeting.status != "running":
        raise ConflictError("Rapat sudah selesai.")
    _finish(db, meeting, "cancelled", error=f"Dibatalkan oleh {actor.label}.")
    audit(actor, "office.meeting.cancel", resource_type="meeting", resource_id=meeting.id, context=context)
    return meeting


def get_meeting(db: Session, meeting_id: uuid.UUID) -> Meeting:
    meeting = db.get(Meeting, meeting_id)
    if meeting is None:
        raise NotFoundError("Rapat tidak ditemukan.")
    return meeting


def _participants(db: Session, meeting: Meeting) -> list[Any]:
    return list(
        db.execute(
            select(MeetingParticipant, AiEmployee)
            .join(AiEmployee, AiEmployee.id == MeetingParticipant.employee_id)
            .where(MeetingParticipant.meeting_id == meeting.id)
            .order_by(MeetingParticipant.position)
        ).all()
    )


def _restore(db: Session, meeting: Meeting) -> None:
    for part, e in _participants(db, meeting):
        if e.status == "meeting":
            e.status = part.previous_status if part.previous_status != "meeting" else "idle"
            e.status_message = ""


def _finish(db: Session, meeting: Meeting, status: str, *, error: str = "") -> None:
    meeting.status = status
    meeting.finished_at = _now()
    if error:
        meeting.last_error = error[:2000]
    _restore(db, meeting)
    db.commit()
    level = "info" if status == "completed" else "warn"
    suffix = f" — {error[:160]}" if error else ""
    emit(db, f"meeting.{status}", f"Rapat {status}: {meeting.agenda[:120]}{suffix}",
         level=level, mission_id=meeting.mission_id, actor_label=meeting.called_by_label,
         data={"meeting_id": str(meeting.id)})


def _transcript(turns: list[MeetingTurn], limit: int = 16) -> str:
    return "\n".join(f"[R{t.round}] {t.speaker_label}: {t.text}" for t in turns[-limit:])


def _speak(
    db: Session, settings: Settings, meeting: Meeting, employee: AiEmployee, *, purpose: str, prompt: str,
    round_no: int,
) -> MeetingTurn:
    mission = db.get(Mission, employee.mission_id) if employee.mission_id else None
    verdict = budget.check(db, settings, provider=employee.provider, mission=mission, employee=employee)
    tokens, cost = 0, Decimal("0")
    try:
        if not verdict.ok:
            raise ProviderUnavailable(verdict.reason)
        result = chat_model(settings, employee.provider, employee.model).generate(
            system=employee.system_prompt, prompt=prompt, purpose=purpose, subject=meeting.agenda[:120]
        )
        text = result.text
        tokens = result.input_tokens + result.output_tokens
        cost = Decimal(str(result.cost))
        budget.record_safely(
            db, kind="llm", provider=employee.provider, model=employee.model, purpose=purpose,
            mission_id=meeting.mission_id or employee.mission_id, employee_id=employee.id,
            input_tokens=result.input_tokens, output_tokens=result.output_tokens, cost=result.cost,
        )
    except ProviderError as exc:
        text = f"(Tidak ikut bicara: {exc})"
        record_billed_failure(
            db, exc, provider=employee.provider, model=employee.model, purpose=purpose,
            mission_id=meeting.mission_id or employee.mission_id, employee_id=employee.id,
        )
    turn = MeetingTurn(
        meeting_id=meeting.id, round=round_no, employee_id=employee.id,
        speaker_label=employee_label(employee)[:128], text=text[:4000], provider=employee.provider,
        model=employee.model, tokens=tokens,
    )
    db.add(turn)
    meeting.tokens += tokens
    meeting.cost = (meeting.cost or Decimal("0")) + cost
    db.commit()
    emit(db, "meeting.turn", f"{employee.name}: {text[:200]}", mission_id=meeting.mission_id,
         employee_id=employee.id, actor_label=employee_label(employee),
         data={"meeting_id": str(meeting.id), "round": round_no})
    return turn


def _stop_reason(db: Session, settings: Settings, meeting: Meeting) -> str | None:
    db.refresh(meeting)
    if meeting.status != "running":
        return "cancelled"
    mission = db.get(Mission, meeting.mission_id) if meeting.mission_id else None
    if kill_switch_state(db, settings).active or (mission and mission.kill_switch):
        return "kill_switch"
    return None


def execute_meeting(meeting_id: uuid.UUID) -> str:
    """Dijalankan worker. Idempotent: rapat yang sudah selesai tidak dijalankan ulang."""
    from backend.app.database.session import get_session_factory  # noqa: PLC0415

    settings = get_settings()
    with get_session_factory()() as db:
        meeting = db.get(Meeting, meeting_id)
        if meeting is None or meeting.status != "running":
            return meeting.status if meeting else "missing"
        try:
            people = [e for _, e in _participants(db, meeting)]
            turns = list(db.scalars(select(MeetingTurn).where(MeetingTurn.meeting_id == meeting.id)
                                    .order_by(MeetingTurn.created_at)))
            for round_no in range(meeting.rounds_done + 1, meeting.max_rounds + 1):
                for e in people:
                    reason = _stop_reason(db, settings, meeting)
                    if reason == "cancelled":
                        return "cancelled"
                    if reason == "kill_switch":
                        _finish(db, meeting, "cancelled", error="Kill Switch aktif: rapat dihentikan.")
                        return "cancelled"
                    prompt = (
                        f"Agenda rapat: {meeting.agenda}\nRonde {round_no} dari {meeting.max_rounds}. "
                        f"Peran Anda: {e.title}.\nTranskrip sejauh ini:\n"
                        f"{_transcript(turns) or '(belum ada)'}\n"
                        "Beri pendapat singkat (maks 3 kalimat) dari sudut peran Anda."
                    )
                    turns.append(_speak(db, settings, meeting, e, purpose="meeting", prompt=prompt,
                                        round_no=round_no))
                meeting.rounds_done = round_no
                db.commit()
            if _stop_reason(db, settings, meeting):
                return meeting.status
            moderator = people[0]
            summary_turn = _speak(
                db, settings, meeting, moderator, purpose="meeting_summary", round_no=meeting.max_rounds + 1,
                prompt=(f"Agenda: {meeting.agenda}\nTranskrip:\n{_transcript(turns, 40)}\n"
                        "Tulis ringkasan rapat. Tulis setiap keputusan/usulan di baris tersendiri "
                        "diawali 'USUL:'."),
            )
            meeting.summary = summary_turn.text
            meeting.decisions = _decisions(db, settings, meeting, moderator, summary_turn.text)
            _write_minutes(db, settings, meeting, people, turns + [summary_turn], moderator)
            _finish(db, meeting, "completed")
            return "completed"
        except Exception as exc:  # noqa: BLE001 — rapat gagal tidak boleh membuat employee macet "meeting"
            log.exception("Rapat %s gagal", meeting_id)
            db.rollback()
            meeting = db.get(Meeting, meeting_id)
            if meeting is not None and meeting.status == "running":
                _finish(db, meeting, "failed", error=f"{type(exc).__name__}: {exc}")
            return "failed"


def _decisions(
    db: Session, settings: Settings, meeting: Meeting, moderator: AiEmployee, text: str
) -> list[dict[str, Any]]:
    mission = db.get(Mission, meeting.mission_id) if meeting.mission_id else None
    out: list[dict[str, Any]] = []
    for _, item in DECISION_LINE.findall(text)[:10]:
        item = item.strip()[:500]
        intent = classify(item)
        record: dict[str, Any] = {"text": item, "risk_level": intent.risk_level if intent else "R1",
                                  "status": "recorded", "action_request_id": None}
        if intent is not None:
            # Rapat tidak mengeksekusi apa pun: keputusan berisiko diajukan ke Policy Engine.
            request = request_action(
                db, settings, agent_actor(moderator), risk_level_code=intent.risk_level,
                action_type=intent.action_type, summary=f"Keputusan rapat: {item[:300]}", mission=mission,
                payload={"meeting_id": str(meeting.id)},
            )
            record.update(status="blocked" if request.status == "blocked" else "waiting_approval",
                          action_request_id=str(request.id))
        out.append(record)
    db.commit()
    return out


def _write(brain: BrainService, db: Session, actor: BrainActor, path: str, content: str, message: str) -> str:
    for _ in range(3):
        try:
            try:
                base = brain.read_note(db, path).content_hash
            except BrainNotFound:
                base = None
            brain.write_note(db, actor, path, content, base_hash=base, message=message)
            return path
        except BrainConflict:
            continue
    return ""


def _write_minutes(
    db: Session, settings: Settings, meeting: Meeting, people: list[AiEmployee], turns: list[MeetingTurn],
    moderator: AiEmployee,
) -> None:
    day = _now().astimezone(_tz(settings)).date().isoformat()
    short = str(meeting.id)[:8]
    mission = db.get(Mission, meeting.mission_id) if meeting.mission_id else None
    brain = BrainService(settings)
    actor = BrainActor("agent", moderator.code)
    mission_line = f"mission: {mission.slug}\n" if mission else ""
    decisions = "\n".join(
        f"- [{d['risk_level']}] {d['text']} — "
        + ({"recorded": "dicatat", "waiting_approval": "menunggu approval Manager",
            "blocked": "diblokir Policy Engine"}[d["status"]])
        for d in meeting.decisions
    ) or "- (tidak ada keputusan)"
    transcript = "\n\n".join(
        f"**R{t.round if t.round <= meeting.max_rounds else 'ringkasan'} · {t.speaker_label}** "
        f"({t.provider}/{t.model}): {t.text}" for t in turns
    )
    try:
        meeting.minutes_path = _write(
            brain, db, actor, f"07-daily/{day}-rapat-{short}.md",
            "---\ntype: daily\n" + mission_line + "tags: [meeting, notulen]\n---\n\n"
            f"# Notulen rapat — {meeting.agenda[:120]}\n\n"
            f"- Dipanggil oleh: {meeting.called_by_label}\n"
            f"- Peserta: {', '.join(employee_label(p) for p in people)}\n"
            f"- Ronde: {meeting.rounds_done}/{meeting.max_rounds} · token: {meeting.tokens}\n\n"
            f"## Ringkasan\n\n{meeting.summary}\n\n## Keputusan\n\n{decisions}\n\n"
            f"## Transkrip\n\n{transcript}\n",
            f"notulen rapat {short}",
        )
        meeting.decisions_path = _write(
            brain, db, actor, f"04-decisions/{day}-rapat-{short}.md",
            "---\ntype: decision\n" + mission_line + "tags: [meeting]\n---\n\n"
            f"# Keputusan rapat — {meeting.agenda[:120]}\n\n{decisions}\n\n"
            f"Keputusan R3–R5 tidak dijalankan otomatis: diajukan ke Approval Center.\n"
            f"Notulen: [[{meeting.minutes_path.removesuffix('.md')}]]\n",
            f"keputusan rapat {short}",
        )
    except Exception:  # noqa: BLE001
        log.exception("Notulen rapat gagal ditulis ke Brain")
    db.commit()


def meeting_out(db: Session, meeting: Meeting, *, with_turns: bool = True) -> dict[str, Any]:
    parts = _participants(db, meeting)
    out: dict[str, Any] = {
        "id": str(meeting.id),
        "mission_id": str(meeting.mission_id) if meeting.mission_id else None,
        "agenda": meeting.agenda,
        "status": meeting.status,
        "max_rounds": meeting.max_rounds,
        "rounds_done": meeting.rounds_done,
        "called_by_label": meeting.called_by_label,
        "summary": meeting.summary,
        "decisions": meeting.decisions,
        "minutes_path": meeting.minutes_path,
        "decisions_path": meeting.decisions_path,
        "tokens": meeting.tokens,
        "cost": float(meeting.cost or 0),
        "last_error": meeting.last_error,
        "created_at": meeting.created_at.isoformat() if meeting.created_at else None,
        "finished_at": meeting.finished_at.isoformat() if meeting.finished_at else None,
        "participants": [
            {"id": str(e.id), "code": e.code, "name": e.name, "title": e.title, "provider": e.provider,
             "mock": budget.is_mock("llm", e.provider)}
            for _, e in parts
        ],
    }
    if with_turns:
        out["turns"] = [
            {"round": t.round, "employee_id": str(t.employee_id) if t.employee_id else None,
             "speaker": t.speaker_label, "text": t.text, "provider": t.provider, "model": t.model,
             "tokens": t.tokens, "created_at": t.created_at.isoformat() if t.created_at else None}
            for t in db.scalars(select(MeetingTurn).where(MeetingTurn.meeting_id == meeting.id)
                                .order_by(MeetingTurn.created_at))
        ]
    return out


def list_meetings(db: Session, *, mission_id: uuid.UUID | None = None, limit: int = 20) -> list[Meeting]:
    q = select(Meeting).order_by(Meeting.created_at.desc()).limit(limit)
    if mission_id is not None:
        q = q.where(Meeting.mission_id == mission_id)
    return list(db.scalars(q))


# ---------------------------------------------------------------------------- daily standup


def run_standup(
    db: Session, settings: Settings, *, day: date | None = None, mission_id: uuid.UUID | None = None
) -> dict[str, Any]:
    """Standup harian dari data runtime (bukan LLM). Idempotent per (hari, employee)."""
    tz = _tz(settings)
    day = day or _now().astimezone(tz).date()
    until = datetime.combine(day + timedelta(days=1), datetime.min.time(), tz).astimezone(UTC)
    since = until - timedelta(days=1) - timedelta(days=1)  # "kemarin" s.d. akhir hari ini
    q = select(AiEmployee).where(AiEmployee.status != "disabled", AiEmployee.mission_id.is_not(None))
    q = q.join(Mission, Mission.id == AiEmployee.mission_id).where(Mission.status.in_(("running", "paused")))
    if mission_id is not None:
        q = q.where(AiEmployee.mission_id == mission_id)
    employees = list(db.scalars(q.order_by(AiEmployee.mission_id, AiEmployee.title)))
    reports: list[dict[str, Any]] = []
    for e in employees:
        done = list(db.scalars(
            select(Task.title).join(TaskRun, TaskRun.task_id == Task.id)
            .where(TaskRun.employee_id == e.id, TaskRun.status == "succeeded",
                   TaskRun.finished_at >= since, TaskRun.finished_at < until).distinct().limit(5)
        ))
        todo = list(db.scalars(
            select(Task.title).where(Task.assignee_id == e.id,
                                     Task.status.in_(("todo", "assigned", "in_progress", "waiting")))
            .order_by(Task.created_at).limit(5)
        ))
        blocked = list(db.execute(
            select(Task.title, TaskRun.status, TaskRun.last_error).join(Task, Task.id == TaskRun.task_id)
            .where(TaskRun.employee_id == e.id, TaskRun.status.in_(("failed", "paused", "waiting_approval")),
                   TaskRun.updated_at >= since).limit(5)
        ))
        row = {
            "yesterday": "; ".join(done) or "Tidak ada tugas selesai.",
            "today": "; ".join(todo) or "Tidak ada tugas terbuka.",
            "blockers": "; ".join(f"{t} ({s}{': ' + err[:80] if err else ''})" for t, s, err in blocked)
            or "Tidak ada.",
        }
        stmt = pg_insert(StandupReport).values(id=uuid.uuid4(), day=day, employee_id=e.id,
                                               mission_id=e.mission_id, **row)
        db.execute(stmt.on_conflict_do_update(constraint="uq_standup_reports_day_employee",
                                              set_={k: stmt.excluded[k] for k in row}))
        reports.append({"employee_id": str(e.id), "name": e.name, "title": e.title,
                        "mission_id": str(e.mission_id), **row})
    db.commit()
    path = ""
    if reports:
        lines = "\n".join(
            f"### {r['name']} — {r['title']}\n- Kemarin: {r['yesterday']}\n- Hari ini: {r['today']}\n"
            f"- Hambatan: {r['blockers']}\n" for r in reports
        )
        brain = BrainService(settings)
        suffix = f"-{str(mission_id)[:8]}" if mission_id else ""
        path = _write(
            brain, db, BrainActor("agent", OPS_CODE), f"07-daily/{day.isoformat()}-standup{suffix}.md",
            "---\ntype: daily\ntags: [standup]\n---\n\n"
            f"# Daily Standup — {day.isoformat()}\n\n"
            "_Disusun dari data runtime (tugas & task run), bukan dari LLM._\n\n" + lines,
            "daily standup",
        )
        db.execute(
            StandupReport.__table__.update()
            .where(StandupReport.day == day, StandupReport.employee_id.in_([e.id for e in employees]))
            .values(brain_path=path)
        )
        db.commit()
        emit(db, "standup.completed", f"Daily standup {day.isoformat()}: {len(reports)} AI Employee",
             mission_id=mission_id, actor_label="AI Operations Manager", data={"brain_path": path})
    return {"day": day.isoformat(), "reports": reports, "brain_path": path, "method": "runtime-data"}


def standup_reports(db: Session, *, day: date, mission_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    q = (select(StandupReport, AiEmployee).join(AiEmployee, AiEmployee.id == StandupReport.employee_id)
         .where(StandupReport.day == day).order_by(AiEmployee.title))
    if mission_id is not None:
        q = q.where(StandupReport.mission_id == mission_id)
    return [
        {"employee_id": str(e.id), "name": e.name, "title": e.title,
         "mission_id": str(r.mission_id) if r.mission_id else None, "yesterday": r.yesterday,
         "today": r.today,
         "blockers": r.blockers, "brain_path": r.brain_path}
        for r, e in db.execute(q).all()
    ]


# ---------------------------------------------------------------------------- office editor

AVATARS = tuple(f"a{i}" for i in range(1, 13))
MAX_ROOMS = 24


def _validate_layout(rooms: list[dict[str, Any]], desks: dict[str, Any]) -> tuple[list[dict[str, Any]], dict]:
    if len(rooms) > MAX_ROOMS:
        raise ValidationFailed(f"Maksimal {MAX_ROOMS} ruangan per lantai.")
    clean_rooms: list[dict[str, Any]] = []
    keys: set[str] = set()
    for room in rooms:
        key = str(room.get("key", "")).strip()[:40]
        name = str(room.get("name", "")).strip()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", key) or key in keys:
            raise ValidationFailed("Kunci ruangan harus unik (huruf kecil, angka, '-').")
        if not 1 <= len(name) <= 60:
            raise ValidationFailed("Nama ruangan 1–60 karakter.")
        keys.add(key)
        dept = room.get("department_id")
        if dept is not None:
            try:
                dept = str(uuid.UUID(str(dept)))
            except ValueError as exc:
                raise ValidationFailed("department_id ruangan tidak valid.") from exc
        clean_rooms.append({"key": key, "name": name, "department_id": dept})
    clean_desks: dict[str, Any] = {}
    for emp_id, desk in (desks or {}).items():
        try:
            uuid.UUID(str(emp_id))
        except ValueError as exc:
            raise ValidationFailed("ID employee pada meja tidak valid.") from exc
        room = str(desk.get("room", ""))
        avatar = str(desk.get("avatar", "a1"))
        if not keys or room not in keys:
            raise ValidationFailed("Meja harus berada di ruangan yang ada.")
        if avatar not in AVATARS:
            raise ValidationFailed("Avatar harus salah satu avatar bawaan (aset orisinal).")
        clean_desks[str(emp_id)] = {"room": room, "avatar": avatar}
    return clean_rooms, clean_desks


def get_layout(db: Session, floor: str) -> dict[str, Any]:
    row = db.scalar(select(OfficeLayout).where(OfficeLayout.floor == floor))
    if row is None:
        return {"floor": floor, "rooms": [], "desks": {}, "version": 0, "updated_by_label": "",
                "custom": False, "avatars": list(AVATARS)}
    return {"floor": row.floor, "rooms": row.rooms, "desks": row.desks, "version": row.version,
            "updated_by_label": row.updated_by_label, "custom": True, "avatars": list(AVATARS)}


def save_layout(
    db: Session, actor: PolicyActor, floor: str, *, rooms: list[dict[str, Any]], desks: dict[str, Any],
    base_version: int, context: RequestContext | None = None,
) -> dict[str, Any]:
    require_human(actor, "missions:manage", "office.layout.update", resource_type="office_layout",
                  context=context)
    mission_id: uuid.UUID | None = None
    if floor != "executive":
        try:
            mission_id = uuid.UUID(floor)
        except ValueError as exc:
            raise ValidationFailed("Lantai harus 'executive' atau ID misi.") from exc
        if db.get(Mission, mission_id) is None:
            raise NotFoundError("Misi tidak ditemukan.")
    clean_rooms, clean_desks = _validate_layout(rooms, desks)
    row = db.scalar(select(OfficeLayout).where(OfficeLayout.floor == floor).with_for_update())
    current = row.version if row else 0
    if current != base_version:
        raise ConflictError("Tata letak sudah diubah orang lain. Muat ulang sebelum menyimpan.")
    if row is None:
        row = OfficeLayout(floor=floor, mission_id=mission_id, rooms=clean_rooms, desks=clean_desks,
                           version=1, updated_by_label=actor.label)
        db.add(row)
    else:
        row.rooms, row.desks, row.version = clean_rooms, clean_desks, current + 1
        row.updated_by_label = actor.label
    db.commit()
    audit(actor, "office.layout.update", resource_type="office_layout", resource_id=floor,
          details={"rooms": len(clean_rooms), "desks": len(clean_desks), "version": row.version},
          context=context)
    return get_layout(db, floor)


def reset_layout(db: Session, actor: PolicyActor, floor: str, context: RequestContext | None = None) -> dict:
    require_human(actor, "missions:manage", "office.layout.reset", resource_type="office_layout",
                  context=context)
    row = db.scalar(select(OfficeLayout).where(OfficeLayout.floor == floor))
    if row is not None:
        db.delete(row)
        db.commit()
        audit(actor, "office.layout.reset", resource_type="office_layout", resource_id=floor, context=context)
    return get_layout(db, floor)


# ---------------------------------------------------------------------------- replay


def replay(
    db: Session, *, since: datetime, until: datetime | None = None, mission_id: uuid.UUID | None = None,
    limit: int = 2000,
) -> dict[str, Any]:
    until = until or _now()
    if until <= since:
        raise ValidationFailed("Rentang waktu replay tidak valid.")
    if until - since > timedelta(days=7):
        raise ValidationFailed("Replay maksimal 7 hari sekali putar.")
    q = select(OfficeEvent).where(OfficeEvent.created_at >= since, OfficeEvent.created_at < until)
    if mission_id is not None:
        q = q.where(OfficeEvent.mission_id == mission_id)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(OfficeEvent.created_at).limit(max(1, min(limit, 5000))))
    events = [
        {"id": str(e.id), "type": e.type, "level": e.level, "message": e.message,
         "mission_id": str(e.mission_id) if e.mission_id else None,
         "employee_id": str(e.employee_id) if e.employee_id else None,
         "actor_label": e.actor_label, "created_at": e.created_at.isoformat(), "data": e.data}
        for e in rows
    ]
    return {"since": since.isoformat(), "until": until.isoformat(), "total": int(total), "events": events,
            "truncated": total > len(events)}
