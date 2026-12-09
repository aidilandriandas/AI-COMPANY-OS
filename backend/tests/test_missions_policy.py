"""Phase 4: Mission Core, Policy Engine (R0–R5), Kill Switch, Settings, Executive Dashboard."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import ActionRequest, ActivityLog, AutonomyPolicy, Mission
from backend.app.policy.rules import RISK_LEVELS, PolicyRuleError, enforce_floor, validate_mode_change
from backend.app.services import policy as policy_service
from backend.app.services.errors import ConflictError, ForbiddenError
from backend.tests.conftest import auth
from brain_engine.versioning.git_vault import git_available

API = "/api/v1"
FAKE_KEY = "sk-proj-" + "Z9q" * 12

AGENT = policy_service.PolicyActor(kind="agent", label="ai-ceo")
SYSTEM = policy_service.PolicyActor(kind="system", label="budget-engine")


# ---------------------------------------------------------------------------- helpers


def create_mission(client: TestClient, token: str, **overrides: object) -> dict:
    body: dict[str, object] = {
        "name": "Konten Sejarah Nusantara",
        "goal": "Membuat video pendek sejarah Nusantara yang akurat.",
        "template_key": "content-factory",
        "kpis": [{"name": "Video lolos QC", "target_value": 5, "unit": "video", "period": "daily"}],
        "budget_daily": 2.5,
    }
    body.update(overrides)
    response = client.post(f"{API}/missions", headers=auth(token), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def set_status(client: TestClient, token: str, mission_id: str, action: str):
    return client.post(f"{API}/missions/{mission_id}/status", headers=auth(token), json={"action": action})


def manager_actor(username: str = "boss") -> policy_service.PolicyActor:
    from backend.app.models import User

    with get_session_factory()() as db:
        user = db.scalar(select(User).where(User.username == username))
        assert user is not None
        return policy_service.PolicyActor(
            kind="human", label=user.username, user_id=user.id, permissions=frozenset(user.permission_codes)
        )


def request_action(level: str, mission_id: str | None = None, actor=AGENT) -> ActionRequest:
    with get_session_factory()() as db:
        mission = db.get(Mission, uuid.UUID(mission_id)) if mission_id else None
        row = policy_service.request_action(
            db,
            get_settings(),
            actor,
            risk_level_code=level,
            action_type=f"test.{level.lower()}",
            summary=f"Uji tindakan {level}",
            mission=mission,
            payload={"api_key": FAKE_KEY, "target": "contoh"},
        )
        db.expunge(row)
        return row


def evaluate(level: str, mission_id: str | None = None) -> policy_service.PolicyDecision:
    with get_session_factory()() as db:
        mission = db.get(Mission, uuid.UUID(mission_id)) if mission_id else None
        return policy_service.evaluate(db, get_settings(), risk_level_code=level, mission=mission)


def audit(action: str) -> list[ActivityLog]:
    with get_session_factory()() as db:
        return list(db.scalars(select(ActivityLog).where(ActivityLog.action == action)))


# ---------------------------------------------------------------------------- rules (tanpa database)


def test_locked_levels_can_never_be_auto() -> None:
    assert RISK_LEVELS["R3"].locked and RISK_LEVELS["R5"].locked
    for code in ("R3", "R5"):
        assert enforce_floor(RISK_LEVELS[code], "auto") == "approval"
        assert enforce_floor(RISK_LEVELS[code], "blocked") == "blocked"
        with pytest.raises(PolicyRuleError):
            validate_mode_change(RISK_LEVELS[code], "auto")
    # Level lain boleh diatur Manager.
    validate_mode_change(RISK_LEVELS["R4"], "auto")
    # Nilai rusak diperlakukan paling ketat.
    assert enforce_floor(RISK_LEVELS["R0"], "yolo") == "blocked"


# ---------------------------------------------------------------------------- missions


@pytest.mark.skipif(not git_available(), reason="git tidak terpasang")
def test_create_mission_from_template_writes_brain_note(db_client: TestClient, manager_token: str) -> None:
    templates = db_client.get(f"{API}/mission-templates", headers=auth(manager_token)).json()
    assert {"content-factory", "startup-builder", "website-growth", "blank"} <= {t["key"] for t in templates}

    mission = create_mission(db_client, manager_token)
    assert mission["status"] == "draft"
    assert mission["slug"] == "konten-sejarah-nusantara"
    assert mission["template_key"] == "content-factory"
    assert mission["brain_note"] == "created"
    assert mission["kpis"][0]["measured"] is False and mission["kpis"][0]["current_value"] is None
    assert mission["allowed_actions"] == ["start", "archive"]

    note = get_settings().brain_path / mission["brain_path"]
    content = note.read_text(encoding="utf-8")
    assert "mission: konten-sejarah-nusantara" in content
    assert "Membuat video pendek sejarah Nusantara" in content
    brain = db_client.get(
        f"{API}/brain/note", params={"path": mission["brain_path"]}, headers=auth(manager_token)
    )
    assert brain.status_code == 200 and brain.json()["note_type"] == "mission"
    assert audit("mission.create")

    # Slug sama → otomatis diberi akhiran.
    again = create_mission(db_client, manager_token)
    assert again["slug"] == "konten-sejarah-nusantara-2"


def test_mission_with_secret_is_rejected(db_client: TestClient, manager_token: str) -> None:
    response = db_client.post(
        f"{API}/missions",
        headers=auth(manager_token),
        json={"name": "Bocor", "goal": f"Pakai key {FAKE_KEY} untuk upload"},
    )
    assert response.status_code == 422
    assert FAKE_KEY not in response.text
    assert db_client.get(f"{API}/missions", headers=auth(manager_token)).json() == []
    assert not (get_settings().brain_path / "01-missions" / "bocor").exists()


def test_mission_lifecycle_transitions(db_client: TestClient, manager_token: str) -> None:
    mission = create_mission(db_client, manager_token)
    mid = mission["id"]
    assert set_status(db_client, manager_token, mid, "pause").status_code == 409
    started = set_status(db_client, manager_token, mid, "start").json()
    assert started["status"] == "running" and started["started_at"]
    assert started["allowed_actions"] == ["pause", "complete"]
    # Misi berjalan harus dijeda dulu sebelum diarsipkan.
    assert set_status(db_client, manager_token, mid, "archive").status_code == 409
    assert set_status(db_client, manager_token, mid, "pause").json()["status"] == "paused"
    assert set_status(db_client, manager_token, mid, "start").json()["status"] == "running"
    assert set_status(db_client, manager_token, mid, "complete").json()["status"] == "completed"
    archived = set_status(db_client, manager_token, mid, "archive").json()
    assert archived["status"] == "archived" and archived["allowed_actions"] == []
    # Arsip tidak tampil secara default dan tidak bisa diubah.
    assert db_client.get(f"{API}/missions", headers=auth(manager_token)).json() == []
    listed = db_client.get(f"{API}/missions", params={"include_archived": True}, headers=auth(manager_token))
    assert [m["id"] for m in listed.json()] == [mid]
    edit = db_client.put(
        f"{API}/missions/{mid}", headers=auth(manager_token), json={"name": "Baru", "goal": "Tujuan baru"}
    )
    assert edit.status_code == 409
    assert len([a for a in audit("mission.start") if a.resource_id == mid]) == 2


def test_update_mission_kpis(db_client: TestClient, manager_token: str) -> None:
    mission = create_mission(db_client, manager_token)
    response = db_client.put(
        f"{API}/missions/{mission['id']}",
        headers=auth(manager_token),
        json={
            "name": "Konten Sejarah",
            "goal": "Tujuan diperbarui",
            "kpis": [
                {"name": "Video lolos QC", "target_value": 3, "unit": "video", "period": "daily"},
                {"name": "Pengikut baru", "target_value": 100, "unit": "orang", "period": "weekly"},
            ],
            "budget_monthly": 50,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert [k["name"] for k in body["kpis"]] == ["Video lolos QC", "Pengikut baru"]
    assert body["kpis"][0]["id"] == mission["kpis"][0]["id"]  # KPI lama dipertahankan
    assert body["budget_monthly"] == 50 and body["budget_daily"] is None
    dup = db_client.put(
        f"{API}/missions/{mission['id']}",
        headers=auth(manager_token),
        json={
            "name": "X",
            "goal": "Y",
            "kpis": [{"name": "A", "target_value": 1}, {"name": "a", "target_value": 2}],
        },
    )
    assert dup.status_code == 422


def test_operator_and_viewer_can_read_but_not_manage_missions(
    db_client: TestClient, manager_token: str, operator_token: str, viewer_token: str
) -> None:
    mission = create_mission(db_client, manager_token)
    for token in (operator_token, viewer_token):
        assert db_client.get(f"{API}/missions", headers=auth(token)).status_code == 200
        assert db_client.get(f"{API}/mission-templates", headers=auth(token)).status_code == 200
    forbidden = [
        ("post", f"{API}/missions", {"name": "A", "goal": "B"}),
        ("post", f"{API}/missions/{mission['id']}/status", {"action": "start"}),
        ("put", f"{API}/missions/{mission['id']}", {"name": "A", "goal": "B"}),
        ("post", f"{API}/missions/{mission['id']}/kill-switch", {"active": True, "reason": "uji"}),
        ("post", f"{API}/kill-switch", {"active": True, "reason": "uji"}),
        ("put", f"{API}/policy/R4", {"mode": "auto"}),
    ]
    for method, url, body in forbidden:
        response = getattr(db_client, method)(url, headers=auth(operator_token), json=body)
        assert response.status_code == 403, (url, response.text)
    # Viewer bahkan tidak boleh melihat policy/settings.
    assert db_client.get(f"{API}/policy", headers=auth(viewer_token)).status_code == 403
    assert db_client.get(f"{API}/settings", headers=auth(viewer_token)).status_code == 403
    assert audit("access.denied")


# ---------------------------------------------------------------------------- policy engine


def test_policy_defaults_overrides_and_locked_levels(
    db_client: TestClient, manager_token: str, operator_token: str
) -> None:
    policy = db_client.get(f"{API}/policy", headers=auth(operator_token)).json()
    modes = {lvl["code"]: lvl["effective_mode"] for lvl in policy["levels"]}
    assert modes == {
        "R0": "auto",
        "R1": "auto",
        "R2": "auto",
        "R3": "approval",
        "R4": "approval",
        "R5": "approval",
    }

    for code in ("R3", "R5"):
        response = db_client.put(f"{API}/policy/{code}", headers=auth(manager_token), json={"mode": "auto"})
        assert response.status_code == 422
        assert "terkunci" in response.json()["detail"]
    assert len([e for e in audit("policy.update") if e.outcome == "denied"]) == 2

    # Lebih ketat untuk level terkunci tetap boleh.
    assert (
        db_client.put(f"{API}/policy/R5", headers=auth(manager_token), json={"mode": "blocked"}).status_code
        == 200
    )
    response = db_client.put(
        f"{API}/policy/R4", headers=auth(manager_token), json={"mode": "auto", "note": "uji"}
    )
    levels = {lvl["code"]: lvl for lvl in response.json()["levels"]}
    assert levels["R4"]["effective_mode"] == "auto" and levels["R4"]["source"] == "global"
    assert levels["R5"]["effective_mode"] == "blocked"

    mission = create_mission(db_client, manager_token)
    scoped = db_client.put(
        f"{API}/policy/R4", headers=auth(manager_token), json={"mode": "blocked", "mission_id": mission["id"]}
    ).json()
    r4 = next(lvl for lvl in scoped["levels"] if lvl["code"] == "R4")
    assert r4["effective_mode"] == "blocked" and r4["source"] == "mission" and r4["global_mode"] == "auto"

    # Simulasi tidak mencatat apa pun.
    sim = db_client.post(
        f"{API}/policy/evaluate",
        headers=auth(operator_token),
        json={"risk_level": "R4", "mission_id": mission["id"]},
    ).json()
    assert sim["outcome"] == "blocked"
    assert db_client.get(f"{API}/action-requests", headers=auth(manager_token)).json() == []

    # Reset override misi → kembali ke global.
    reset = db_client.put(
        f"{API}/policy/R4", headers=auth(manager_token), json={"mode": None, "mission_id": mission["id"]}
    ).json()
    assert next(lvl for lvl in reset["levels"] if lvl["code"] == "R4")["source"] == "global"


def test_database_rejects_auto_for_r3_r5(db_ready: str) -> None:
    with get_session_factory()() as db:
        for code in ("R3", "R5"):
            db.add(AutonomyPolicy(mission_id=None, risk_level=code, mode="auto"))
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()


def test_r5_requires_approval_even_if_policy_store_is_tampered(
    db_ready: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = policy_service._overrides

    def tampered(db, mission_id):  # type: ignore[no-untyped-def]
        global_modes, mission_modes = original(db, mission_id)
        return {**global_modes, "R3": "auto", "R5": "auto"}, {**mission_modes, "R5": "auto"}

    monkeypatch.setattr(policy_service, "_overrides", tampered)
    assert evaluate("R5").outcome == "requires_approval"
    assert evaluate("R3").outcome == "requires_approval"
    row = request_action("R5")
    assert row.status == "pending"


def test_agents_cannot_approve_or_change_policy(db_client: TestClient, manager_token: str) -> None:
    pending = request_action("R4")
    assert pending.status == "pending"
    with get_session_factory()() as db:
        for actor in (AGENT, SYSTEM):
            with pytest.raises(ForbiddenError):
                policy_service.decide(db, get_settings(), actor, pending.id, approve=True)
            with pytest.raises(ForbiddenError):
                policy_service.update_policy(db, actor, risk_level_code="R4", mode="auto")
        # Agent yang "menyamar" dengan permission manusia tetap ditolak.
        fake = policy_service.PolicyActor(
            kind="agent", label="ai-ceo", permissions=frozenset({"approval:decide"})
        )
        with pytest.raises(ForbiddenError):
            policy_service.decide(db, get_settings(), fake, pending.id, approve=True)
        assert db.get(ActionRequest, pending.id).status == "pending"  # type: ignore[union-attr]
        assert db.scalar(select(AutonomyPolicy)) is None
    denied = [e for e in audit("action_request.approve") if e.outcome == "denied"]
    assert {e.actor_type for e in denied} == {"agent", "system"}


def test_manager_decisions_on_action_requests(
    db_client: TestClient, manager_token: str, operator_token: str
) -> None:
    r4 = request_action("R4")
    r3 = request_action("R3")
    r1 = request_action("R1")
    assert r1.status == "allowed"
    listed = db_client.get(
        f"{API}/action-requests", params={"status": "pending"}, headers=auth(operator_token)
    )
    assert {r["id"] for r in listed.json()} == {str(r4.id), str(r3.id)}
    assert FAKE_KEY not in listed.text  # payload disensor

    url = f"{API}/action-requests/{r4.id}/decision"
    assert db_client.post(url, headers=auth(operator_token), json={"decision": "approve"}).status_code == 403
    ok = db_client.post(url, headers=auth(manager_token), json={"decision": "approve", "note": "silakan"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved"
    assert db_client.post(url, headers=auth(manager_token), json={"decision": "reject"}).status_code == 409

    # Publikasi (R3) wajib lewat Approval Center + Review Package (Phase 8), bukan di sini.
    url3 = f"{API}/action-requests/{r3.id}/decision"
    assert db_client.post(url3, headers=auth(manager_token), json={"decision": "approve"}).status_code == 409
    rejected = db_client.post(url3, headers=auth(manager_token), json={"decision": "reject", "note": "tidak"})
    assert rejected.json()["status"] == "rejected"
    assert audit("action_request.approve") and audit("action_request.reject")


def test_paused_mission_only_allows_reads(db_client: TestClient, manager_token: str) -> None:
    mission = create_mission(db_client, manager_token)
    set_status(db_client, manager_token, mission["id"], "start")
    assert evaluate("R1", mission["id"]).outcome == "allowed"
    set_status(db_client, manager_token, mission["id"], "pause")
    assert evaluate("R0", mission["id"]).outcome == "allowed"
    for level in ("R1", "R2", "R4"):
        assert evaluate(level, mission["id"]).outcome == "blocked"


# ---------------------------------------------------------------------------- kill switch


def test_global_kill_switch_stops_r2_to_r5_immediately(db_client: TestClient, manager_token: str) -> None:
    mission = create_mission(db_client, manager_token)
    set_status(db_client, manager_token, mission["id"], "start")
    pending = request_action("R4", mission["id"])
    pending_r5 = request_action("R5")
    assert request_action("R2", mission["id"]).status == "allowed"

    missing_reason = db_client.post(f"{API}/kill-switch", headers=auth(manager_token), json={"active": True})
    assert missing_reason.status_code == 422
    on = db_client.post(
        f"{API}/kill-switch", headers=auth(manager_token), json={"active": True, "reason": "Darurat: uji"}
    )
    assert on.status_code == 200 and on.json()["active"] is True
    assert on.json()["stopped_levels"] == ["R2", "R3", "R4", "R5"]

    for level in ("R2", "R3", "R4", "R5"):
        decision = evaluate(level, mission["id"])
        assert decision.outcome == "blocked" and decision.kill_switch_active
        assert request_action(level, mission["id"]).status == "blocked"
    assert evaluate("R0", mission["id"]).outcome == "allowed"
    assert evaluate("R1", mission["id"]).outcome == "allowed"

    with get_session_factory()() as db:
        assert db.get(ActionRequest, pending.id).status == "cancelled"  # type: ignore[union-attr]
        assert db.get(ActionRequest, pending_r5.id).status == "cancelled"  # type: ignore[union-attr]
    summary = db_client.get(f"{API}/dashboard/summary", headers=auth(manager_token)).json()
    assert summary["kill_switch"]["active"] is True and summary["safety"]["kill_switch"] is True

    off = db_client.post(f"{API}/kill-switch", headers=auth(manager_token), json={"active": False})
    assert off.json()["active"] is False
    assert evaluate("R2", mission["id"]).outcome == "allowed"
    assert audit("kill_switch.activate") and audit("kill_switch.deactivate")


def test_approval_blocked_while_kill_switch_active(db_client: TestClient, manager_token: str) -> None:
    pending = request_action("R4")
    with get_session_factory()() as db:
        # Aktifkan tanpa membatalkan antrean (mis. baris dibuat bersamaan) → approve tetap ditolak.
        db.execute(
            text("INSERT INTO system_settings (key, value) VALUES ('kill_switch', '{\"active\": true}')")
        )
        db.commit()
        with pytest.raises(ConflictError):
            policy_service.decide(db, get_settings(), manager_actor(), pending.id, approve=True)


def test_kill_switch_control_rules(
    db_client: TestClient, manager_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    with get_session_factory()() as db:
        with pytest.raises(ForbiddenError):
            policy_service.set_global_kill_switch(db, settings, AGENT, active=True, reason="agent")
        # Sistem (mis. Budget Engine) boleh mengaktifkan, tapi tidak boleh mematikan.
        state = policy_service.set_global_kill_switch(
            db, settings, SYSTEM, active=True, reason="budget habis"
        )
        assert state.active
        with pytest.raises(ForbiddenError):
            policy_service.set_global_kill_switch(db, settings, SYSTEM, active=False, reason="")
        assert (
            policy_service.set_global_kill_switch(
                db, settings, manager_actor(), active=False, reason=""
            ).active
            is False
        )

    # KILL_SWITCH=true di .env tidak dapat dimatikan dari dashboard.
    monkeypatch.setattr(settings, "kill_switch", True)
    status = db_client.get(f"{API}/kill-switch", headers=auth(manager_token)).json()
    assert status["active"] is True and status["env_forced"] is True
    off = db_client.post(f"{API}/kill-switch", headers=auth(manager_token), json={"active": False})
    assert off.status_code == 409
    assert evaluate("R2").outcome == "blocked"


def test_mission_kill_switch_only_affects_that_mission(db_client: TestClient, manager_token: str) -> None:
    a = create_mission(db_client, manager_token, name="Misi A")
    b = create_mission(db_client, manager_token, name="Misi B")
    for m in (a, b):
        set_status(db_client, manager_token, m["id"], "start")
    pending_a = request_action("R4", a["id"])
    pending_b = request_action("R4", b["id"])
    response = db_client.post(
        f"{API}/missions/{a['id']}/kill-switch",
        headers=auth(manager_token),
        json={"active": True, "reason": "cek"},
    )
    assert response.status_code == 200 and response.json()["kill_switch"] is True
    assert evaluate("R2", a["id"]).outcome == "blocked"
    assert evaluate("R2", b["id"]).outcome == "allowed"
    with get_session_factory()() as db:
        assert db.get(ActionRequest, pending_a.id).status == "cancelled"  # type: ignore[union-attr]
        assert db.get(ActionRequest, pending_b.id).status == "pending"  # type: ignore[union-attr]
    db_client.post(
        f"{API}/missions/{a['id']}/kill-switch", headers=auth(manager_token), json={"active": False}
    )
    assert evaluate("R2", a["id"]).outcome == "allowed"


# ---------------------------------------------------------------------------- settings & dashboard


def test_settings_view_and_updates(db_client: TestClient, manager_token: str, operator_token: str) -> None:
    view = db_client.get(f"{API}/settings", headers=auth(operator_token))
    assert view.status_code == 200
    body = view.json()
    assert all(item["can_edit"] is False for item in body["editable"])
    locked = {item["key"]: item["value"] for item in body["locked"]}
    assert locked["require_manager_review_before_upload"] is True
    assert locked["allow_unapproved_publish"] is False
    assert any(p["value"] == "mock" and "MOCK" in p["note"] for p in body["providers"])
    assert get_settings().jwt_secret.get_secret_value() not in view.text

    denied = db_client.patch(
        f"{API}/settings", headers=auth(operator_token), json={"values": {"approval_expiry_days": 3}}
    )
    assert denied.status_code == 403
    for key, value in (
        ("require_manager_review_before_upload", False),
        ("allow_unapproved_publish", True),
        ("kill_switch", False),
        ("jwt_secret", "x"),
    ):
        response = db_client.patch(
            f"{API}/settings", headers=auth(manager_token), json={"values": {key: value}}
        )
        assert response.status_code == 403, key
    for value in (0, 31, "abc", 2.5):
        response = db_client.patch(
            f"{API}/settings", headers=auth(manager_token), json={"values": {"approval_expiry_days": value}}
        )
        assert response.status_code == 422, value

    ok = db_client.patch(
        f"{API}/settings",
        headers=auth(manager_token),
        json={"values": {"approval_expiry_days": 3, "daily_budget_limit": 12.345}},
    )
    assert ok.status_code == 200, ok.text
    items = {item["key"]: item for item in ok.json()["editable"]}
    assert (
        items["approval_expiry_days"]["value"] == 3 and items["approval_expiry_days"]["source"] == "database"
    )
    assert items["daily_budget_limit"]["value"] == 12.35
    summary = db_client.get(f"{API}/dashboard/summary", headers=auth(manager_token)).json()
    assert summary["safety"]["approval_expiry_days"] == 3

    reset = db_client.patch(
        f"{API}/settings", headers=auth(manager_token), json={"reset": ["approval_expiry_days"]}
    ).json()
    item = next(i for i in reset["editable"] if i["key"] == "approval_expiry_days")
    assert item["source"] == "env" and item["value"] == get_settings().approval_expiry_days
    events = audit("settings.update")
    assert {e.outcome for e in events} == {"success", "denied"}


def test_dashboard_summary_uses_real_mission_data(
    db_client: TestClient, manager_token: str, viewer_token: str
) -> None:
    a = create_mission(db_client, manager_token, name="Misi A")
    b = create_mission(db_client, manager_token, name="Misi B")
    set_status(db_client, manager_token, a["id"], "start")
    request_action("R4", a["id"])

    summary = db_client.get(f"{API}/dashboard/summary", headers=auth(viewer_token)).json()
    metrics = {m["key"]: m for m in summary["metrics"]}
    assert metrics["missions"]["value"] == 2
    assert metrics["missions_running"]["value"] == 1
    assert metrics["approval_queue"]["value"] == 1
    assert metrics["ai_employees"]["value"] == 3 and metrics["ai_employees"]["available"] is True
    assert summary["mission_status_counts"]["running"] == 1 and summary["mission_status_counts"]["draft"] == 1
    assert {k["mission_name"] for k in summary["kpis"]} == {"Misi A"}  # hanya misi berjalan/dijeda
    assert summary["scope"]["mission_id"] is None

    scoped = db_client.get(
        f"{API}/dashboard/summary", params={"mission_id": b["id"]}, headers=auth(viewer_token)
    ).json()
    scoped_metrics = {m["key"]: m["value"] for m in scoped["metrics"]}
    assert scoped["scope"]["mission_name"] == "Misi B"
    assert scoped_metrics["approval_queue"] == 0 and scoped_metrics["missions_running"] == 0
    assert [m["name"] for m in scoped["missions"]] == ["Misi B"]
    missing = db_client.get(
        f"{API}/dashboard/summary", params={"mission_id": str(uuid.uuid4())}, headers=auth(viewer_token)
    )
    assert missing.status_code == 404
