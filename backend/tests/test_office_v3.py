"""Phase 10: AI Office v3 — rapat + notulen ke Brain, keputusan R3+ ke Approval Center, Kill Switch,
daily standup dari data runtime, editor tata letak (versi), replay event."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import ActionRequest, AiEmployee
from backend.app.services import meetings, run_queue
from backend.app.services.brain.service import BrainService
from backend.tests.conftest import auth
from backend.tests.test_orchestration import running_mission
from brain_engine.versioning.git_vault import git_available
from integrations.llm.chat import ChatResult

pytestmark = pytest.mark.skipif(not git_available(), reason="git tidak terpasang")

API = "/api/v1/office"


@pytest.fixture
def meeting_queue(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    queued: list[uuid.UUID] = []
    monkeypatch.setattr(run_queue, "_dispatch_meeting", lambda mid: queued.append(mid) or "test")
    return queued


def staff(client: TestClient, token: str, mission_id: str, n: int = 3) -> list[dict[str, Any]]:
    rows = client.get(
        f"/api/v1/employees?mission_id={mission_id}&include_executive=false", headers=auth(token)
    ).json()
    assert len(rows) >= n
    return rows[:n]


def status_of(employee_id: str) -> str:
    with get_session_factory()() as db:
        employee = db.get(AiEmployee, uuid.UUID(employee_id))
        assert employee is not None
        return employee.status


def test_meeting_runs_writes_minutes_and_restores_status(
    db_client: TestClient, manager_token: str, operator_token: str, meeting_queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    people = staff(db_client, manager_token, mission["id"])
    before = [status_of(p["id"]) for p in people]
    body = {"agenda": "Rencana konten minggu depan", "participant_ids": [p["id"] for p in people],
            "mission_id": mission["id"], "max_rounds": 2}
    assert db_client.post(f"{API}/meetings", headers=auth(operator_token), json=body).status_code == 403
    too_many = {**body, "max_rounds": get_settings().office_meeting_max_rounds + 1}
    assert db_client.post(f"{API}/meetings", headers=auth(manager_token), json=too_many).status_code == 422
    one = {**body, "participant_ids": [people[0]["id"]]}
    assert db_client.post(f"{API}/meetings", headers=auth(manager_token), json=one).status_code == 422

    started = db_client.post(f"{API}/meetings", headers=auth(manager_token), json=body)
    assert started.status_code == 201, started.text
    meeting = started.json()
    assert meeting["status"] == "running" and len(meeting_queue) == 1
    assert {status_of(p["id"]) for p in people} == {"meeting"}
    # status "meeting" harus lolos skema API (Office & Employee Center tidak boleh error saat rapat)
    office = db_client.get(f"/api/v1/office?mission_id={mission['id']}", headers=auth(operator_token))
    assert office.status_code == 200, office.text
    listed = db_client.get(f"/api/v1/employees?mission_id={mission['id']}", headers=auth(operator_token))
    assert listed.status_code == 200 and "meeting" in {e["status"] for e in listed.json()}
    # peserta yang sedang rapat tidak bisa dipanggil ke rapat lain
    assert db_client.post(f"{API}/meetings", headers=auth(manager_token), json=body).status_code == 409

    assert meetings.execute_meeting(meeting_queue[0]) == "completed"
    done = db_client.get(f"{API}/meetings/{meeting['id']}", headers=auth(operator_token)).json()
    assert done["status"] == "completed" and done["rounds_done"] == 2
    # 2 ronde × 3 peserta + 1 ringkasan moderator
    assert len(done["turns"]) == 7 and all(p["mock"] for p in done["participants"])
    assert "tiruan" in done["turns"][0]["text"].lower()
    assert done["decisions"] and done["decisions"][0]["risk_level"] == "R1"
    assert done["minutes_path"].startswith("07-daily/") and done["decisions_path"].startswith("04-decisions/")
    assert [status_of(p["id"]) for p in people] == before
    with get_session_factory()() as db:
        brain = BrainService(get_settings())
        minutes = brain.read_note(db, done["minutes_path"])
        assert "Notulen rapat" in minutes.content and "## Transkrip" in minutes.content
        assert minutes.frontmatter.get("trust") == "unverified"  # ditulis agent, bukan manusia
    # idempoten: menjalankan ulang tidak menggandakan giliran
    assert meetings.execute_meeting(meeting_queue[0]) == "completed"


def test_risky_meeting_decision_goes_to_approval_center(
    db_client: TestClient, manager_token: str, meeting_queue: list[uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Risky:
        def generate(self, *, system: str, prompt: str, purpose: str, subject: str) -> ChatResult:
            text = "USUL: Publikasikan video ke YouTube besok." if purpose == "meeting_summary" else "Setuju."
            return ChatResult(text=text, provider="mock", model="mock", input_tokens=5, output_tokens=5)

    monkeypatch.setattr(meetings, "chat_model", lambda settings, provider, model: Risky())
    mission = running_mission(db_client, manager_token)
    people = staff(db_client, manager_token, mission["id"], 2)
    body = {"agenda": "Jadwal publikasi", "participant_ids": [p["id"] for p in people],
            "mission_id": mission["id"], "max_rounds": 1}
    meeting = db_client.post(f"{API}/meetings", headers=auth(manager_token), json=body).json()
    assert meetings.execute_meeting(uuid.UUID(meeting["id"])) == "completed"
    done = db_client.get(f"{API}/meetings/{meeting['id']}", headers=auth(manager_token)).json()
    decision = done["decisions"][0]
    assert decision["risk_level"] == "R3" and decision["status"] == "waiting_approval"
    with get_session_factory()() as db:
        request = db.get(ActionRequest, uuid.UUID(decision["action_request_id"]))
        assert request is not None and request.status == "pending"
        assert request.action_type == "content.publish"


def test_kill_switch_and_cancel_stop_meeting(
    db_client: TestClient, manager_token: str, meeting_queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    people = staff(db_client, manager_token, mission["id"], 2)
    body = {"agenda": "Evaluasi mingguan", "participant_ids": [p["id"] for p in people],
            "mission_id": mission["id"], "max_rounds": 1}
    meeting = db_client.post(f"{API}/meetings", headers=auth(manager_token), json=body).json()
    cancelled = db_client.post(f"{API}/meetings/{meeting['id']}/cancel", headers=auth(manager_token))
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert meetings.execute_meeting(uuid.UUID(meeting["id"])) == "cancelled"
    assert {status_of(p["id"]) for p in people} != {"meeting"}

    meeting = db_client.post(f"{API}/meetings", headers=auth(manager_token), json=body).json()
    switch = db_client.post(
        f"/api/v1/missions/{mission['id']}/kill-switch", headers=auth(manager_token),
        json={"active": True, "reason": "uji rapat"},
    )
    assert switch.status_code == 200, switch.text
    assert meetings.execute_meeting(uuid.UUID(meeting["id"])) == "cancelled"
    final = db_client.get(f"{API}/meetings/{meeting['id']}", headers=auth(manager_token)).json()
    assert final["turns"] == [] and "Kill Switch" in final["last_error"]
    assert db_client.post(f"{API}/meetings", headers=auth(manager_token), json=body).status_code == 409


def test_standup_layout_and_replay(
    db_client: TestClient, manager_token: str, operator_token: str
) -> None:
    mission = running_mission(db_client, manager_token)
    assert db_client.post(f"{API}/standup/run", headers=auth(operator_token), json={}).status_code == 403
    result = db_client.post(f"{API}/standup/run", headers=auth(manager_token),
                            json={"mission_id": mission["id"]}).json()
    assert result["method"] == "runtime-data" and result["reports"]
    assert result["brain_path"].startswith("07-daily/") and "standup" in result["brain_path"]
    assert any(r["today"] != "Tidak ada tugas terbuka." for r in result["reports"])
    listed = db_client.get(f"{API}/standup?mission_id={mission['id']}", headers=auth(operator_token)).json()
    assert len(listed["reports"]) == len(result["reports"])
    # idempoten per (hari, employee)
    again = db_client.post(
        f"{API}/standup/run", headers=auth(manager_token), json={"mission_id": mission["id"]}
    )
    assert len(again.json()["reports"]) == len(result["reports"])

    floor = mission["id"]
    empty = db_client.get(f"{API}/layout/{floor}", headers=auth(operator_token)).json()
    assert empty["version"] == 0 and empty["custom"] is False
    emp = staff(db_client, manager_token, mission["id"], 1)[0]["id"]
    layout = {"rooms": [{"key": "studio", "name": "Studio Kreatif"}],
              "desks": {emp: {"room": "studio", "avatar": "a3"}}, "base_version": 0}
    response = db_client.put(f"{API}/layout/{floor}", headers=auth(operator_token), json=layout)
    assert response.status_code == 403
    saved = db_client.put(f"{API}/layout/{floor}", headers=auth(manager_token), json=layout)
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 1 and saved.json()["rooms"][0]["name"] == "Studio Kreatif"
    stale = db_client.put(f"{API}/layout/{floor}", headers=auth(manager_token), json=layout)
    assert stale.status_code == 409
    bad_avatar = {**layout, "base_version": 1, "desks": {emp: {"room": "studio", "avatar": "foto.png"}}}
    response = db_client.put(f"{API}/layout/{floor}", headers=auth(manager_token), json=bad_avatar)
    assert response.status_code == 422
    outside = {**layout, "base_version": 1, "rooms": [layout["rooms"][0], layout["rooms"][0]]}
    response = db_client.put(f"{API}/layout/{floor}", headers=auth(manager_token), json=outside)
    assert response.status_code == 422
    reset = db_client.delete(f"{API}/layout/{floor}", headers=auth(manager_token)).json()
    assert reset["custom"] is False

    replay = db_client.get(
        f"{API}/replay?hours=1&mission_id={mission['id']}", headers=auth(operator_token)).json(
    )
    times = [e["created_at"] for e in replay["events"]]
    assert replay["total"] >= 1 and times == sorted(times)
    assert any(e["type"] == "standup.completed" for e in replay["events"])


def test_saved_layout_is_applied_to_office_map(db_client: TestClient, manager_token: str) -> None:
    mission = running_mission(db_client, manager_token)
    people = staff(db_client, manager_token, mission["id"], 2)
    layout = {
        "rooms": [{"key": "ruang-a", "name": "Ruang A"}, {"key": "ruang-b", "name": "Ruang B"}],
        "desks": {people[0]["id"]: {"room": "ruang-b", "avatar": "a7"}},
        "base_version": 0,
    }
    saved = db_client.put(f"{API}/layout/{mission['id']}", headers=auth(manager_token), json=layout)
    assert saved.status_code == 200, saved.text
    office = db_client.get(f"/api/v1/office?mission_id={mission['id']}", headers=auth(manager_token)).json()
    floor = next(f for f in office["floors"] if f["mission_id"] == mission["id"])
    assert floor["custom_layout"] is True
    assert [r["name"] for r in floor["rooms"]] == ["Ruang A", "Ruang B"]
    room_b = {e["id"]: e for e in floor["rooms"][1]["employees"]}
    assert room_b[people[0]["id"]]["avatar"] == "a7"
    # employee tanpa meja tetap tampil (masuk ruangan pertama), tidak hilang
    total = sum(len(r["employees"]) for r in floor["rooms"])
    staff_all = db_client.get(
        f"/api/v1/employees?mission_id={mission['id']}&include_executive=false", headers=auth(manager_token)
    ).json()
    assert total == len(staff_all)
