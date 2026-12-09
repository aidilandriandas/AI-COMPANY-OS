"""Orkestrasi tugas: Policy Engine → antrean → LangGraph runtime (checkpoint PostgreSQL) → write-back Brain.

Aturan utama:
* Setiap run dievaluasi Policy Engine. Tugas berisiko yang butuh approval menunggu di Approval Center
  (`waiting_approval`) dan baru masuk antrean setelah Manager menyetujui.
* Sebelum SETIAP langkah, runtime memeriksa ulang Kill Switch, status misi, status agent, dan
  permintaan jeda. Provider/model dibaca ulang dari profil agent per langkah, sehingga penggantian
  provider di tengah tugas langsung berlaku tanpa kehilangan konteks (checkpoint + Brain).
* Setelah setiap langkah, agent menulis ringkasan ke catatan tugas di Brain (§5.3 write-back);
  langkah terakhir menulis handoff note.
* Gagal → retry otomatis dengan backoff sampai `max_attempts`, lalu `failed` (Manager dapat Retry
  dan run dilanjutkan dari checkpoint terakhir, bukan dari awal).
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.orchestrator.runtime import (
    PauseRequested,
    RunState,
    StopRequested,
    checkpoint_outputs,
    open_checkpointer,
    run_graph,
)
from ai_engine.orchestrator.steps import StepDef, max_attempts_for_stage, steps_for_stage, with_produce_step
from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import (
    ActionRequest,
    AiEmployee,
    ArtifactVersion,
    EmployeeMessage,
    Mission,
    Task,
    TaskRun,
)
from backend.app.models.orchestration import ACTIVE_RUN_STATUSES
from backend.app.realtime.events import emit
from backend.app.services import budget, content, run_queue
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.brain.context import build_context
from backend.app.services.brain.service import BrainActor, BrainConflict, BrainNotFound, BrainService
from backend.app.services.errors import ConflictError, ValidationFailed
from backend.app.services.llm import chat_model, record_billed_failure
from backend.app.services.policy import PolicyActor, evaluate, request_action
from integrations.llm.chat import ProviderError, ProviderUnavailable
from integrations.media.ffmpeg import MediaToolMissing

log = logging.getLogger("aicos.orchestration")

#: Kait uji: dipanggil sebelum setiap langkah (mensimulasikan crash/gangguan provider di tes).
FaultHook = Callable[[TaskRun, StepDef], None]
fault_hook: FaultHook | None = None


def _now() -> datetime:
    return datetime.now(UTC)


def agent_actor(employee: AiEmployee) -> PolicyActor:
    return PolicyActor(kind="agent", label=f"{employee.name} ({employee.title})"[:128])


def employee_label(employee: AiEmployee | None) -> str:
    return f"{employee.name} ({employee.title})" if employee else "-"


def stage_of(mission: Mission, stage_key: str) -> dict[str, Any] | None:
    return next((s for s in mission.workflow or [] if s.get("key") == stage_key), None)


def active_run(db: Session, task_id: uuid.UUID) -> TaskRun | None:
    return db.scalar(
        select(TaskRun).where(TaskRun.task_id == task_id, TaskRun.status.in_(ACTIVE_RUN_STATUSES))
    )


def _refresh_employee_idle(db: Session, employee: AiEmployee | None, message: str) -> None:
    """Agent kembali idle hanya bila tidak punya run lain yang sedang berjalan."""
    if employee is None or employee.status == "disabled":
        return
    busy = db.scalar(
        select(TaskRun.id).where(
            TaskRun.employee_id == employee.id, TaskRun.status.in_(("running", "pausing"))
        )
    )
    if busy is None:
        employee.status = "idle"
        employee.status_message = message[:500]


# ---------------------------------------------------------------------------- start


def _start(
    db: Session,
    settings: Settings,
    task: Task,
    *,
    requested_by: str,
    auto_continue: bool,
    context: RequestContext | None = None,
) -> TaskRun:
    mission = db.get(Mission, task.mission_id)
    assert mission is not None
    if mission.status != "running":
        raise ConflictError(
            f"Misi '{mission.name}' berstatus '{mission.status}'. Tugas hanya dijalankan saat misi running."
        )
    if task.status != "assigned" or task.assignee is None:
        raise ConflictError(
            "Hanya tugas berstatus 'assigned' (sudah punya AI Employee) yang dapat dijalankan."
            if task.assignee is not None
            else "Tugas belum ditugaskan ke AI Employee."
        )
    employee = task.assignee
    if employee.status == "disabled":
        raise ConflictError(f"{employee.name} sedang nonaktif.")
    if active_run(db, task.id) is not None:
        raise ConflictError("Tugas ini sudah punya run yang aktif.")
    decision = evaluate(db, settings, risk_level_code=task.risk_level, mission=mission)
    if decision.outcome == "blocked":
        raise ConflictError(f"Policy Engine menolak: {decision.reason_text}", policy=decision.outcome)
    stage = stage_of(mission, task.stage)
    steps = steps_for_stage(stage)
    if content.is_production_task(task):
        version = db.get(ArtifactVersion, task.artifact_version_id)
        if version is None or version.status != "producing":
            raise ConflictError("Versi konten untuk tugas ini tidak sedang diproduksi.")
        steps = with_produce_step(steps)
    run = TaskRun(
        id=uuid.uuid4(),
        task_id=task.id,
        mission_id=mission.id,
        employee_id=employee.id,
        status="queued",
        steps=steps,
        max_attempts=max_attempts_for_stage(stage),
        auto_continue=auto_continue,
        provider=employee.provider,
        model=employee.model,
        requested_by_label=requested_by[:128],
        queued_at=_now(),
    )
    db.add(run)
    db.flush()
    if decision.outcome == "requires_approval":
        request = request_action(
            db,
            settings,
            agent_actor(employee),
            risk_level_code=task.risk_level,
            action_type="task.run",
            summary=f"{employee.name} meminta izin menjalankan tugas {task.risk_level}: {task.title}",
            mission=mission,
            payload={"task_id": str(task.id), "run_id": str(run.id), "stage": task.stage},
            context=context,
        )
        run.status = "waiting_approval"
        run.action_request_id = request.id
        task.status = "waiting"
        if employee.status not in ("working",):
            employee.status = "waiting"
            employee.status_message = f"Menunggu approval Manager: {task.title}"[:500]
    else:
        task.status = "in_progress"
    db.commit()
    if run.status == "waiting_approval":
        emit(
            db,
            "approval.requested",
            f"{employee.name} menunggu approval Manager untuk '{task.title}' ({task.risk_level}).",
            level="warn",
            mission_id=mission.id,
            task_id=task.id,
            employee_id=employee.id,
            run_id=run.id,
            actor_label=employee_label(employee),
            data={"action_request_id": str(run.action_request_id), "risk_level": task.risk_level},
        )
    else:
        emit(
            db,
            "run.queued",
            f"Tugas '{task.title}' masuk antrean untuk {employee.name}.",
            mission_id=mission.id,
            task_id=task.id,
            employee_id=employee.id,
            run_id=run.id,
            actor_label=requested_by,
        )
        run_queue.enqueue_run(run.id)
    return run


def start_task(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    task: Task,
    *,
    context: RequestContext | None = None,
) -> TaskRun:
    require_human(
        actor, "missions:manage", "task.run", resource_type="task", resource_id=task.id, context=context
    )
    run = _start(db, settings, task, requested_by=actor.label, auto_continue=False, context=context)
    audit(
        actor,
        "task.run",
        resource_type="task_run",
        resource_id=run.id,
        details={"task": str(task.id), "status": run.status, "risk_level": task.risk_level},
        context=context,
    )
    return run


# ---------------------------------------------------------------------------- mission dispatch


def runnable_tasks(
    db: Session, mission: Mission, *, only_version: uuid.UUID | None = None, plain_only: bool = False
) -> list[Task]:
    """Tugas siap jalan: `assigned`, tanpa run aktif, dan semua tugas di tahap SEBELUMNYA sudah selesai."""
    order = {s.get("key"): i for i, s in enumerate(mission.workflow or [])}
    tasks = list(
        db.scalars(select(Task).where(Task.mission_id == mission.id).order_by(Task.priority, Task.created_at))
    )
    # Urutan tahap dihitung per kelompok: tugas biasa misi, dan tiap versi produksi konten sendiri-sendiri.
    pending: dict[uuid.UUID | None, list[int]] = {}
    for t in tasks:
        if t.stage in order and t.status not in ("done", "cancelled"):
            pending.setdefault(t.artifact_version_id, []).append(order[t.stage])
    result: list[Task] = []
    for task in tasks:
        if only_version is not None and task.artifact_version_id != only_version:
            continue
        if plain_only and task.artifact_version_id is not None:
            continue
        if task.status != "assigned" or task.assignee is None or task.assignee.status == "disabled":
            continue
        group = pending.get(task.artifact_version_id, [])
        if task.stage in order and any(i < order[task.stage] for i in group):
            continue
        if active_run(db, task.id) is not None:
            continue
        result.append(task)
    return result


def dispatch_mission(
    db: Session,
    settings: Settings,
    mission: Mission,
    *,
    requested_by: str,
    previous: TaskRun | None = None,
    only_version: uuid.UUID | None = None,
    plain_only: bool = False,
) -> list[TaskRun]:
    started: list[TaskRun] = []
    for task in runnable_tasks(db, mission, only_version=only_version, plain_only=plain_only):
        try:
            run = _start(db, settings, task, requested_by=requested_by, auto_continue=True)
        except (ConflictError, ValidationFailed) as exc:
            log.info("Tugas %s dilewati saat dispatch: %s", task.id, exc)
            db.rollback()
            continue
        started.append(run)
        if previous is not None and previous.employee_id and run.employee_id != previous.employee_id:
            source = db.get(AiEmployee, previous.employee_id)
            target = db.get(AiEmployee, run.employee_id) if run.employee_id else None
            emit(
                db,
                "task.handoff",
                f"Handoff: {source.name if source else '-'} → {target.name if target else '-'} "
                f"({task.title}).",
                mission_id=mission.id,
                task_id=task.id,
                employee_id=run.employee_id,
                run_id=run.id,
                actor_label=employee_label(source),
                data={
                    "from_employee_id": str(previous.employee_id),
                    "to_employee_id": str(run.employee_id),
                    "from_task_id": str(previous.task_id),
                    "handoff_note": previous.handoff_note[:500],
                },
            )
    return started


def run_mission(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    mission: Mission,
    *,
    context: RequestContext | None = None,
) -> list[TaskRun]:
    require_human(
        actor,
        "missions:manage",
        "mission.run",
        resource_type="mission",
        resource_id=mission.id,
        context=context,
    )
    if mission.status != "running":
        raise ConflictError(f"Misi berstatus '{mission.status}'. Jalankan hanya saat misi running.")
    started = dispatch_mission(db, settings, mission, requested_by=actor.label)
    audit(
        actor,
        "mission.run",
        resource_type="mission",
        resource_id=mission.id,
        details={"started": len(started)},
        context=context,
    )
    emit(
        db,
        "mission.run",
        f"Manager menjalankan misi '{mission.name}': {len(started)} tugas dimulai.",
        mission_id=mission.id,
        actor_label=actor.label,
        data={"started": len(started)},
    )
    return started


# ---------------------------------------------------------------------------- Brain write-back


def _append_task_note(
    db: Session, settings: Settings, employee: AiEmployee, task: Task, section: str
) -> None:
    """Tambahkan bagian ke catatan tugas (atas nama agent → trust: unverified). Wajib berhasil."""
    from backend.app.services.tasks import task_note

    brain = BrainService(settings)
    actor = BrainActor(kind="agent", label=employee.code)
    last_error: Exception | None = None
    for _ in range(3):
        try:
            doc = brain.read_note(db, task.brain_path)
            content, base = doc.content, doc.content_hash
        except BrainNotFound:
            mission = db.get(Mission, task.mission_id)
            assert mission is not None
            content, base = task_note(task, mission, employee), None
        try:
            brain.write_note(
                db,
                actor,
                task.brain_path,
                content.rstrip("\n") + "\n\n" + section.strip() + "\n",
                base_hash=base,
                message=f"write-back {employee.code}",
            )
            return
        except BrainConflict as exc:  # diedit bersamaan (mis. Obsidian) — baca ulang lalu coba lagi
            last_error = exc
    raise RuntimeError(f"Write-back Brain gagal: {last_error}")


# ---------------------------------------------------------------------------- step executor


class _StepRunner:
    def __init__(self, db: Session, settings: Settings, run_id: uuid.UUID) -> None:
        self.db = db
        self.settings = settings
        self.run_id = run_id

    def __call__(self, state: RunState, step: StepDef) -> dict[str, Any]:
        db = self.db
        db.expire_all()
        run = db.get(TaskRun, self.run_id)
        assert run is not None
        task = db.get(Task, run.task_id)
        mission = db.get(Mission, run.mission_id)
        employee = db.get(AiEmployee, run.employee_id) if run.employee_id else None
        assert task is not None and mission is not None
        if employee is None:
            raise StopRequested("AI Employee untuk tugas ini sudah tidak ada.")
        # --- pemeriksaan sebelum setiap langkah
        if run.status == "pausing":
            raise PauseRequested()
        if employee.status == "disabled":
            raise StopRequested(f"{employee.name} dinonaktifkan Manager.")
        decision = evaluate(db, self.settings, risk_level_code=task.risk_level, mission=mission)
        if decision.outcome == "blocked":
            raise StopRequested(decision.reason_text)
        if fault_hook is not None:
            fault_hook(run, step)

        outputs = list(state.get("outputs") or [])
        index = len(outputs)
        provider, model = employee.provider, employee.model
        # Budget Engine: pekerjaan berbiaya yang belum dimulai tidak dijalankan bila batas tercapai.
        # Provider MOCK / alat lokal gratis selalu lolos (tidak berbiaya).
        verdict = budget.check(
            db,
            self.settings,
            provider=provider,
            mission=mission,
            employee=employee,
            artifact_version_id=task.artifact_version_id,
        )
        if not verdict.ok:
            db.commit()  # simpan notifikasi
            raise StopRequested(verdict.reason)
        llm = chat_model(self.settings, provider, model)  # konfigurasi salah → ProviderUnavailable
        previous_provider = (outputs[-1]["provider"], outputs[-1]["model"]) if outputs else None
        switched = previous_provider is not None and previous_provider != (provider, model)

        run.current_step = step["key"]
        run.heartbeat_at = _now()
        employee.status = "working"
        employee.status_message = f"{step['name']}: {task.title}"[:500]
        db.commit()
        emit(
            db,
            "run.step",
            f"{employee.name} — {step['name']}: {task.title}",
            mission_id=mission.id,
            task_id=task.id,
            employee_id=employee.id,
            run_id=run.id,
            actor_label=employee_label(employee),
            data={
                "step": step["key"],
                "step_name": step["name"],
                "index": index,
                "total": len(run.steps),
                "provider": provider,
                "model": model,
            },
        )
        if switched:
            assert previous_provider is not None
            emit(
                db,
                "provider.switched",
                f"{employee.name} melanjutkan '{task.title}' dengan {provider}/{model} "
                f"(sebelumnya {previous_provider[0]}/{previous_provider[1]}) dari checkpoint + Brain.",
                level="warn",
                mission_id=mission.id,
                task_id=task.id,
                employee_id=employee.id,
                run_id=run.id,
                actor_label=employee_label(employee),
                data={"from": "/".join(previous_provider), "to": f"{provider}/{model}"},
            )

        tokens = 0
        inbox_count = 0
        if step["kind"] == "context":
            built = build_context(
                db,
                self.settings,
                agent=employee.code,
                mission=mission.slug,
                task_path=task.brain_path,
                query=task.title,
                record=True,
                purpose="task_run",
                provider=provider,
                model=model,
            )
            notes = sum(len(s.items) for s in built.sections)
            tokens = built.token_estimate
            summary = (
                f"Konteks Brain dibaca: {notes} catatan dari {len(built.sections)} bagian "
                f"(~{built.token_estimate} token), snapshot {str(built.snapshot_id)[:8]}."
            )
        elif step["kind"] == "llm":
            inbox = list(
                db.scalars(
                    select(EmployeeMessage)
                    .where(
                        EmployeeMessage.employee_id == employee.id,
                        EmployeeMessage.kind == "instruction",
                        EmployeeMessage.status == "queued",
                        (EmployeeMessage.task_id == task.id) | EmployeeMessage.task_id.is_(None),
                    )
                    .order_by(EmployeeMessage.created_at)
                )
            )
            inbox_count = len(inbox)
            history = "\n".join(f"- {o['name']}: {o['summary']}" for o in outputs)
            instructions = "\n".join(f"- Manager: {m.body}" for m in inbox)
            prompt = (
                f"Tugas: {task.title}\n{task.description}\n\nLangkah sebelumnya:\n{history or '-'}"
                f"\n\nInstruksi Manager (inbox):\n{instructions or '-'}"
            )
            try:
                result = llm.generate(
                    system=employee.system_prompt, prompt=prompt, purpose=step["purpose"], subject=task.title
                )
            except ProviderError as exc:
                record_billed_failure(
                    db,
                    exc,
                    provider=provider,
                    model=model,
                    purpose=step["purpose"],
                    mission_id=mission.id,
                    employee_id=employee.id,
                    run_id=run.id,
                    artifact_version_id=task.artifact_version_id,
                )
                db.commit()
                raise
            tokens = result.input_tokens + result.output_tokens
            budget.record_safely(
                db,
                kind="llm",
                provider=provider,
                model=model,
                purpose=step["purpose"],
                mission_id=mission.id,
                employee_id=employee.id,
                run_id=run.id,
                artifact_version_id=task.artifact_version_id,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                cost=result.cost,
            )
            summary = result.text
            if inbox:
                summary += f"\n(Instruksi Manager dibaca: {inbox_count}.)"
                for message in inbox:
                    message.status = "consumed"
                    message.consumed_at = _now()
        elif step["kind"] == "tool":
            if content.is_production_task(task):
                summary = content.produce_step(db, self.settings, task, employee)
            else:
                summary = "Tidak ada alat produksi untuk tugas ini (bukan tugas Content Factory)."
        else:  # handoff
            summary = self._handoff_note(db, mission, task, employee, outputs)
            run.handoff_note = summary

        if switched:
            summary = (
                f"[Ganti provider: {previous_provider[0]}/{previous_provider[1]} → {provider}/{model}; "  # type: ignore[index]
                f"dilanjutkan dari checkpoint langkah {index} + Brain] " + summary
            )
        at = _now()
        heading = (
            "## Handoff note" if step["kind"] == "handoff" else f"### Langkah {index + 1} — {step['name']}"
        )
        _append_task_note(
            db,
            self.settings,
            employee,
            task,
            f"{heading}\n\n_{at:%Y-%m-%d %H:%M} UTC · {employee.name} · {provider}/{model} · "
            f"percobaan {run.attempt}_\n\n{summary}",
        )
        run = db.get(TaskRun, self.run_id)
        assert run is not None
        run.step_index = index + 1
        run.provider, run.model = provider, model
        run.heartbeat_at = _now()
        db.commit()
        return {
            "step": step["key"],
            "name": step["name"],
            "kind": step["kind"],
            "provider": provider,
            "model": model,
            "summary": summary[:4000],
            "tokens": tokens,
            "inbox": inbox_count,
            "attempt": run.attempt,
            "at": at.isoformat(),
        }

    def _handoff_note(
        self, db: Session, mission: Mission, task: Task, employee: AiEmployee, outputs: list[dict[str, Any]]
    ) -> str:
        order = [s.get("key") for s in mission.workflow or []]
        next_tasks: list[Task] = []
        if task.stage in order:
            later = order[order.index(task.stage) + 1 :]
            for key in later:
                next_tasks = list(
                    db.scalars(
                        select(Task).where(
                            Task.mission_id == mission.id, Task.stage == key, Task.status == "assigned"
                        )
                    )
                )
                if next_tasks:
                    break
        done = "\n".join(f"- {o['name']} ({o['provider']}/{o['model']})" for o in outputs) or "-"
        nxt = (
            "\n".join(
                f"- {t.title} → {t.assignee.name if t.assignee else 'belum ditugaskan'}" for t in next_tasks
            )
            or "- Tidak ada tugas lanjutan yang menunggu (cek Mission Center)."
        )
        return (
            f"**Yang sudah dilakukan** ({employee.name}):\n{done}\n\n"
            f"**Langkah berikutnya:**\n{nxt}\n\n"
            f"**File relevan:** [[{task.brain_path.removesuffix('.md')}]]\n\n"
            "_Semua keluaran dibuat provider MOCK — belum ada hasil model sungguhan._"
        )


# ---------------------------------------------------------------------------- execute


def _claim(db: Session, settings: Settings, run_id: uuid.UUID) -> TaskRun | None:
    # FOR NO KEY UPDATE (key_share=True), bukan FOR UPDATE: transaksi pembuat run masih memegang kunci
    # FOR KEY SHARE dari FK `office_events.run_id` (event handoff) sesaat setelah run diantrekan. FOR UPDATE
    # SKIP LOCKED akan melewati run itu sehingga tertinggal `queued` selamanya; NO KEY UPDATE tidak bentrok.
    run = db.scalar(
        select(TaskRun)
        .where(TaskRun.id == run_id)
        .with_for_update(skip_locked=True, of=TaskRun, key_share=True)
    )
    if run is None:
        return None
    stale_before = _now() - timedelta(seconds=settings.orchestrator_stale_run_seconds)
    if run.status == "queued" or (
        run.status == "running" and (run.heartbeat_at is None or run.heartbeat_at < stale_before)
    ):
        run.status = "running"
        run.attempt += 1
        run.started_at = run.started_at or _now()
        run.heartbeat_at = _now()
        run.last_error = ""
        task = db.get(Task, run.task_id)
        if task is not None:
            task.status = "in_progress"
        db.commit()
        return run
    db.rollback()
    return None


def execute_run(run_id: uuid.UUID, *, settings: Settings | None = None) -> str:
    """Dipanggil worker. Mengklaim run `queued`, menjalankan/melanjutkan graph, lalu mencatat hasilnya."""
    settings = settings or get_settings()
    with get_session_factory()() as db:
        run = _claim(db, settings, run_id)
        if run is None:
            current = db.get(TaskRun, run_id)
            return current.status if current else "missing"
        task = db.get(Task, run.task_id)
        employee = db.get(AiEmployee, run.employee_id) if run.employee_id else None
        assert task is not None
        emit(
            db,
            "run.started",
            f"{employee.name if employee else '-'} mulai mengerjakan '{task.title}' "
            f"(percobaan {run.attempt}/{run.max_attempts}"
            + (f", lanjut dari langkah {run.step_index + 1}" if run.step_index else "")
            + ").",
            mission_id=run.mission_id,
            task_id=task.id,
            employee_id=run.employee_id,
            run_id=run.id,
            actor_label=employee_label(employee),
            data={"attempt": run.attempt, "resume_from": run.step_index},
        )
        try:
            with open_checkpointer(settings.database_url) as saver:
                run_graph(saver, str(run.id), list(run.steps), _StepRunner(db, settings, run.id))
        except PauseRequested:
            db.rollback()
            return _finish_paused(db, run_id, "Dijeda Manager.")
        except StopRequested as exc:
            db.rollback()
            return _finish_paused(db, run_id, str(exc), level="warn")
        except Exception as exc:  # noqa: BLE001 — semua error dicatat & ditangani (retry / failed)
            db.rollback()
            log.warning("Run %s gagal: %s", run_id, exc)
            return _handle_failure(db, settings, run_id, exc)
        return _finish_success(db, settings, run_id)


def _finish_paused(db: Session, run_id: uuid.UUID, reason: str, *, level: str = "info") -> str:
    run = db.get(TaskRun, run_id)
    assert run is not None
    task = db.get(Task, run.task_id)
    employee = db.get(AiEmployee, run.employee_id) if run.employee_id else None
    run.status = "paused"
    run.current_step = ""
    run.last_error = "" if level == "info" else reason[:2000]
    if task is not None:
        task.status = "waiting"
    db.flush()
    _refresh_employee_idle(db, employee, f"Dijeda: {task.title if task else ''}")
    if employee is not None and employee.status == "idle" and reason.startswith("Menunggu budget"):
        employee.status = "waiting"  # AI Office: ikon jam pasir (menunggu budget)
        employee.status_message = reason[:500]
    db.commit()
    emit(
        db,
        "run.paused",
        f"Run '{task.title if task else run_id}' dijeda setelah langkah {run.step_index}: {reason}",
        level=level,
        mission_id=run.mission_id,
        task_id=run.task_id,
        employee_id=run.employee_id,
        run_id=run.id,
        actor_label=employee_label(employee),
        data={"step_index": run.step_index, "reason": reason[:300]},
    )
    return run.status


def _handle_failure(db: Session, settings: Settings, run_id: uuid.UUID, exc: Exception) -> str:
    run = db.get(TaskRun, run_id)
    assert run is not None
    task = db.get(Task, run.task_id)
    employee = db.get(AiEmployee, run.employee_id) if run.employee_id else None
    message = f"{type(exc).__name__}: {exc}"[:2000]
    permanent = isinstance(exc, (ProviderUnavailable, MediaToolMissing))
    run.last_error = message
    run.current_step = ""
    run.heartbeat_at = _now()
    if not permanent and run.attempt < run.max_attempts:
        run.status = "queued"
        run.queued_at = _now()
        delay = settings.orchestrator_retry_backoff_seconds * (2 ** (run.attempt - 1))
        db.flush()
        _refresh_employee_idle(db, employee, f"Menunggu retry: {task.title if task else ''}")
        db.commit()
        emit(
            db,
            "run.retry",
            f"'{task.title if task else run_id}' gagal ({message[:160]}). Retry {run.attempt + 1}/"
            f"{run.max_attempts} dalam {delay:.0f} detik — dilanjutkan dari checkpoint.",
            level="warn",
            mission_id=run.mission_id,
            task_id=run.task_id,
            employee_id=run.employee_id,
            run_id=run.id,
            actor_label=employee_label(employee),
            data={"attempt": run.attempt, "delay_seconds": delay, "error": message[:300]},
        )
        run_queue.enqueue_run(run.id, delay=delay)
        return run.status
    run.status = "failed"
    run.finished_at = _now()
    if task is not None:
        task.status = "failed"
        content.on_task_failed(db, task, message)
    if employee is not None and employee.status != "disabled":
        employee.status = "error"
        employee.status_message = f"Gagal: {task.title if task else ''} — {message[:200]}"[:500]
    db.commit()
    emit(
        db,
        "run.failed",
        f"'{task.title if task else run_id}' GAGAL setelah {run.attempt} percobaan: {message[:200]}",
        level="error",
        mission_id=run.mission_id,
        task_id=run.task_id,
        employee_id=run.employee_id,
        run_id=run.id,
        actor_label=employee_label(employee),
        data={"attempt": run.attempt, "error": message[:300], "permanent": permanent},
    )
    audit(
        agent_actor(employee) if employee else PolicyActor(kind="system", label="runtime"),
        "task.fail",
        "failure",
        resource_type="task_run",
        resource_id=run.id,
        details={"error": message[:300], "attempts": run.attempt},
    )
    return run.status


def _finish_success(db: Session, settings: Settings, run_id: uuid.UUID) -> str:
    run = db.get(TaskRun, run_id)
    assert run is not None
    task = db.get(Task, run.task_id)
    employee = db.get(AiEmployee, run.employee_id) if run.employee_id else None
    mission = db.get(Mission, run.mission_id)
    assert task is not None and mission is not None
    run.status = "succeeded"
    run.finished_at = _now()
    run.current_step = ""
    task.status = "done"
    task.completed_at = _now()
    db.flush()
    _refresh_employee_idle(db, employee, f"Selesai: {task.title}")
    db.commit()
    emit(
        db,
        "run.succeeded",
        f"{employee.name if employee else '-'} menyelesaikan '{task.title}'. Handoff note ditulis ke Brain.",
        mission_id=mission.id,
        task_id=task.id,
        employee_id=run.employee_id,
        run_id=run.id,
        actor_label=employee_label(employee),
        data={"steps": run.step_index, "provider": run.provider, "model": run.model},
    )
    audit(
        agent_actor(employee) if employee else PolicyActor(kind="system", label="runtime"),
        "task.complete",
        resource_type="task_run",
        resource_id=run.id,
        details={"task": str(task.id), "steps": run.step_index, "provider": run.provider},
    )
    if run.auto_continue and mission.status == "running":
        # Lanjut otomatis HANYA di kelompok yang sama: versi produksi konten yang sama, atau tugas biasa misi.
        dispatch_mission(
            db,
            settings,
            mission,
            requested_by="Operations Manager",
            previous=run,
            only_version=task.artifact_version_id,
            plain_only=task.artifact_version_id is None,
        )
    return run.status


# ---------------------------------------------------------------------------- Manager controls


def _control(
    db: Session,
    actor: PolicyActor,
    run: TaskRun,
    action: str,
    allowed: tuple[str, ...],
    context: RequestContext | None,
) -> tuple[Task, AiEmployee | None]:
    require_human(
        actor,
        "missions:manage",
        f"task_run.{action}",
        resource_type="task_run",
        resource_id=run.id,
        context=context,
    )
    if run.status not in allowed:
        raise ConflictError(f"Run berstatus '{run.status}' tidak dapat di-{action}.", status=run.status)
    task = db.get(Task, run.task_id)
    assert task is not None
    employee = db.get(AiEmployee, run.employee_id) if run.employee_id else None
    return task, employee


def _after_control(
    db: Session,
    actor: PolicyActor,
    run: TaskRun,
    action: str,
    message: str,
    context: RequestContext | None,
    *,
    level: str = "info",
) -> None:
    audit(
        actor,
        f"task_run.{action}",
        resource_type="task_run",
        resource_id=run.id,
        details={"status": run.status},
        context=context,
    )
    emit(
        db,
        f"run.{action}",
        message,
        level=level,
        mission_id=run.mission_id,
        task_id=run.task_id,
        employee_id=run.employee_id,
        run_id=run.id,
        actor_label=actor.label,
        data={"status": run.status},
    )


def pause_run(
    db: Session, actor: PolicyActor, run: TaskRun, *, context: RequestContext | None = None
) -> TaskRun:
    task, employee = _control(db, actor, run, "pause", ("queued", "running"), context)
    if run.status == "running":
        run.status = "pausing"  # dihentikan runtime sebelum langkah berikutnya
        msg = f"Manager meminta jeda '{task.title}' — berhenti setelah langkah yang sedang berjalan."
    else:
        run.status = "paused"
        task.status = "waiting"
        msg = f"Manager menjeda '{task.title}' sebelum dimulai."
    db.commit()
    _after_control(db, actor, run, "pause_requested" if run.status == "pausing" else "pause", msg, context)
    return run


def resume_run(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    run: TaskRun,
    *,
    context: RequestContext | None = None,
) -> TaskRun:
    task, employee = _control(db, actor, run, "resume", ("paused", "pausing"), context)
    if run.status == "pausing":  # jeda belum sempat berlaku — batalkan permintaan jeda saja
        run.status = "running"
        db.commit()
        _after_control(db, actor, run, "resume", f"Permintaan jeda '{task.title}' dibatalkan.", context)
        return run
    mission = db.get(Mission, run.mission_id)
    decision = evaluate(db, settings, risk_level_code=task.risk_level, mission=mission)
    if decision.outcome == "blocked":
        raise ConflictError(f"Belum dapat dilanjutkan: {decision.reason_text}")
    if employee is not None and employee.status == "disabled":
        raise ConflictError(f"{employee.name} nonaktif. Aktifkan dulu sebelum melanjutkan.")
    run.status = "queued"
    run.queued_at = _now()
    run.last_error = ""
    task.status = "in_progress"
    db.commit()
    _after_control(
        db,
        actor,
        run,
        "resume",
        f"Manager melanjutkan '{task.title}' dari langkah {run.step_index + 1}.",
        context,
    )
    run_queue.enqueue_run(run.id)
    return run


def retry_run(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    run: TaskRun,
    *,
    context: RequestContext | None = None,
) -> TaskRun:
    task, employee = _control(db, actor, run, "retry", ("failed",), context)
    mission = db.get(Mission, run.mission_id)
    decision = evaluate(db, settings, risk_level_code=task.risk_level, mission=mission)
    if decision.outcome == "blocked":
        raise ConflictError(f"Belum dapat di-retry: {decision.reason_text}")
    if active_run(db, task.id) is not None:
        raise ConflictError("Tugas ini sudah punya run lain yang aktif.")
    if employee is not None and employee.status == "disabled":
        raise ConflictError(f"{employee.name} nonaktif. Aktifkan dulu sebelum retry.")
    run.status = "queued"
    run.attempt = 0  # jatah percobaan baru; langkah yang sudah selesai tetap dari checkpoint
    run.finished_at = None
    run.queued_at = _now()
    task.status = "in_progress"
    content.on_task_retried(db, task)
    if employee is not None and employee.status == "error":
        employee.status = "idle"
        employee.status_message = f"Retry dijadwalkan: {task.title}"[:500]
    db.commit()
    _after_control(
        db,
        actor,
        run,
        "retry",
        f"Manager me-retry '{task.title}' dari langkah {run.step_index + 1}.",
        context,
    )
    run_queue.enqueue_run(run.id)
    return run


def cancel_run(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    run: TaskRun,
    *,
    context: RequestContext | None = None,
) -> TaskRun:
    task, employee = _control(
        db, actor, run, "cancel", ("queued", "paused", "waiting_approval", "failed"), context
    )
    if run.action_request_id is not None:
        request = db.get(ActionRequest, run.action_request_id)
        if request is not None and request.status == "pending":
            request.status = "cancelled"
            request.decision_note = "Run dibatalkan Manager."
    run.status = "cancelled"
    run.finished_at = _now()
    task.status = "assigned"  # dapat dijalankan ulang dari awal
    db.flush()
    if employee is not None and employee.status in ("waiting", "error"):
        _refresh_employee_idle(db, employee, f"Run dibatalkan: {task.title}")
    db.commit()
    _delete_checkpoint(settings, run.id)
    _after_control(
        db, actor, run, "cancel", f"Manager membatalkan run '{task.title}'.", context, level="warn"
    )
    return run


def _delete_checkpoint(settings: Settings, run_id: uuid.UUID) -> None:
    try:
        with open_checkpointer(settings.database_url) as saver:
            saver.delete_thread(str(run_id))
    except Exception:  # noqa: BLE001
        log.warning("Checkpoint run %s tidak dapat dihapus", run_id)


def on_action_decided(db: Session, settings: Settings, request: ActionRequest, actor: PolicyActor) -> None:
    """Dipanggil setelah Manager memutuskan ActionRequest: lanjutkan atau batalkan run yang menunggu."""
    run = db.scalar(
        select(TaskRun).where(TaskRun.action_request_id == request.id, TaskRun.status == "waiting_approval")
    )
    if run is None:
        return
    task = db.get(Task, run.task_id)
    employee = db.get(AiEmployee, run.employee_id) if run.employee_id else None
    assert task is not None
    if request.status == "approved":
        run.status = "queued"
        run.queued_at = _now()
        task.status = "in_progress"
        if employee is not None and employee.status == "waiting":
            employee.status = "idle"
            employee.status_message = f"Approval diterima: {task.title}"[:500]
        db.commit()
        emit(
            db,
            "approval.granted",
            f"Manager menyetujui '{task.title}'. Tugas masuk antrean.",
            mission_id=run.mission_id,
            task_id=task.id,
            employee_id=run.employee_id,
            run_id=run.id,
            actor_label=actor.label,
        )
        run_queue.enqueue_run(run.id)
    elif request.status == "rejected":
        run.status = "cancelled"
        run.finished_at = _now()
        run.last_error = f"Ditolak Manager: {request.decision_note}"[:2000]
        task.status = "assigned"
        db.flush()
        if employee is not None and employee.status == "waiting":
            _refresh_employee_idle(db, employee, f"Ditolak Manager: {task.title}")
        db.commit()
        emit(
            db,
            "approval.rejected",
            f"Manager menolak '{task.title}'. Run dibatalkan.",
            level="warn",
            mission_id=run.mission_id,
            task_id=task.id,
            employee_id=run.employee_id,
            run_id=run.id,
            actor_label=actor.label,
        )


def pause_employee_runs(db: Session, employee: AiEmployee, reason: str) -> int:
    """Saat agent dinonaktifkan: run berjalan diminta berhenti, run antre dijeda."""
    count = 0
    for run in db.scalars(
        select(TaskRun).where(TaskRun.employee_id == employee.id, TaskRun.status.in_(("queued", "running")))
    ):
        run.status = "pausing" if run.status == "running" else "paused"
        run.last_error = reason[:2000]
        count += 1
    db.commit()
    return count


def recover_stale_runs(db: Session, settings: Settings, *, stale_seconds: float | None = None) -> int:
    """Run `running` tanpa heartbeat (worker crash / API restart) dimasukkan ulang ke antrean.

    Dilanjutkan dari checkpoint terakhir — langkah yang sudah selesai tidak diulang.
    """
    seconds = settings.orchestrator_stale_run_seconds if stale_seconds is None else stale_seconds
    stale_before = _now() - timedelta(seconds=seconds)
    runs = list(
        db.scalars(
            select(TaskRun).where(
                TaskRun.status.in_(("running", "pausing")),
                (TaskRun.heartbeat_at.is_(None)) | (TaskRun.heartbeat_at < stale_before),
            )
        )
    )
    queued_orphans = list(
        db.scalars(select(TaskRun).where(TaskRun.status == "queued", TaskRun.queued_at < stale_before))
    )
    for run in runs:
        run.status = "paused" if run.status == "pausing" else "queued"
        run.queued_at = _now()
        if run.employee is not None and run.employee.status == "working":
            run.employee.status = "idle"
            run.employee.status_message = "Dipulihkan setelah worker berhenti."
    db.commit()
    for run in runs:
        emit(
            db,
            "run.recovered",
            f"Run '{run.task.title}' dipulihkan setelah worker berhenti — lanjut dari langkah "
            f"{run.step_index + 1}.",
            level="warn",
            mission_id=run.mission_id,
            task_id=run.task_id,
            employee_id=run.employee_id,
            run_id=run.id,
            actor_label="Operations Manager",
        )
        if run.status == "queued":
            run_queue.enqueue_run(run.id)
    for run in queued_orphans:  # pesan antrean hilang (mis. broker sempat mati)
        run_queue.enqueue_run(run.id)
    return len(runs) + len(queued_orphans)


def run_outputs(settings: Settings, run: TaskRun) -> list[dict[str, Any]]:
    try:
        with open_checkpointer(settings.database_url) as saver:
            return checkpoint_outputs(saver, str(run.id))
    except Exception:  # noqa: BLE001
        return []


def record_provider_change(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    employee: AiEmployee,
    before: tuple[str, str],
    *,
    context: RequestContext | None = None,
) -> None:
    """§5.3.5: penggantian provider dicatat di Decision Log Brain + Activity Feed."""
    after = (employee.provider, employee.model)
    if before == after:
        return
    active = db.scalar(
        select(TaskRun).where(TaskRun.employee_id == employee.id, TaskRun.status.in_(ACTIVE_RUN_STATUSES))
    )
    stamp = _now()
    path = f"04-decisions/{stamp:%Y-%m-%d}-provider-{employee.code}-{stamp:%H%M%S}.md"
    content = f"""---
type: decision
agent: {employee.code}
tags: [decision, provider]
---

# Ganti provider: {employee.name} ({employee.title})

- Waktu: {stamp:%Y-%m-%d %H:%M} UTC
- Dari: `{before[0]}/{before[1]}` → Ke: `{after[0]}/{after[1]}`
- Diputuskan oleh: {actor.label}
- Tugas aktif saat diganti: {"ya — dilanjutkan dari checkpoint + Brain" if active else "tidak ada"}

Memori agent tetap di [[{employee.brain_path.removesuffix(".md")}]]; tidak ada data yang hilang.
"""
    try:
        BrainService(settings).write_note(
            db,
            BrainActor(kind="human", label=actor.label, user_id=actor.user_id),
            path,
            content,
            base_hash=None,
            message=f"ganti provider {employee.code}",
            context=context,
        )
    except Exception:  # noqa: BLE001 — log keputusan gagal tidak membatalkan perubahan profil
        log.warning("Decision log ganti provider %s gagal ditulis", employee.code)
    emit(
        db,
        "employee.provider_changed",
        f"Provider {employee.name} diganti: {before[0]}/{before[1]} → {after[0]}/{after[1]}"
        + (" (tugas aktif dilanjutkan dari checkpoint)." if active else "."),
        mission_id=employee.mission_id,
        employee_id=employee.id,
        actor_label=actor.label,
        data={"from": "/".join(before), "to": "/".join(after), "decision_note": path},
    )
