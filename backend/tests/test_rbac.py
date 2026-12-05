"""RBAC, manajemen user, dan audit log."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError

from backend.app.database.session import get_session_factory
from backend.app.models import ActivityLog, Role
from backend.app.security.permissions import MANAGER_ONLY_PERMISSIONS, PERMISSIONS, ROLES
from backend.tests.conftest import auth, login, make_user

pytestmark = pytest.mark.integration


def test_catalog_only_manager_has_approval() -> None:
    for name, (_, perms) in ROLES.items():
        if name != "manager":
            assert "approval:decide" not in perms
    assert ROLES["manager"][1] == frozenset(PERMISSIONS)


def test_database_roles_match_catalog(db_ready: str) -> None:
    with get_session_factory()() as db:
        roles = {r.name: {p.code for p in r.permissions} for r in db.scalars(select(Role))}
    assert roles == {name: set(perms) for name, (_, perms) in ROLES.items()}
    for name, perms in roles.items():
        if name != "manager":
            assert not perms & MANAGER_ONLY_PERMISSIONS


def test_operator_can_read_dashboard_but_not_audit_or_manage_users(
    db_client: TestClient, operator_token: str
) -> None:
    assert db_client.get("/api/v1/dashboard/summary", headers=auth(operator_token)).status_code == 200
    assert db_client.get("/api/v1/users", headers=auth(operator_token)).status_code == 200
    assert db_client.get("/api/v1/audit-logs", headers=auth(operator_token)).status_code == 403
    created = db_client.post(
        "/api/v1/users",
        headers=auth(operator_token),
        json={"username": "x", "email": "x@example.com", "password": "Sesuatu-Kuat-1", "roles": ["manager"]},
    )
    assert created.status_code == 403


def test_viewer_cannot_see_health_details(db_client: TestClient) -> None:
    make_user("tamu", "Cuma-Lihat-2026", ["viewer"])
    token = login(db_client, "tamu", "Cuma-Lihat-2026")
    assert db_client.get("/api/v1/dashboard/summary", headers=auth(token)).status_code == 200
    assert db_client.get("/api/v1/health", headers=auth(token)).status_code == 403


def test_denied_access_is_audited(db_client: TestClient, operator_token: str, manager_token: str) -> None:
    db_client.get("/api/v1/audit-logs", headers=auth(operator_token))
    logs = db_client.get("/api/v1/audit-logs?action=access.denied", headers=auth(manager_token)).json()
    entry = logs["items"][0]
    assert entry["outcome"] == "denied"
    assert entry["actor_label"] == "operator1"
    assert entry["details"]["missing_permissions"] == ["audit:read"]


def test_manager_creates_and_updates_users(db_client: TestClient, manager_token: str) -> None:
    created = db_client.post(
        "/api/v1/users",
        headers=auth(manager_token),
        json={
            "username": "asisten",
            "email": "asisten@example.com",
            "password": "Bantu-Kerja-2026",
            "roles": ["operator"],
        },
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]
    assert created.json()["roles"] == ["operator"]

    dup = db_client.post(
        "/api/v1/users",
        headers=auth(manager_token),
        json={
            "username": "asisten",
            "email": "lain@example.com",
            "password": "Bantu-Kerja-2026",
            "roles": ["operator"],
        },
    )
    assert dup.status_code == 409
    weak = db_client.post(
        "/api/v1/users",
        headers=auth(manager_token),
        json={"username": "lemah", "email": "lemah@example.com", "password": "123", "roles": ["viewer"]},
    )
    assert weak.status_code == 400
    unknown_role = db_client.post(
        "/api/v1/users",
        headers=auth(manager_token),
        json={
            "username": "ai_ceo",
            "email": "ceo@example.com",
            "password": "Bantu-Kerja-2026",
            "roles": ["ceo"],
        },
    )
    assert unknown_role.status_code == 400

    token = login(db_client, "asisten", "Bantu-Kerja-2026")
    updated = db_client.patch(
        f"/api/v1/users/{user_id}", headers=auth(manager_token), json={"is_active": False}
    )
    assert updated.status_code == 200 and updated.json()["is_active"] is False
    # Menonaktifkan user langsung mencabut sesinya
    assert db_client.get("/api/v1/auth/me", headers=auth(token)).status_code == 401

    actions = [
        e["action"]
        for e in db_client.get("/api/v1/audit-logs?action=user.", headers=auth(manager_token)).json()["items"]
    ]
    assert "user.create" in actions and "user.update" in actions


def test_last_manager_cannot_be_removed_or_self_deactivated(
    db_client: TestClient, manager_token: str
) -> None:
    me = db_client.get("/api/v1/auth/me", headers=auth(manager_token)).json()
    demote = db_client.patch(
        f"/api/v1/users/{me['id']}", headers=auth(manager_token), json={"roles": ["viewer"]}
    )
    assert demote.status_code == 409
    deactivate = db_client.patch(
        f"/api/v1/users/{me['id']}", headers=auth(manager_token), json={"is_active": False}
    )
    assert deactivate.status_code == 409


def test_roles_endpoint(db_client: TestClient, manager_token: str) -> None:
    roles = {r["name"]: r for r in db_client.get("/api/v1/roles", headers=auth(manager_token)).json()}
    assert set(roles) == {"manager", "operator", "viewer"}
    assert "approval:decide" in roles["manager"]["permissions"]
    assert "approval:decide" not in roles["operator"]["permissions"]


def test_audit_log_filter_and_pagination(db_client: TestClient, manager_token: str) -> None:
    for _ in range(3):
        db_client.post("/api/v1/auth/login", json={"login": "boss", "password": "Salah-Banget-1"})
    page = db_client.get(
        "/api/v1/audit-logs?action=auth.login&outcome=failure&limit=2", headers=auth(manager_token)
    ).json()
    assert len(page["items"]) == 2 and page["total"] >= 3
    assert all(i["outcome"] == "failure" for i in page["items"])
    assert page["items"][0]["created_at"] >= page["items"][1]["created_at"]


def test_audit_log_is_append_only(db_ready: str, db_client: TestClient, manager_token: str) -> None:
    engine = create_engine(db_ready)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM activity_logs")).scalar_one() > 0
    for sql in (
        "UPDATE activity_logs SET action = 'diubah'",
        "DELETE FROM activity_logs",
        "TRUNCATE activity_logs",
    ):
        with pytest.raises(DBAPIError, match="append-only"), engine.begin() as conn:
            conn.execute(text(sql))
    engine.dispose()
    with get_session_factory()() as db:
        assert db.scalar(select(ActivityLog).where(ActivityLog.action == "diubah")) is None
