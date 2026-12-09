"""Tes API: endpoint publik vs endpoint yang butuh login."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.app.schemas.health import ComponentHealth
from backend.app.services import health as health_service
from backend.tests.conftest import auth


def _ok(name: str):  # type: ignore[no-untyped-def]
    return lambda: ComponentHealth(name=name, status="ok", message="ok")


@pytest.fixture()
def healthy_infra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health_service, "check_database", _ok("PostgreSQL"))
    monkeypatch.setattr(health_service, "check_redis", _ok("Redis"))


# ---------- endpoint publik ----------


def test_liveness_is_public(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"]


def test_system_info_is_public_and_current_phase(client: TestClient) -> None:
    body = client.get("/api/v1/system/info").json()
    assert body["phase"] == 10


def test_ready_is_public_but_has_no_details(client: TestClient, healthy_infra: None) -> None:
    body = client.get("/api/v1/health/ready").json()
    assert set(body) == {"status", "components"}
    assert all(isinstance(v, str) for v in body["components"].values())
    assert "path" not in str(body)


def test_ready_returns_503_when_database_down(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        health_service,
        "check_database",
        lambda: ComponentHealth(name="PostgreSQL", status="down", message="mati"),
    )
    monkeypatch.setattr(health_service, "check_redis", _ok("Redis"))
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503


def test_brain_vault_created_on_startup(client: TestClient, tmp_settings) -> None:  # type: ignore[no-untyped-def]
    assert (tmp_settings.brain_path / "00-company" / "README.md").is_file()
    assert (tmp_settings.storage_root / "temp").is_dir()


@pytest.mark.parametrize(
    "path",
    ["/api/v1/health", "/api/v1/dashboard/summary", "/api/v1/users", "/api/v1/audit-logs", "/api/v1/auth/me"],
)
def test_protected_endpoints_require_login(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Bearer"


def test_garbage_token_rejected(client: TestClient) -> None:
    assert client.get("/api/v1/dashboard/summary", headers=auth("bukan.token.valid")).status_code == 401


def test_cors_allows_dev_frontend_only(client: TestClient) -> None:
    allowed = client.options(
        "/api/v1/health/live",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    denied = client.options(
        "/api/v1/health/live",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in denied.headers


# ---------- endpoint terautentikasi ----------


def test_health_reports_all_components(
    db_client: TestClient, manager_token: str, healthy_infra: None
) -> None:
    body = db_client.get("/api/v1/health", headers=auth(manager_token)).json()
    assert set(body["components"]) == {"backend", "database", "redis", "ai_provider", "storage", "brain"}
    assert body["components"]["ai_provider"]["status"] == "mock"
    assert body["components"]["brain"]["status"] == "ok"
    assert body["phase"] == 10


def test_slow_check_times_out_instead_of_hanging(
    db_client: TestClient, manager_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "health_check_timeout_seconds", 0.1)

    def slow() -> ComponentHealth:
        time.sleep(5)
        return ComponentHealth(name="Redis", status="ok", message="ok")

    monkeypatch.setattr(health_service, "check_redis", slow)
    monkeypatch.setattr(health_service, "check_database", _ok("PostgreSQL"))
    start = time.perf_counter()
    body = db_client.get("/api/v1/health", headers=auth(manager_token)).json()
    assert time.perf_counter() - start < 4
    assert body["components"]["redis"]["status"] == "down"


def test_dashboard_summary_has_no_fake_numbers(db_client: TestClient, manager_token: str) -> None:
    body = db_client.get("/api/v1/dashboard/summary", headers=auth(manager_token)).json()
    for metric in body["metrics"]:
        if metric["key"] == "ai_employees":
            # Executive Layer (AI CEO, Operations Manager, Brain Keeper) selalu ada.
            assert metric["value"] == 3
        elif metric["available"]:
            # Angka nyata dari database (kosong di database tes).
            assert metric["value"] == 0
        else:
            assert metric["value"] is None
            assert metric["available_in_phase"] > 5


def test_dashboard_safety_flags(db_client: TestClient, manager_token: str) -> None:
    safety = db_client.get("/api/v1/dashboard/summary", headers=auth(manager_token)).json()["safety"]
    assert safety["manager_review_required"] is True
    assert safety["manager_review_locked"] is True
    assert safety["allow_unapproved_publish"] is False
    assert safety["publishing_enabled"] is False
    assert safety["kill_switch"] is False


def test_api_never_returns_secrets(
    db_client: TestClient, manager_token: str, monkeypatch: pytest.MonkeyPatch, healthy_infra: None
) -> None:
    from backend.app.core.config import get_settings

    secret = "sk-should-never-leak-0123456789"
    monkeypatch.setattr(get_settings(), "ai_api_key", SecretStr(secret))
    for path in [
        "/api/v1/health",
        "/api/v1/dashboard/summary",
        "/api/v1/system/info",
        "/api/openapi.json",
        "/api/v1/auth/me",
    ]:
        response = db_client.get(path, headers=auth(manager_token))
        assert secret not in response.text
        assert "password_hash" not in response.text
        assert get_settings().jwt_secret.get_secret_value() not in response.text
