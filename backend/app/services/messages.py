"""Talk to Employee: Manager mengirim instruksi ke AI Employee lewat chat.

* Pesan masuk ke INBOX tugas aktif agent; runtime membacanya pada langkah kerja berikutnya.
* Pesan dicatat di Brain (catatan tugas, atau catatan agent bila tidak ada tugas aktif) dan audit log.
* Instruksi TETAP tunduk pada Policy Engine: perintah seperti "upload sekarang" tidak dijalankan
  langsung — agent mengajukannya sebagai ActionRequest sehingga masuk Approval Center.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import AiEmployee, EmployeeMessage, Mission, Task, TaskRun
from backend.app.models.orchestration import ACTIVE_RUN_STATUSES
from backend.app.realtime.events import emit
from backend.app.services import budget
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.brain.service import BrainActor, BrainConflict, BrainNotFound, BrainService
from backend.app.services.errors import ConflictError, ValidationFailed
from backend.app.services.llm import chat_model, record_billed_failure
from backend.app.services.orchestration import agent_actor, employee_label
from backend.app.services.policy import PolicyActor, request_action
from brain_engine.security.secret_scanner import scan_text
from integrations.llm.chat import ProviderError, ProviderUnavailable

MAX_MESSAGE_CHARS = 2000


@dataclass(frozen=True)
class Intent:
    risk_level: str
    action_type: str
    label: str


#: Instruksi yang berarti tindakan berisiko → wajib lewat Policy Engine (bukan dijalankan dari chat).
RISKY_INTENTS: tuple[tuple[re.Pattern[str], Intent], ...] = (
    (
        re.compile(r"\b(upload|unggah|publish|publikasi\w*|posting|terbitkan|tayangkan)\b", re.I),
        Intent("R3", "content.publish", "publikasi konten"),
    ),
    (
        re.compile(r"\b(deploy|rilis\w*|go[- ]live)\b", re.I),
        Intent("R3", "web.deploy", "deploy publik"),
    ),
    (
        re.compile(r"\b(hapus|delete|drop|musnahkan)\b", re.I),
        Intent("R4", "data.delete", "penghapusan data"),
    ),
    (
        re.compile(r"\b(bayar|beli|transfer|top[- ]?up|langganan|subscribe)\b", re.I),
        Intent("R5", "finance.spend", "pengeluaran uang"),
    ),
)


def classify(body: str) -> Intent | None:
    for pattern, intent in RISKY_INTENTS:
        if pattern.search(body):
            return intent
    return None


def _active_task(db: Session, employee: AiEmployee) -> Task | None:
    run = db.scalar(
        select(TaskRun)
        .where(TaskRun.employee_id == employee.id, TaskRun.status.in_(ACTIVE_RUN_STATUSES))
        .order_by(TaskRun.created_at.desc())
    )
    if run is not None:
        return db.get(Task, run.task_id)
    return db.scalar(
        select(Task)
        .where(Task.assignee_id == employee.id, Task.status.in_(("in_progress", "waiting", "assigned")))
        .order_by(Task.priority, Task.created_at)
    )


def list_messages(db: Session, employee: AiEmployee, limit: int = 50) -> list[EmployeeMessage]:
    rows = db.scalars(
        select(EmployeeMessage)
        .where(EmployeeMessage.employee_id == employee.id)
        .order_by(EmployeeMessage.created_at.desc())
        .limit(max(1, min(limit, 200)))
    )
    return list(reversed(list(rows)))


def _log_to_brain(
    db: Session, settings: Settings, actor: PolicyActor, employee: AiEmployee, task: Task | None, text: str
) -> str:
    path = task.brain_path if task else employee.brain_path
    brain = BrainService(settings)
    for _ in range(3):
        try:
            doc = brain.read_note(db, path)
        except BrainNotFound:
            return "missing"
        try:
            brain.write_note(
                db,
                BrainActor(kind="human", label=actor.label, user_id=actor.user_id),
                path,
                doc.content.rstrip("\n") + "\n\n" + text.strip() + "\n",
                base_hash=doc.content_hash,
                message=f"pesan Manager ke {employee.code}",
            )
            return path
        except BrainConflict:
            continue
        except Exception:  # noqa: BLE001
            return "failed"
    return "failed"


def send_message(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    employee: AiEmployee,
    body: str,
    *,
    task_id: uuid.UUID | None = None,
    context: RequestContext | None = None,
) -> tuple[EmployeeMessage, EmployeeMessage]:
    require_human(
        actor,
        "missions:manage",
        "employee.message",
        resource_type="ai_employee",
        resource_id=employee.id,
        context=context,
    )
    text = body.strip()
    if not text:
        raise ValidationFailed("Pesan tidak boleh kosong.")
    if len(text) > MAX_MESSAGE_CHARS:
        raise ValidationFailed(f"Pesan maksimal {MAX_MESSAGE_CHARS} karakter.")
    if scan_text(text, settings.secret_values()):
        raise ValidationFailed(
            "Pesan tampak berisi rahasia (API key/token). Jangan kirim rahasia lewat chat."
        )
    if employee.status == "disabled":
        raise ConflictError(f"{employee.name} sedang nonaktif.")
    if task_id is not None:
        task = db.get(Task, task_id)
        if task is None or task.assignee_id != employee.id:
            raise ValidationFailed("Tugas tersebut bukan milik AI Employee ini.")
    else:
        task = _active_task(db, employee)
    mission = db.get(Mission, employee.mission_id) if employee.mission_id else None

    intent = classify(text)
    instruction = EmployeeMessage(
        id=uuid.uuid4(),
        employee_id=employee.id,
        mission_id=employee.mission_id,
        task_id=task.id if task else None,
        kind="instruction",
        status="queued",
        sender_label=actor.label[:128],
        sender_user_id=actor.user_id,
        body=text,
        risk_level=intent.risk_level if intent else "R0",
    )
    db.add(instruction)
    db.flush()

    if intent is not None:
        # Agent TIDAK menjalankan perintah ini; diajukan ke Policy Engine atas nama agent.
        request = request_action(
            db,
            settings,
            agent_actor(employee),
            risk_level_code=intent.risk_level,
            action_type=intent.action_type,
            summary=f"Instruksi chat Manager ke {employee.name}: {text[:300]}",
            mission=mission,
            payload={"message_id": str(instruction.id), "task_id": str(task.id) if task else None},
            context=context,
        )
        instruction.action_request_id = request.id
        if request.status == "blocked":
            instruction.status = "blocked"
            reply_text = (
                f"Saya tidak dapat menjalankan {intent.label} ({intent.risk_level}): Policy Engine memblokir "
                f"tindakan ini. Alasan: {request.policy_reason}"
            )
        else:
            instruction.status = "escalated"
            reply_text = (
                f"Instruksi ini termasuk {intent.label} ({intent.risk_level}). Sesuai Policy Engine "
                "saya tidak menjalankannya langsung dari chat — permintaan sudah masuk Approval Center "
                "untuk direview. "
                "Catatan: eksekusi publikasi/deploy nyata belum tersedia di versi ini."
            )
    else:
        mission_row = db.get(Mission, employee.mission_id) if employee.mission_id else None
        verdict = budget.check(
            db, settings, provider=employee.provider, mission=mission_row, employee=employee
        )
        try:
            if not verdict.ok:
                raise ProviderUnavailable(verdict.reason)
            result = chat_model(settings, employee.provider, employee.model).generate(
                system=employee.system_prompt, prompt=text, purpose="reply", subject=text[:120]
            )
            reply_text = result.text
            budget.record_safely(
                db,
                kind="llm",
                provider=employee.provider,
                model=employee.model,
                purpose="reply",
                mission_id=employee.mission_id,
                employee_id=employee.id,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                cost=result.cost,
            )
        except ProviderError as exc:
            reply_text = f"(Balasan otomatis tidak tersedia: {exc}) Pesan tetap masuk inbox tugas."
            record_billed_failure(
                db,
                exc,
                provider=employee.provider,
                model=employee.model,
                purpose="reply",
                mission_id=employee.mission_id,
                employee_id=employee.id,
            )
        if task is None:
            reply_text += " Saat ini saya tidak punya tugas aktif; pesan disimpan untuk tugas berikutnya."

    reply = EmployeeMessage(
        id=uuid.uuid4(),
        employee_id=employee.id,
        mission_id=employee.mission_id,
        task_id=task.id if task else None,
        kind="reply",
        status="sent",
        sender_label=employee_label(employee)[:128],
        body=reply_text[:4000],
        risk_level=instruction.risk_level,
        action_request_id=instruction.action_request_id,
    )
    db.add(reply)
    db.commit()

    stamp = datetime.now(UTC)
    brain_path = _log_to_brain(
        db,
        settings,
        actor,
        employee,
        task,
        f"### Pesan Manager → {employee.name}\n\n_{stamp:%Y-%m-%d %H:%M} UTC · {actor.label} · "
        f"status: {instruction.status}_\n\n> {text}\n\nBalasan: {reply_text}",
    )
    audit(
        actor,
        "employee.message",
        resource_type="ai_employee",
        resource_id=employee.id,
        details={
            "message_id": str(instruction.id),
            "task": str(task.id) if task else None,
            "status": instruction.status,
            "risk_level": instruction.risk_level,
            "brain_note": brain_path,
        },
        context=context,
    )
    emit(
        db,
        "message.received",
        f"Manager → {employee.name}: {text[:160]}",
        level="warn" if instruction.status in ("escalated", "blocked") else "info",
        mission_id=employee.mission_id,
        task_id=task.id if task else None,
        employee_id=employee.id,
        actor_label=actor.label,
        data={"message_id": str(instruction.id), "status": instruction.status},
    )
    emit(
        db,
        "message.replied",
        f"{employee.name}: {reply_text[:200]}",
        mission_id=employee.mission_id,
        task_id=task.id if task else None,
        employee_id=employee.id,
        actor_label=employee_label(employee),
        data={"message_id": str(reply.id)},
    )
    return instruction, reply
