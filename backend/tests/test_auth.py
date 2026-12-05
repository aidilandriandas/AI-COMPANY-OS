"""Login, JWT/sesi, refresh rotation, logout, lockout, ganti password."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import ActivityLog, User, UserSession
from backend.app.security.passwords import hash_password, validate_password_strength, verify_password
from backend.tests.conftest import MANAGER_PASSWORD, auth, login, make_user

pytestmark = pytest.mark.integration


def _audit(action: str) -> list[ActivityLog]:
    with get_session_factory()() as db:
        return list(
            db.scalars(
                select(ActivityLog).where(ActivityLog.action == action).order_by(ActivityLog.created_at)
            )
        )


# ---------- password ----------


def test_password_hash_is_argon2_and_verifies() -> None:
    hashed = hash_password("Kuat-Sekali-123")
    assert hashed.startswith("$argon2id$")
    assert "Kuat-Sekali-123" not in hashed
    assert verify_password(hashed, "Kuat-Sekali-123")
    assert not verify_password(hashed, "salah")
    assert not verify_password("bukan-hash", "x")


def test_password_policy() -> None:
    assert validate_password_strength("pendek", 12)
    assert validate_password_strength("semuahurufkecilpanjang", 12)
    assert validate_password_strength("Boss-Password-1", 12, username="boss")
    assert validate_password_strength("Kopi-Pagi-2026!", 12, username="manager") == []


# ---------- login ----------


def test_login_success_returns_token_cookie_and_me(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    response = db_client.post(
        "/api/v1/auth/login", json={"login": "BOSS@example.com", "password": MANAGER_PASSWORD}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["roles"] == ["manager"]
    assert "approval:decide" in body["user"]["permissions"]
    assert "password" not in str(body).lower().replace("change_password", "")

    cookie = response.headers["set-cookie"]
    assert "aicos_refresh=" in cookie
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api/v1/auth" in cookie

    me = db_client.get("/api/v1/auth/me", headers=auth(body["access_token"]))
    assert me.status_code == 200 and me.json()["username"] == "boss"
    assert _audit("auth.login")[-1].outcome == "success"


def test_login_wrong_password_and_unknown_user_give_same_message(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    wrong = db_client.post("/api/v1/auth/login", json={"login": "boss", "password": "Salah-Banget-1"})
    unknown = db_client.post("/api/v1/auth/login", json={"login": "siapa", "password": "Salah-Banget-1"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"]
    reasons = [e.details.get("reason") for e in _audit("auth.login")[-2:]]
    assert reasons == ["bad_password", "unknown_user"]


def test_password_never_written_to_audit_log(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    db_client.post("/api/v1/auth/login", json={"login": "boss", "password": "Rahasia-Salah-99"})
    for entry in _audit("auth.login"):
        assert "Rahasia-Salah-99" not in str(entry.details)
        assert MANAGER_PASSWORD not in str(entry.details)


def test_account_locks_after_repeated_failures(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    limit = get_settings().login_max_failed_attempts
    for _ in range(limit):
        assert (
            db_client.post(
                "/api/v1/auth/login", json={"login": "boss", "password": "Salah-Banget-1"}
            ).status_code
            == 401
        )
    locked = db_client.post("/api/v1/auth/login", json={"login": "boss", "password": MANAGER_PASSWORD})
    assert locked.status_code == 423
    assert "dikunci" in locked.json()["detail"]

    with get_session_factory()() as db:  # simulasikan waktu kunci sudah lewat
        user = db.scalar(select(User).where(User.username == "boss"))
        user.locked_until = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert (
        db_client.post("/api/v1/auth/login", json={"login": "boss", "password": MANAGER_PASSWORD}).status_code
        == 200
    )


def test_inactive_user_cannot_login(db_client: TestClient) -> None:
    make_user("mantan", "Sudah-Keluar-2026", ["viewer"])
    with get_session_factory()() as db:
        db.scalar(select(User).where(User.username == "mantan")).is_active = False
        db.commit()
    assert (
        db_client.post(
            "/api/v1/auth/login", json={"login": "mantan", "password": "Sudah-Keluar-2026"}
        ).status_code
        == 401
    )


# ---------- token & sesi ----------


def test_tampered_or_expired_token_rejected(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    token = login(db_client, "boss", MANAGER_PASSWORD)
    payload = jwt.decode(token, options={"verify_signature": False})

    forged = jwt.encode(payload, "kunci-penyerang-" + "z" * 40, algorithm="HS256")
    assert db_client.get("/api/v1/auth/me", headers=auth(forged)).status_code == 401

    secret = get_settings().jwt_secret.get_secret_value()
    expired = jwt.encode(
        {**payload, "exp": int(datetime.now(UTC).timestamp()) - 10}, secret, algorithm="HS256"
    )
    assert db_client.get("/api/v1/auth/me", headers=auth(expired)).status_code == 401

    none_alg = jwt.encode(payload, None, algorithm="none")  # type: ignore[arg-type]
    assert db_client.get("/api/v1/auth/me", headers=auth(none_alg)).status_code == 401


def test_logout_revokes_session_immediately(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    token = login(db_client, "boss", MANAGER_PASSWORD)
    assert db_client.post("/api/v1/auth/logout", headers=auth(token)).status_code == 204
    # access token belum kedaluwarsa, tapi sesinya sudah dicabut
    assert db_client.get("/api/v1/auth/me", headers=auth(token)).status_code == 401
    assert db_client.post("/api/v1/auth/refresh").status_code == 401


def test_refresh_rotates_token(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    login(db_client, "boss", MANAGER_PASSWORD)
    first_cookie = db_client.cookies.get("aicos_refresh")
    response = db_client.post("/api/v1/auth/refresh")
    assert response.status_code == 200
    new_cookie = db_client.cookies.get("aicos_refresh")
    assert new_cookie and new_cookie != first_cookie
    assert db_client.get("/api/v1/auth/me", headers=auth(response.json()["access_token"])).status_code == 200


def test_refresh_token_reuse_revokes_all_sessions(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    access = login(db_client, "boss", MANAGER_PASSWORD)
    stolen = db_client.cookies.get("aicos_refresh")
    assert db_client.post("/api/v1/auth/refresh").status_code == 200  # pemilik sah memutar token

    db_client.cookies.clear()
    db_client.cookies.set("aicos_refresh", stolen, path="/api/v1/auth")  # penyerang memakai token lama
    assert db_client.post("/api/v1/auth/refresh").status_code == 401

    with get_session_factory()() as db:
        sessions = list(db.scalars(select(UserSession)))
        assert sessions and all(s.revoked_reason == "refresh_token_reuse" for s in sessions)
    assert db_client.get("/api/v1/auth/me", headers=auth(access)).status_code == 401
    assert _audit("auth.refresh_reuse_detected")


def test_refresh_token_stored_only_as_hash(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    login(db_client, "boss", MANAGER_PASSWORD)
    cookie = db_client.cookies.get("aicos_refresh")
    with get_session_factory()() as db:
        session = db.scalar(select(UserSession))
        assert session.refresh_token_hash != cookie and len(session.refresh_token_hash) == 64


def test_list_and_revoke_own_sessions(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    t1 = login(db_client, "boss", MANAGER_PASSWORD)
    t2 = login(db_client, "boss", MANAGER_PASSWORD)
    sessions = db_client.get("/api/v1/auth/sessions", headers=auth(t1)).json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    other = next(s for s in sessions if not s["current"])
    assert db_client.delete(f"/api/v1/auth/sessions/{other['id']}", headers=auth(t1)).status_code == 204
    assert db_client.get("/api/v1/auth/me", headers=auth(t2)).status_code == 401
    assert db_client.get("/api/v1/auth/me", headers=auth(t1)).status_code == 200


def test_change_password_revokes_other_sessions(db_client: TestClient) -> None:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    t1 = login(db_client, "boss", MANAGER_PASSWORD)
    t2 = login(db_client, "boss", MANAGER_PASSWORD)
    bad = db_client.post(
        "/api/v1/auth/change-password",
        headers=auth(t1),
        json={"current_password": "salah", "new_password": "Baru-Lagi-2027!"},
    )
    assert bad.status_code == 400
    weak = db_client.post(
        "/api/v1/auth/change-password",
        headers=auth(t1),
        json={"current_password": MANAGER_PASSWORD, "new_password": "lemah"},
    )
    assert weak.status_code == 400
    ok = db_client.post(
        "/api/v1/auth/change-password",
        headers=auth(t1),
        json={"current_password": MANAGER_PASSWORD, "new_password": "Baru-Lagi-2027!"},
    )
    assert ok.status_code == 204
    assert db_client.get("/api/v1/auth/me", headers=auth(t1)).status_code == 200
    assert db_client.get("/api/v1/auth/me", headers=auth(t2)).status_code == 401
    assert (
        db_client.post(
            "/api/v1/auth/login", json={"login": "boss", "password": "Baru-Lagi-2027!"}
        ).status_code
        == 200
    )
