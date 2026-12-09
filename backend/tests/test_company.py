"""Phase 5: Agent Template Library, AI Employees, Mission Builder (AI CEO MOCK), Tasks, AI Office."""

from __future__ import annotations

import uuid

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select

from ai_engine.agent_templates.builtin import BUILTIN_AGENT_TEMPLATES
from ai_engine.agents.planner import MockMissionPlanner, PlannerInput, TemplateInfo
from ai_engine.tools.catalog import TOOL_CATALOG
from ai_engine.workflows.builtin import BUILTIN_WORKFLOWS
from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import ActivityLog, AiEmployee, Mission, MissionPlan
from backend.app.services import employees as employee_service
from backend.app.services import mission_plans as plan_service
from backend.app.services.errors import ForbiddenError
from backend.app.services.policy import PolicyActor
from backend.tests.conftest import auth
from backend.tests.test_missions_policy import create_mission, set_status

API = "/api/v1"
FAKE_KEY = "sk-proj-" + "Q7w" * 12
AGENT = PolicyActor(kind="agent", label="ai-ceo")


def generate(client: TestClient, token: str, mission_id: str) -> dict:
    response = client.post(f"{API}/missions/{mission_id}/plans", headers=auth(token))
    assert response.status_code == 201, response.text
    return response.json()


def approve(client: TestClient, token: str, plan_id: str) -> dict:
    response = client.post(f"{API}/plans/{plan_id}/approve", headers=auth(token), json={"note": "ok"})
    assert response.status_code == 200, response.text
    return response.json()


def templates_by_key(client: TestClient, token: str) -> dict[str, dict]:
    return {t["key"]: t for t in client.get(f"{API}/agent-templates", headers=auth(token)).json()}


# ---------------------------------------------------------------------------- data integrity (no DB)


def test_builtin_templates_reference_known_tools_and_roles() -> None:
    keys = {t["key"] for t in BUILTIN_AGENT_TEMPLATES}
    assert len(keys) == len(BUILTIN_AGENT_TEMPLATES)
    for template in BUILTIN_AGENT_TEMPLATES:
        assert set(template["tools"]) <= set(TOOL_CATALOG), template["key"]
        assert "approval Manager" in template["system_prompt"]
    for workflow in BUILTIN_WORKFLOWS.values():
        for stage in workflow:
            assert set(stage["roles"]) <= keys, stage


def test_content_factory_workflow_keeps_manager_review_and_publish_gated() -> None:
    stages = {s["key"]: s for s in BUILTIN_WORKFLOWS["content-factory"]}
    assert stages["review"]["risk_level"] == "R3"
    assert stages["publish"]["risk_level"] == "R3"
    order = list(stages)
    assert order.index("review") < order.index("publish")


def _planner_input(**overrides: object) -> PlannerInput:
    catalog = {
        t["key"]: TemplateInfo(t["key"], t["title"], t["department"], t["tools"], t["max_risk_level"])
        for t in BUILTIN_AGENT_TEMPLATES
    }
    data: dict[str, object] = {
        "mission_name": "Uji",
        "mission_slug": "uji",
        "goal": "Bangun website blog resep dan artikel SEO",
        "currency": "USD",
        "template_key": "blank",
        "template_name": "Blank Mission",
        "kpis": [],
        "has_budget": False,
        "role_groups": [],
        "workflow": BUILTIN_WORKFLOWS["blank"],
        "catalog": catalog,
        "policy_modes": {
            "R0": "auto",
            "R1": "auto",
            "R2": "auto",
            "R3": "approval",
            "R4": "approval",
            "R5": "approval",
        },
    }
    data.update(overrides)
    return PlannerInput(**data)  # type: ignore[arg-type]


def test_mock_planner_is_labelled_and_uses_goal_keywords() -> None:
    plan = MockMissionPlanner().plan(_planner_input())
    assert plan["mock"] is True and plan["summary"].startswith("[MOCK]")
    assert plan["basis"] == "goal_keywords"
    roles = {e["template_key"] for d in plan["departments"] for e in d["employees"]}
    assert {"web-developer", "content-writer", "seo-specialist", "quality-reviewer"} <= roles
    assert plan["estimated_cost"]["per_day"] == 0.0
    assert any(a["risk_level"] == "R3" for a in plan["approvals_required"])
    assert any("anggaran" in r for r in plan["risks"])


# ---------------------------------------------------------------------------- startup & templates


def test_executive_layer_and_templates_exist_at_startup(db_client: TestClient, manager_token: str) -> None:
    employees = db_client.get(f"{API}/employees", headers=auth(manager_token)).json()
    roles = {e["executive_role"]: e for e in employees if e["executive_role"]}
    assert set(roles) == {"ceo", "operations", "brain_keeper"}
    assert roles["ceo"]["provider"] == "mock" and roles["ceo"]["provider_state"] == "MOCK"
    assert roles["ceo"]["status"] == "idle"  # belum ada runtime: tidak pura-pura bekerja
    templates = templates_by_key(db_client, manager_token)
    assert len(templates) == len(BUILTIN_AGENT_TEMPLATES)
    assert templates["ai-ceo"]["used_by"] == 1
    tools = db_client.get(f"{API}/tools", headers=auth(manager_token)).json()
    assert {t["key"] for t in tools} == set(TOOL_CATALOG)


def test_executive_cannot_be_disabled(db_client: TestClient, manager_token: str) -> None:
    ceo = next(
        e
        for e in db_client.get(f"{API}/employees", headers=auth(manager_token)).json()
        if e["executive_role"] == "ceo"
    )
    response = db_client.post(
        f"{API}/employees/{ceo['id']}/enabled", headers=auth(manager_token), json={"enabled": False}
    )
    assert response.status_code == 409


def test_template_crud_duplicate_and_builtin_protection(db_client: TestClient, manager_token: str) -> None:
    builtin = templates_by_key(db_client, manager_token)["scriptwriter"]
    assert (
        db_client.put(
            f"{API}/agent-templates/{builtin['id']}", headers=auth(manager_token), json={"title": "X"}
        ).status_code
        == 409
    )
    assert (
        db_client.delete(f"{API}/agent-templates/{builtin['id']}", headers=auth(manager_token)).status_code
        == 409
    )

    dup = db_client.post(
        f"{API}/agent-templates/{builtin['id']}/duplicate", headers=auth(manager_token), json={}
    )
    assert dup.status_code == 201, dup.text
    copy = dup.json()
    assert copy["key"] == "scriptwriter-custom" and copy["is_builtin"] is False

    body = {
        **{k: copy[k] for k in ("title", "department", "description", "system_prompt", "skills")},
        "tools": ["brain.read", "llm.generate"],
        "max_risk_level": "R2",
    }
    body["title"] = "Penulis Naskah Horor"
    updated = db_client.put(f"{API}/agent-templates/{copy['id']}", headers=auth(manager_token), json=body)
    assert updated.status_code == 200 and updated.json()["version"] == 2

    bad_tool = {**body, "tools": ["shell.exec"]}
    response = db_client.put(
        f"{API}/agent-templates/{copy['id']}", headers=auth(manager_token), json=bad_tool
    )
    assert response.status_code == 422 and response.json()["unknown_tools"] == ["shell.exec"]

    secret = {**body, "system_prompt": f"Pakai key {FAKE_KEY}"}
    assert (
        db_client.put(
            f"{API}/agent-templates/{copy['id']}", headers=auth(manager_token), json=secret
        ).status_code
        == 422
    )

    assert (
        db_client.delete(f"{API}/agent-templates/{copy['id']}", headers=auth(manager_token)).status_code
        == 204
    )


def test_agent_template_export_import_roundtrip(db_client: TestClient, manager_token: str) -> None:
    template = templates_by_key(db_client, manager_token)["video-editor"]
    exported = db_client.get(
        f"{API}/agent-templates/{template['id']}/export?format=yaml", headers=auth(manager_token)
    )
    assert exported.status_code == 200
    assert "attachment" in exported.headers["content-disposition"]
    data = yaml.safe_load(exported.text)
    assert data["format"] == "aicos.agent-template/v1" and data["key"] == "video-editor"

    dup = db_client.post(
        f"{API}/agent-templates/import", headers=auth(manager_token), json={"content": exported.text}
    )
    assert dup.status_code == 409  # key sudah ada
    imported = db_client.post(
        f"{API}/agent-templates/import",
        headers=auth(manager_token),
        json={"content": exported.text, "key": "video-editor-vertikal"},
    )
    assert imported.status_code == 201, imported.text
    assert imported.json()["tools"] == template["tools"]

    as_json = db_client.get(
        f"{API}/agent-templates/{template['id']}/export?format=json", headers=auth(manager_token)
    )
    assert as_json.json()["key"] == "video-editor"

    garbage = db_client.post(
        f"{API}/agent-templates/import", headers=auth(manager_token), json={"content": "format: lain\nkey: x"}
    )
    assert garbage.status_code == 422


def test_mission_template_export_import(db_client: TestClient, manager_token: str) -> None:
    exported = db_client.get(f"{API}/mission-templates/content-factory/export", headers=auth(manager_token))
    assert exported.status_code == 200
    data = yaml.safe_load(exported.text)
    assert [s["key"] for s in data["workflow"]][-3:] == ["review", "publish", "analytics"]
    imported = db_client.post(
        f"{API}/mission-templates/import",
        headers=auth(manager_token),
        json={"content": exported.text, "key": "content-factory-horor"},
    )
    assert imported.status_code == 201, imported.text
    keys = [t["key"] for t in db_client.get(f"{API}/mission-templates", headers=auth(manager_token)).json()]
    assert "content-factory-horor" in keys

    bad = yaml.safe_dump({**data, "workflow": [{"key": "x", "risk_level": "R9"}]})
    response = db_client.post(
        f"{API}/mission-templates/import", headers=auth(manager_token), json={"content": bad, "key": "rusak"}
    )
    assert response.status_code == 422


def test_viewer_can_read_but_not_manage(db_client: TestClient, manager_token: str, viewer_token: str) -> None:
    assert db_client.get(f"{API}/employees", headers=auth(viewer_token)).status_code == 200
    assert db_client.get(f"{API}/office", headers=auth(viewer_token)).status_code == 200
    template = templates_by_key(db_client, manager_token)["researcher"]
    assert (
        db_client.post(
            f"{API}/agent-templates/{template['id']}/duplicate", headers=auth(viewer_token), json={}
        ).status_code
        == 403
    )
    mission = create_mission(db_client, manager_token)
    assert (
        db_client.post(f"{API}/missions/{mission['id']}/plans", headers=auth(viewer_token)).status_code == 403
    )


# ---------------------------------------------------------------------------- mission builder


def test_plan_generate_edit_approve_creates_org_and_tasks(db_client: TestClient, manager_token: str) -> None:
    mission = create_mission(db_client, manager_token)
    plan = generate(db_client, manager_token, mission["id"])
    assert plan["is_mock"] is True and plan["status"] == "proposed"
    assert plan["author_label"] == "AI CEO"
    assert plan["context_snapshot_id"] is not None
    content = plan["plan"]
    assert [d["name"] for d in content["departments"]][:2] == ["Research", "Creative"]
    assert any(a["stage"] == "review" and a["risk_level"] == "R3" for a in content["approvals_required"])
    assert db_client.get(f"{API}/missions/{mission['id']}", headers=auth(manager_token)).json()["status"] == (
        "waiting_approval"
    )
    summary = db_client.get(f"{API}/dashboard/summary", headers=auth(manager_token)).json()
    queue = next(m for m in summary["metrics"] if m["key"] == "approval_queue")
    assert queue["value"] == 1  # rencana menunggu Manager

    # Manager mengedit: hanya Research + Creative, dan satu tugas
    edit = {
        "summary": "Versi ramping",
        "departments": [
            {"name": "Research", "employees": [{"template_key": "trend-researcher"}]},
            {"name": "Creative", "employees": [{"template_key": "scriptwriter"}]},
        ],
        "initial_tasks": [
            {"title": "Cari 10 topik", "role": "trend-researcher", "risk_level": "R0", "priority": 1},
            {"title": "Tulis naskah", "role": "scriptwriter", "risk_level": "R1"},
        ],
    }
    edited = db_client.put(f"{API}/plans/{plan['id']}", headers=auth(manager_token), json=edit)
    assert edited.status_code == 200, edited.text
    assert edited.json()["edited"] is True and edited.json()["summary"] == "Versi ramping"

    bad = {**edit, "initial_tasks": [{"title": "Upload", "role": "scriptwriter", "risk_level": "R3"}]}
    assert (
        db_client.put(f"{API}/plans/{plan['id']}", headers=auth(manager_token), json=bad).status_code == 422
    )

    result = approve(db_client, manager_token, plan["id"])
    assert result["mission_status"] == "running"
    assert result["tasks_created"] == 2
    hired = {e["template_key"]: e for e in result["hired"]}
    assert set(hired) == {"trend-researcher", "scriptwriter"}
    for employee in hired.values():
        assert employee["status"] == "idle"
        assert employee["brain_note_exists"] is True
        assert employee["code"].startswith(mission["slug"][:28])

    settings = get_settings()
    assert (settings.brain_path / f"01-missions/{mission['slug']}/plan.md").is_file()
    assert (settings.brain_path / "02-agents/ai-ceo.md").is_file()

    tasks = db_client.get(f"{API}/missions/{mission['id']}/tasks", headers=auth(manager_token)).json()
    assert {t["status"] for t in tasks} == {"assigned"}
    assert {t["created_by_label"] for t in tasks} == {"AI CEO"}
    assert all((settings.brain_path / t["brain_path"]).is_file() for t in tasks)

    # approve ulang ditolak; rencana ulang hanya menambah employee yang belum ada
    assert (
        db_client.post(f"{API}/plans/{plan['id']}/approve", headers=auth(manager_token), json={}).status_code
        == 409
    )
    replan = generate(db_client, manager_token, mission["id"])
    assert replan["version"] == 2
    again = approve(db_client, manager_token, replan["id"])
    assert "trend-researcher" not in {e["template_key"] for e in again["hired"]}
    staff = db_client.get(
        f"{API}/employees?mission_id={mission['id']}&include_executive=false", headers=auth(manager_token)
    ).json()
    assert len([e for e in staff if e["template_key"] == "scriptwriter"]) == 1


def test_reject_returns_mission_to_draft(db_client: TestClient, manager_token: str) -> None:
    mission = create_mission(
        db_client, manager_token, template_key="blank", goal="Riset ide aplikasi UMKM dan susun MVP"
    )
    plan = generate(db_client, manager_token, mission["id"])
    assert plan["plan"]["basis"] == "goal_keywords"
    first = generate(db_client, manager_token, mission["id"])
    plans = db_client.get(f"{API}/missions/{mission['id']}/plans", headers=auth(manager_token)).json()
    assert [p["status"] for p in plans] == ["proposed", "superseded"]
    other = create_mission(db_client, manager_token, name="Diarsipkan")
    generate(db_client, manager_token, other["id"])
    set_status(db_client, manager_token, other["id"], "archive")
    summary = db_client.get(f"{API}/dashboard/summary", headers=auth(manager_token)).json()
    queue = next(m for m in summary["metrics"] if m["key"] == "approval_queue")
    assert queue["value"] == 1  # rencana misi yang diarsipkan tidak dihitung
    rejected = db_client.post(
        f"{API}/plans/{first['id']}/reject", headers=auth(manager_token), json={"note": "Terlalu besar"}
    )
    assert rejected.status_code == 200 and rejected.json()["decision_note"] == "Terlalu besar"
    assert (
        db_client.get(f"{API}/missions/{mission['id']}", headers=auth(manager_token)).json()["status"]
        == "draft"
    )


def test_plan_blocked_for_paused_kill_switch_and_archived(db_client: TestClient, manager_token: str) -> None:
    mission = create_mission(db_client, manager_token)
    assert set_status(db_client, manager_token, mission["id"], "archive").status_code == 200
    assert (
        db_client.post(f"{API}/missions/{mission['id']}/plans", headers=auth(manager_token)).status_code
        == 409
    )

    other = create_mission(db_client, manager_token, name="Misi Dua")
    set_status(db_client, manager_token, other["id"], "start")
    set_status(db_client, manager_token, other["id"], "pause")
    response = db_client.post(f"{API}/missions/{other['id']}/plans", headers=auth(manager_token))
    assert response.status_code == 409 and "paused" in response.json()["detail"]


def test_agent_actor_can_never_approve_plan_or_hire(db_client: TestClient, manager_token: str) -> None:
    mission = create_mission(db_client, manager_token)
    plan = generate(db_client, manager_token, mission["id"])
    with get_session_factory()() as db:
        row = db.get(MissionPlan, uuid.UUID(plan["id"]))
        assert row is not None
        with pytest.raises(ForbiddenError):
            plan_service.approve_plan(db, get_settings(), AGENT, row)
        with pytest.raises(ForbiddenError):
            plan_service.generate_plan(db, get_settings(), AGENT, db.get(Mission, row.mission_id))
        denied = db.scalars(
            select(ActivityLog).where(
                ActivityLog.action == "mission_plan.approve", ActivityLog.outcome == "denied"
            )
        ).all()
        assert denied and denied[0].actor_type == "agent"
        ceo = db.scalar(select(AiEmployee).where(AiEmployee.executive_role == "ceo"))
        assert ceo is not None
        with pytest.raises(ForbiddenError):
            employee_service.set_enabled(db, AGENT, ceo, False)


# ---------------------------------------------------------------------------- employees & tasks


def test_hire_edit_disable_and_task_rules(db_client: TestClient, manager_token: str) -> None:
    mission = create_mission(db_client, manager_token)
    set_status(db_client, manager_token, mission["id"], "start")
    hired = db_client.post(
        f"{API}/employees",
        headers=auth(manager_token),
        json={"mission_id": mission["id"], "template_key": "voice-artist", "name": "Sekar"},
    )
    assert hired.status_code == 201, hired.text
    voice = hired.json()
    assert voice["name"] == "Sekar" and voice["department_name"] == "Production"
    assert voice["brain_note_exists"] is True

    profile = {
        k: voice[k]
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
    not_yet = {**profile, "provider": "openai"}
    response = db_client.put(f"{API}/employees/{voice['id']}", headers=auth(manager_token), json=not_yet)
    assert response.status_code == 422
    assert response.json()["supported"] == ["anthropic", "gemini", "mock", "mock-alt", "ollama"]
    renamed = db_client.put(
        f"{API}/employees/{voice['id']}",
        headers=auth(manager_token),
        json={**profile, "title": "Narator", "skills": ["narasi", "narasi", "intonasi"]},
    )
    assert renamed.status_code == 200 and renamed.json()["skills"] == ["narasi", "intonasi"]

    task_url = f"{API}/missions/{mission['id']}/tasks"
    too_risky = db_client.post(
        task_url,
        headers=auth(manager_token),
        json={"title": "Upload", "risk_level": "R3", "assignee_id": voice["id"]},
    )
    assert too_risky.status_code == 422  # voice-artist maks R2
    secret = db_client.post(task_url, headers=auth(manager_token), json={"title": f"Pakai {FAKE_KEY}"})
    assert secret.status_code == 422
    task = db_client.post(
        task_url,
        headers=auth(manager_token),
        json={"title": "Rekam narasi", "risk_level": "R2", "assignee_id": voice["id"]},
    ).json()
    assert task["status"] == "assigned" and task["assignee_name"] == "Sekar"

    office = db_client.get(f"{API}/office?mission_id={mission['id']}", headers=auth(manager_token)).json()
    floor = next(f for f in office["floors"] if f["mission_id"] == mission["id"])
    desk = floor["rooms"][0]["employees"][0]
    assert desk["open_tasks"] == 1 and desk["current_task"] == "Rekam narasi"
    assert desk["status"] == "idle"
    assert office["floors"][0]["key"] == "executive" and office["realtime"] is True

    disabled = db_client.post(
        f"{API}/employees/{voice['id']}/enabled", headers=auth(manager_token), json={"enabled": False}
    )
    assert disabled.json()["status"] == "disabled"
    released = db_client.get(task_url, headers=auth(manager_token)).json()[0]
    assert released["status"] == "todo" and released["assignee_id"] is None
    assert (
        db_client.post(
            f"{API}/tasks/{task['id']}/assign", headers=auth(manager_token), json={"assignee_id": voice["id"]}
        ).status_code
        == 409
    )
    enabled = db_client.post(
        f"{API}/employees/{voice['id']}/enabled", headers=auth(manager_token), json={"enabled": True}
    )
    assert enabled.json()["status"] == "idle"
    assert (
        db_client.post(
            f"{API}/tasks/{task['id']}/assign", headers=auth(manager_token), json={"assignee_id": voice["id"]}
        ).json()["status"]
        == "assigned"
    )
    cancelled = db_client.post(f"{API}/tasks/{task['id']}/cancel", headers=auth(manager_token))
    assert cancelled.json()["status"] == "cancelled"
    assert db_client.post(f"{API}/tasks/{task['id']}/cancel", headers=auth(manager_token)).status_code == 409

    # employee misi lain tidak boleh ditugaskan
    other = create_mission(db_client, manager_token, name="Misi Lain")
    foreign = db_client.post(
        f"{API}/missions/{other['id']}/tasks",
        headers=auth(manager_token),
        json={"title": "X", "assignee_id": voice["id"]},
    )
    assert foreign.status_code == 422


def test_executive_brain_note_button(db_client: TestClient, manager_token: str) -> None:
    ceo = next(
        e
        for e in db_client.get(f"{API}/employees", headers=auth(manager_token)).json()
        if e["executive_role"] == "ceo"
    )
    assert ceo["brain_note_exists"] is False
    first = db_client.post(f"{API}/employees/{ceo['id']}/brain-note", headers=auth(manager_token))
    assert first.json() == {"brain_note": "created", "brain_path": "02-agents/ai-ceo.md"}
    second = db_client.post(f"{API}/employees/{ceo['id']}/brain-note", headers=auth(manager_token))
    assert second.json()["brain_note"] == "existing"
    note = (get_settings().brain_path / "02-agents/ai-ceo.md").read_text()
    assert "type: agent" in note and "agent: ai-ceo" in note


def test_office_disabled_returns_no_floors(
    db_client: TestClient, manager_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "office_enabled", False)
    body = db_client.get(f"{API}/office", headers=auth(manager_token)).json()
    assert body["enabled"] is False and body["floors"] == []
