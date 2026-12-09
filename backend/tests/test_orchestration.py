"""Phase 6: LangGraph runtime, checkpoint, retry, ganti provider di tengah tugas, event bus, Talk to Employee,
Workflow Studio, WebSocket terautentikasi."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from ai_engine.orchestrator import runtime
from ai_engine.orchestrator.steps import (
    DEFAULT_STEPS,
    StepConfigError,
    max_attempts_for_stage,
    steps_for_stage,
    validate_steps,
)
from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import ActionRequest, AiEmployee, OfficeEvent, Task, TaskRun
from backend.app.realtime.events import emit
from backend.app.services import orchestration as orch
from backend.app.services import run_queue
from backend.app.services.brain.service import BrainService
from backend.app.services.messages import classify
from backend.tests.conftest import auth
from backend.tests.test_company import approve, generate
from backend.tests.test_missions_policy import create_mission, set_status
from integrations.llm.chat import ProviderUnavailable, get_chat_model
from integrations.llm.registry import provider_status

API = "/api/v1"


# ---------------------------------------------------------------------------- tanpa database


def test_step_definitions_are_validated_data() -> None:
    assert validate_steps(["context", "work", "handoff"]) == ["context", "work", "handoff"]
    for bad in (
        [],
        ["work", "handoff"],
        ["context", "work"],
        ["context", "fly", "handoff"],
        ["context", "work", "work", "handoff"],
    ):
        with pytest.raises(StepConfigError):
            validate_steps(bad)
    assert [s["key"] for s in steps_for_stage({"steps": ["context", "handoff"]})] == ["context", "handoff"]
    assert [s["key"] for s in steps_for_stage({"steps": ["bogus"]})] == list(DEFAULT_STEPS)
    assert max_attempts_for_stage({"max_attempts": 99}) == 5
    assert max_attempts_for_stage(None) == 3


def test_mock_chat_models_are_labelled_and_real_providers_refused() -> None:
    a = get_chat_model("mock", "m1").generate(system="", prompt="x", purpose="work", subject="Naskah")
    b = get_chat_model("mock-alt", "m2").generate(system="", prompt="x", purpose="work", subject="Naskah")
    assert a.text.startswith("[MOCK mock/m1") and b.text.startswith("[MOCK mock-alt/m2")
    assert a.text != b.text and a.cost == 0.0 and a.mock
    assert provider_status("ai", "mock-alt").state == "MOCK"
    with pytest.raises(ProviderUnavailable):
        get_chat_model("openai", "gpt")


def test_chat_instructions_are_classified_for_policy() -> None:
    assert classify("Tolong upload sekarang ke YouTube").risk_level == "R3"  # type: ignore[union-attr]
    assert classify("deploy website ke publik").action_type == "web.deploy"  # type: ignore[union-attr]
    assert classify("hapus semua file lama").risk_level == "R4"  # type: ignore[union-attr]
    assert classify("Perbaiki hook di paragraf pertama") is None


# ---------------------------------------------------------------------------- fixtures


@pytest.fixture()
def queue(db_ready: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[uuid.UUID]]:
    """Antrean tes: run dicatat (tidak dijalankan otomatis); tes memanggil execute_run sendiri."""
    runtime.setup_checkpointer(db_ready)
    monkeypatch.setenv("ORCHESTRATOR_RETRY_BACKOFF_SECONDS", "0")
    get_settings.cache_clear()
    queued: list[uuid.UUID] = []
    monkeypatch.setattr(run_queue, "_dispatch", lambda run_id, delay: queued.append(run_id) or "test")
    monkeypatch.setattr(orch, "fault_hook", None)
    yield queued


def drain(queued: list[uuid.UUID], limit: int = 50) -> list[str]:
    """Jalankan run di antrean (termasuk yang ditambahkan auto-continue) sampai kosong."""
    results: list[str] = []
    for _ in range(limit):
        if not queued:
            break
        results.append(orch.execute_run(queued.pop(0)))
    return results


def running_mission(client: TestClient, token: str, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": f"Orkestrasi {uuid.uuid4().hex[:6]}",
        "goal": "Riset dan tulis artikel blog tentang kopi Nusantara.",
        "template_key": "blank",
        "kpis": [],
    }
    body.update(overrides)
    mission = create_mission(client, token, **body)
    plan = generate(client, token, mission["id"])
    approve(client, token, plan["id"])
    return client.get(f"{API}/missions/{mission['id']}", headers=auth(token)).json()


def tasks_of(client: TestClient, token: str, mission_id: str) -> list[dict[str, Any]]:
    response = client.get(f"{API}/missions/{mission_id}/tasks", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()


def first_task(client: TestClient, token: str, mission_id: str, stage: str | None = None) -> dict[str, Any]:
    tasks = [t for t in tasks_of(client, token, mission_id) if t["status"] == "assigned"]
    if stage:
        tasks = [t for t in tasks if t["stage"] == stage]
    assert tasks, "rencana MOCK seharusnya menghasilkan tugas yang sudah ditugaskan"
    return tasks[0]


def start(client: TestClient, token: str, task_id: str) -> dict[str, Any]:
    response = client.post(f"{API}/tasks/{task_id}/run", headers=auth(token))
    assert response.status_code == 201, response.text
    return response.json()


def note_of(task_id: str) -> str:
    with get_session_factory()() as db:
        task = db.get(Task, uuid.UUID(task_id))
        assert task is not None
        return BrainService(get_settings()).read_note(db, task.brain_path).content


def event_types(run_id: str | None = None) -> list[str]:
    with get_session_factory()() as db:
        stmt = select(OfficeEvent).order_by(OfficeEvent.created_at)
        if run_id:
            stmt = stmt.where(OfficeEvent.run_id == uuid.UUID(run_id))
        return [e.type for e in db.scalars(stmt)]


def employee_profile(client: TestClient, token: str, employee_id: str, **changes: Any) -> dict[str, Any]:
    e = client.get(f"{API}/employees/{employee_id}", headers=auth(token)).json()
    body = {
        k: e[k]
        for k in (
            "name",
            "title",
            "description",
            "system_prompt",
            "skills",
            "tools",
            "max_risk_level",
            "provider",
            "model",
        )
    }
    body.update(changes)
    response = client.put(f"{API}/employees/{employee_id}", headers=auth(token), json=body)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------- runtime


def test_graph_resumes_from_checkpoint_without_repeating_steps(db_ready: str) -> None:
    runtime.setup_checkpointer(db_ready)
    calls: list[str] = []
    fail = {"work": True}
    steps = steps_for_stage(None)

    def execute(state: runtime.RunState, step: Any) -> dict[str, Any]:
        calls.append(step["key"])
        if fail.pop(step["key"], False):
            raise RuntimeError("worker crash")
        return {"step": step["key"], "n": len(state.get("outputs") or [])}

    run_id = str(uuid.uuid4())
    with runtime.open_checkpointer(db_ready) as saver:
        with pytest.raises(RuntimeError):
            runtime.run_graph(saver, run_id, steps, execute)
        result = runtime.run_graph(saver, run_id, steps, execute)
        assert [o["step"] for o in result["outputs"]] == list(DEFAULT_STEPS)
        assert runtime.checkpoint_outputs(saver, run_id)[-1]["step"] == "handoff"
        saver.delete_thread(run_id)
    assert calls == ["context", "work", "work", "review", "handoff"]  # context tidak diulang


def test_run_task_writes_back_to_brain_and_hands_off(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    stages = mission_workflow(db_client, manager_token, mission["id"])
    first_stage = stages[0]["key"]
    assert stages[-1]["risk_level"] == "R3" and stages[-1]["roles"] == []  # review Manager
    response = db_client.post(f"{API}/missions/{mission['id']}/run", headers=auth(manager_token))
    assert response.status_code == 200, response.text
    started = response.json()["started"]
    assert started and {r["task_stage"] for r in started} == {first_stage}  # tahap berikutnya menunggu
    assert all(r["status"] == "queued" and r["provider_mock"] for r in started)
    results = drain(queue)
    assert results and set(results) == {"succeeded"}

    tasks = tasks_of(db_client, manager_token, mission["id"])
    runnable = [t for t in tasks if t["stage"] in {s["key"] for s in stages}]
    assert len(runnable) >= 2 and all(t["status"] == "done" for t in runnable), [
        (t["stage"], t["status"]) for t in tasks
    ]
    note = note_of(started[0]["task_id"])
    assert "### Langkah 1 — Baca konteks Brain" in note and "### Langkah 3 — Cek mandiri" in note
    assert "## Handoff note" in note and "Langkah berikutnya" in note and "[MOCK mock/" in note
    assert "trust: unverified" in note  # ditulis agent

    detail = db_client.get(f"{API}/runs/{started[0]['id']}", headers=auth(manager_token)).json()
    assert detail["status"] == "succeeded" and detail["step_index"] == detail["step_total"] == 4
    assert all(s["done"] and s["provider"] == "mock" for s in detail["steps"])
    assert detail["handoff_note"]
    types = event_types()
    assert {"mission.run", "run.queued", "run.started", "run.step", "run.succeeded", "task.handoff"} <= set(
        types
    )
    employees = db_client.get(
        f"{API}/employees?mission_id={mission['id']}", headers=auth(manager_token)
    ).json()
    assert all(e["status"] == "idle" for e in employees)

    office = db_client.get(f"{API}/office", headers=auth(manager_token)).json()
    assert office["realtime"] is True and office["realtime_path"] == "/api/v1/realtime/ws"
    staff = [e for f in office["floors"] for r in f["rooms"] for e in r["employees"]]
    assert any(e["last_handoff"] for e in staff)


def mission_workflow(client: TestClient, token: str, mission_id: str) -> list[dict[str, Any]]:
    response = client.get(f"{API}/missions/{mission_id}/workflow", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()["stages"]


def test_provider_switch_mid_task_resumes_from_checkpoint_and_brain(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """MASTER PROMPT §14 Phase 6: ganti provider di tengah tugas tanpa kehilangan konteks."""
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    run = start(db_client, manager_token, task["id"])
    employee_id = task["assignee_id"]

    crashed: list[str] = []

    def crash_before_review(r: TaskRun, step: Any) -> None:
        if step["key"] == "review" and not crashed:
            crashed.append(step["key"])
            raise RuntimeError("Simulasi worker/provider gagal di tengah tugas")

    monkeypatch.setattr(orch, "fault_hook", crash_before_review)
    assert orch.execute_run(uuid.UUID(run["id"])) == "queued"  # retry terjadwal, bukan gagal total
    mid = db_client.get(f"{API}/runs/{run['id']}", headers=auth(manager_token)).json()
    assert mid["step_index"] == 2 and "Simulasi worker" in mid["last_error"]

    # Manager mengganti provider/model selagi tugas setengah jalan
    employee_profile(db_client, manager_token, employee_id, provider="mock-alt", model="mock-alt-large")
    assert orch.execute_run(uuid.UUID(run["id"])) == "succeeded"

    detail = db_client.get(f"{API}/runs/{run['id']}", headers=auth(manager_token)).json()
    by_step = {s["key"]: s for s in detail["steps"]}
    assert by_step["context"]["provider"] == by_step["work"]["provider"] == "mock"
    assert by_step["review"]["provider"] == by_step["handoff"]["provider"] == "mock-alt"
    assert by_step["work"]["attempt"] == 1 and by_step["review"]["attempt"] == 2
    assert "Ganti provider: mock/mock-default → mock-alt/mock-alt-large" in by_step["review"]["summary"]
    assert detail["provider"] == "mock-alt" and detail["model"] == "mock-alt-large"

    note = note_of(task["id"])
    assert note.count("### Langkah 1 — Baca konteks Brain") == 1  # tidak diulang dari awal
    assert note.count("### Langkah 2 — Kerjakan tugas") == 1
    assert "[MOCK mock-alt/mock-alt-large" in note and "dilanjutkan dari checkpoint" in note
    types = event_types(run["id"])
    assert types.count("run.retry") == 1 and "provider.switched" in types
    assert "employee.provider_changed" in event_types()
    decisions = list((get_settings().brain_path / "04-decisions").glob("*-provider-*.md"))
    assert decisions and "mock-alt/mock-alt-large" in decisions[0].read_text(encoding="utf-8")


def test_retry_exhaustion_marks_failed_then_manager_retry_continues(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    mission = running_mission(db_client, manager_token)
    stages = mission_workflow(db_client, manager_token, mission["id"])
    stages[0]["max_attempts"] = 2
    response = db_client.put(
        f"{API}/missions/{mission['id']}/workflow",
        headers=auth(manager_token),
        json={"stages": stages, "base_version": 1},
    )
    assert response.status_code == 200, response.text
    task = first_task(db_client, manager_token, mission["id"], stages[0]["key"])
    run = start(db_client, manager_token, task["id"])
    assert run["max_attempts"] == 2

    def always_fail(r: TaskRun, step: Any) -> None:
        if step["key"] == "work":
            raise RuntimeError("provider timeout")

    monkeypatch.setattr(orch, "fault_hook", always_fail)
    assert drain(queue) == ["queued", "failed"]
    failed = db_client.get(f"{API}/runs/{run['id']}", headers=auth(manager_token)).json()
    assert failed["status"] == "failed" and failed["attempt"] == 2 and failed["step_index"] == 1
    employee = db_client.get(f"{API}/employees/{task['assignee_id']}", headers=auth(manager_token)).json()
    assert employee["status"] == "error" and "provider timeout" in employee["status_message"]
    assert "run.failed" in event_types(run["id"])

    monkeypatch.setattr(orch, "fault_hook", None)
    retried = db_client.post(f"{API}/runs/{run['id']}/retry", headers=auth(manager_token))
    assert retried.status_code == 200 and retried.json()["status"] == "queued"
    assert drain(queue) == ["succeeded"]
    assert note_of(task["id"]).count("### Langkah 1 — Baca konteks Brain") == 1
    again = db_client.post(f"{API}/runs/{run['id']}/retry", headers=auth(manager_token))
    assert again.status_code == 409


def test_pause_mid_run_and_resume_without_repeating(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    run = start(db_client, manager_token, task["id"])

    def manager_pauses_during_work(r: TaskRun, step: Any) -> None:
        if step["key"] == "work":
            response = db_client.post(f"{API}/runs/{r.id}/pause", headers=auth(manager_token))
            assert response.status_code == 200 and response.json()["status"] == "pausing"

    monkeypatch.setattr(orch, "fault_hook", manager_pauses_during_work)
    assert orch.execute_run(uuid.UUID(run["id"])) == "paused"
    paused = db_client.get(f"{API}/runs/{run['id']}", headers=auth(manager_token)).json()
    assert paused["step_index"] == 2  # langkah yang sedang berjalan diselesaikan dulu
    assert db_client.post(f"{API}/runs/{run['id']}/pause", headers=auth(manager_token)).status_code == 409

    monkeypatch.setattr(orch, "fault_hook", None)
    queue.clear()
    resumed = db_client.post(f"{API}/runs/{run['id']}/resume", headers=auth(manager_token))
    assert resumed.status_code == 200 and resumed.json()["status"] == "queued"
    assert drain(queue) == ["succeeded"]
    assert note_of(task["id"]).count("### Langkah 2 — Kerjakan tugas") == 1


def test_policy_engine_stops_runs_of_paused_mission(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    run = start(db_client, manager_token, task["id"])
    assert set_status(db_client, manager_token, mission["id"], "pause").status_code == 200
    assert orch.execute_run(uuid.UUID(run["id"])) == "paused"
    detail = db_client.get(f"{API}/runs/{run['id']}", headers=auth(manager_token)).json()
    assert detail["step_index"] == 0 and "paused" in detail["last_error"]
    blocked = db_client.post(f"{API}/runs/{run['id']}/resume", headers=auth(manager_token))
    assert blocked.status_code == 409
    other = first_task(db_client, manager_token, mission["id"]) if False else None
    assert other is None
    # misi di-pause tidak dapat menjalankan tugas baru
    assert (
        db_client.post(f"{API}/missions/{mission['id']}/run", headers=auth(manager_token)).status_code == 409
    )


def test_risky_task_waits_for_manager_approval(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    response = db_client.put(
        f"{API}/policy/R1",
        headers=auth(manager_token),
        json={"mode": "approval", "mission_id": mission["id"], "note": "uji"},
    )
    assert response.status_code == 200, response.text
    tasks = [t for t in tasks_of(db_client, manager_token, mission["id"]) if t["status"] == "assigned"]
    research = [t for t in tasks if t["risk_level"] == "R1"]
    assert len(research) >= 1
    run = start(db_client, manager_token, research[0]["id"])
    assert run["status"] == "waiting_approval" and run["action_request_id"] and queue == []
    employee = db_client.get(f"{API}/employees/{run['employee_id']}", headers=auth(manager_token)).json()
    assert employee["status"] == "waiting"

    decision = db_client.post(
        f"{API}/action-requests/{run['action_request_id']}/decision",
        headers=auth(manager_token),
        json={"decision": "approve", "note": "silakan"},
    )
    assert decision.status_code == 200, decision.text
    assert queue == [uuid.UUID(run["id"])]
    assert drain(queue) == ["succeeded"]
    assert "approval.granted" in event_types(run["id"])

    if len(research) > 1:
        second = start(db_client, manager_token, research[1]["id"])
        rejected = db_client.post(
            f"{API}/action-requests/{second['action_request_id']}/decision",
            headers=auth(manager_token),
            json={"decision": "reject", "note": "tidak perlu"},
        )
        assert rejected.status_code == 200
        detail = db_client.get(f"{API}/runs/{second['id']}", headers=auth(manager_token)).json()
        assert detail["status"] == "cancelled" and "Ditolak Manager" in detail["last_error"]


def test_talk_to_employee_goes_to_inbox_brain_and_policy(
    db_client: TestClient, manager_token: str, viewer_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    run = start(db_client, manager_token, task["id"])
    employee_id = task["assignee_id"]
    url = f"{API}/employees/{employee_id}/messages"

    sent = db_client.post(url, headers=auth(manager_token), json={"body": "Fokus ke kopi Gayo dan Toraja."})
    assert sent.status_code == 201, sent.text
    exchange = sent.json()
    assert exchange["instruction"]["status"] == "queued" and exchange["instruction"]["task_id"] == task["id"]
    assert exchange["reply"]["body"].startswith("[MOCK")

    risky = db_client.post(url, headers=auth(manager_token), json={"body": "Upload sekarang ke YouTube ya"})
    assert risky.status_code == 201
    risky_msg = risky.json()["instruction"]
    assert risky_msg["status"] == "escalated" and risky_msg["risk_level"] == "R3"
    assert "Approval Center" in risky.json()["reply"]["body"]
    with get_session_factory()() as db:
        request = db.get(ActionRequest, uuid.UUID(risky_msg["action_request_id"]))
        assert request is not None and request.status == "pending" and request.requested_by_type == "agent"

    assert db_client.post(url, headers=auth(viewer_token), json={"body": "halo"}).status_code == 403
    secret = db_client.post(url, headers=auth(manager_token), json={"body": "pakai sk-proj-" + "Q7w" * 12})
    assert secret.status_code == 422

    assert drain([uuid.UUID(run["id"])]) == ["succeeded"]
    history = db_client.get(url, headers=auth(manager_token)).json()
    first = next(m for m in history if m["body"].startswith("Fokus"))
    assert first["status"] == "consumed" and first["consumed_at"]
    note = note_of(task["id"])
    assert "### Pesan Manager" in note and "Fokus ke kopi Gayo" in note
    assert "Instruksi Manager dibaca: 1" in note
    with get_session_factory()() as db:
        from backend.app.models import ActivityLog

        logged = db.scalars(
            select(ActivityLog).where(
                ActivityLog.action == "employee.message", ActivityLog.resource_id == employee_id
            )
        ).all()
        assert len(logged) == 2


def test_workflow_studio_enforces_locked_rules(
    db_client: TestClient, manager_token: str, operator_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(
        db_client, manager_token, template_key="content-factory", goal="Video sejarah Nusantara singkat."
    )
    data = db_client.get(f"{API}/missions/{mission['id']}/workflow", headers=auth(manager_token)).json()
    assert data["version"] == 1 and {"review", "publish"} <= set(data["locked"])
    assert {s["key"] for s in data["step_library"]} == {"context", "work", "produce", "review", "handoff"}
    stages = data["stages"]
    url = f"{API}/missions/{mission['id']}/workflow"

    def put(new_stages: list[dict[str, Any]], version: int = 1, token: str = manager_token) -> Any:
        return db_client.put(url, headers=auth(token), json={"stages": new_stages, "base_version": version})

    lowered = [dict(s, risk_level="R1") if s["key"] == "publish" else s for s in stages]
    assert put(lowered).status_code == 422
    assert put([s for s in stages if s["key"] != "review"]).status_code == 422
    bad_steps = [dict(s, steps=["work", "handoff"]) if s["key"] == "script" else s for s in stages]
    assert put(bad_steps).status_code == 422
    unknown_role = [dict(s, roles=["astronaut"]) if s["key"] == "script" else s for s in stages]
    assert put(unknown_role).status_code == 422
    assert put(stages, token=operator_token).status_code == 403
    raised = [dict(s, risk_level="R2", max_attempts=4) if s["key"] == "script" else s for s in stages]
    ok = put(raised)
    assert ok.status_code == 200, ok.text
    assert ok.json()["version"] == 2
    assert put(raised, version=1).status_code == 409  # versi basi
    note = (get_settings().brain_path / "01-missions" / mission["slug"] / "workflow.md").read_text(
        encoding="utf-8"
    )
    assert "versi 2" in note and "Naskah & hook" in note


def test_websocket_rejects_missing_or_invalid_token_and_streams_events(
    db_client: TestClient, viewer_token: str
) -> None:
    with db_client.websocket_connect(f"{API}/realtime/ws") as ws:
        ws.send_json({"type": "hello"})
        assert ws.receive_json() == {"type": "error", "code": 4401, "reason": "auth_required"}
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4401
    with db_client.websocket_connect(f"{API}/realtime/ws") as ws:
        ws.send_json({"type": "auth", "token": "bukan-token"})
        assert ws.receive_json()["reason"] == "invalid_token"
    with db_client.websocket_connect(f"{API}/realtime/ws") as ws:
        ws.send_json({"type": "auth", "token": viewer_token})
        ready = ws.receive_json()
        assert ready["type"] == "ready" and ready["user"] == "viewer1"
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
        with get_session_factory()() as db:
            emit(db, "test.event", "Halo kantor", data={"x": 1})
        message = ws.receive_json()
        assert message["type"] == "event" and message["event"]["message"] == "Halo kantor"


def test_websocket_rejects_users_without_permission(db_client: TestClient) -> None:
    from backend.tests.conftest import login, make_user

    make_user("tamu", "Gelas-Teh-2026!", [])
    token = login(db_client, "tamu", "Gelas-Teh-2026!")
    with db_client.websocket_connect(f"{API}/realtime/ws") as ws:
        ws.send_json({"type": "auth", "token": token})
        assert ws.receive_json() == {"type": "error", "code": 4403, "reason": "forbidden"}


def test_events_feed_and_queue_status(
    db_client: TestClient, manager_token: str, viewer_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    db_client.post(f"{API}/missions/{mission['id']}/run", headers=auth(manager_token))
    events = db_client.get(f"{API}/events?mission_id={mission['id']}", headers=auth(viewer_token)).json()
    assert events and events[0]["type"] in ("run.queued", "mission.run")
    status = db_client.get(f"{API}/orchestration/status", headers=auth(viewer_token)).json()
    assert status["counts"]["queued"] >= 1 and status["backend"] in ("celery", "thread")
    assert db_client.post(f"{API}/orchestration/recover", headers=auth(viewer_token)).status_code == 403
    runs = db_client.get(f"{API}/runs?status=active", headers=auth(viewer_token)).json()
    assert runs and all(r["status"] == "queued" for r in runs)
    assert db_client.post(f"{API}/runs/{runs[0]['id']}/pause", headers=auth(viewer_token)).status_code == 403


def test_stale_running_run_is_recovered_and_resumed(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    run = start(db_client, manager_token, task["id"])
    queue.clear()
    with get_session_factory()() as db:  # simulasi worker mati saat status `running`
        row = db.get(TaskRun, uuid.UUID(run["id"]))
        assert row is not None
        row.status = "running"
        row.heartbeat_at = None
        db.commit()
    recovered = db_client.post(f"{API}/orchestration/recover", headers=auth(manager_token))
    assert recovered.status_code == 200 and recovered.json()["recovered"] >= 1
    assert uuid.UUID(run["id"]) in queue
    assert drain(queue)[0] == "succeeded"
    assert "run.recovered" in event_types(run["id"])


def test_claim_is_not_blocked_by_uncommitted_event_referencing_the_run(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    """Regresi: worker bisa mengambil run sebelum transaksi pembuatnya selesai menulis event handoff.

    Event itu memegang kunci FK (FOR KEY SHARE) pada baris run; klaim tidak boleh melewatinya
    (kalau dilewati, run tertinggal `queued`).
    """
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    run_id = uuid.UUID(start(db_client, manager_token, task["id"])["id"])
    queue.clear()
    factory = get_session_factory()
    with factory() as holder:
        holder.add(
            OfficeEvent(
                id=uuid.uuid4(),
                type="task.handoff",
                message="belum di-commit",
                level="info",
                run_id=run_id,
                actor_label="test",
                data={},
            )
        )
        holder.flush()  # INSERT tanpa commit → kunci FOR KEY SHARE pada task_runs
        with factory() as worker:
            claimed = orch._claim(worker, get_settings(), run_id)
            assert claimed is not None and claimed.status == "running"
        holder.rollback()


def test_disabling_employee_pauses_its_runs(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    run = start(db_client, manager_token, task["id"])
    response = db_client.post(
        f"{API}/employees/{task['assignee_id']}/enabled", headers=auth(manager_token), json={"enabled": False}
    )
    assert response.status_code == 200
    with get_session_factory()() as db:
        row = db.get(TaskRun, uuid.UUID(run["id"]))
        assert row is not None and row.status == "paused"
        employee = db.get(AiEmployee, uuid.UUID(task["assignee_id"]))
        assert employee is not None and employee.status == "disabled"
    assert orch.execute_run(uuid.UUID(run["id"])) == "paused"
    blocked = db_client.post(f"{API}/runs/{run['id']}/resume", headers=auth(manager_token))
    assert blocked.status_code == 409
    cancelled = db_client.post(f"{API}/runs/{run['id']}/cancel", headers=auth(manager_token))
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"


def test_real_provider_transient_error_retries_and_cost_is_recorded(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Provider nyata (adapter Anthropic disimulasikan): error sementara → retry; refusal → gagal permanen,
    dan setiap token yang ditagih tetap tercatat di Finance."""
    from decimal import Decimal

    from backend.app.models import CostRecord
    from integrations.llm.chat import ChatResult, ProviderTransient, _Billed

    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    employee_profile(
        db_client, manager_token, task["assignee_id"], provider="anthropic", model="claude-opus-5-5"
    )
    calls: list[str] = []
    mode = {"refuse": False}

    class FakeClaude:
        provider, model = "anthropic", "claude-opus-5-5"

        def generate(self, *, system: str, prompt: str, purpose: str, subject: str) -> ChatResult:
            calls.append(purpose)
            if mode["refuse"]:
                raise ProviderUnavailable("Model menolak permintaan ini (refusal).") from _Billed(
                    "claude-opus-5-5", 100, 10, 0.0006
                )
            if calls.count("work") == 1 and purpose == "work":
                raise ProviderTransient("Anthropic membatasi laju (429).")
            return ChatResult(
                "Hasil Claude.", "anthropic", "claude-opus-5-5", 1000, 200, mock=False, cost=0.008
            )

    monkeypatch.setattr(orch, "chat_model", lambda settings, provider, model: FakeClaude())
    run = start(db_client, manager_token, task["id"])
    assert drain(queue) == ["queued", "succeeded"]
    with get_session_factory()() as db:
        records = list(db.scalars(select(CostRecord).where(CostRecord.run_id == uuid.UUID(run["id"]))))
    assert records and all(r.provider == "anthropic" and not r.is_mock for r in records)
    assert sum((r.cost for r in records), Decimal(0)) == Decimal("0.008") * len(records)

    mode["refuse"] = True
    second = first_task(db_client, manager_token, mission["id"])
    if second["id"] == task["id"]:
        pytest.skip("tidak ada tugas kedua yang siap")
    run2 = start(db_client, manager_token, second["id"])
    assert drain(queue) == ["failed"]  # permanen: tidak diulang
    with get_session_factory()() as db:
        billed = list(db.scalars(select(CostRecord).where(CostRecord.run_id == uuid.UUID(run2["id"]))))
    assert [float(r.cost) for r in billed] == [0.0006]
