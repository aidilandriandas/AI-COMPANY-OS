"""Fixture tes.

Tes yang butuh database memakai database TERPISAH `<nama>_test` yang dibuat ulang setiap sesi
pytest, sehingga data development tidak pernah tersentuh. Bila PostgreSQL/Redis tidak berjalan,
tes tersebut di-skip dengan pesan jelas.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from backend.app.core.config import PROJECT_ROOT, Settings, get_settings

TEST_JWT_SECRET = "test-jwt-secret-" + "x" * 40
MANAGER_PASSWORD = "Kopi-Pagi-2026!"
OPERATOR_PASSWORD = "Teh-Sore-2026!"
VIEWER_PASSWORD = "Susu-Malam-2026!"


def _clear_caches() -> None:
    from backend.app.database.engine import get_engine
    from backend.app.database.redis_client import get_redis
    from backend.app.database.session import get_session_factory

    get_settings.cache_clear()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_redis.cache_clear()


@pytest.fixture(scope="session")
def test_database_url() -> Iterator[str | None]:
    """Membuat database tes baru + menjalankan migrasi. None bila PostgreSQL tidak tersedia."""
    base_url = make_url(Settings().database_url)
    test_url = base_url.set(database=f"{base_url.database}_test")
    admin = create_engine(base_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{test_url.database}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{test_url.database}"'))
    except Exception:  # noqa: BLE001
        yield None
        return
    finally:
        admin.dispose()

    url = test_url.render_as_string(hide_password=False)
    from alembic import command
    from alembic.config import Config

    os.environ["DATABASE_URL"] = url
    _clear_caches()
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "backend" / "migrations"))
    command.upgrade(cfg, "head")
    yield url


@pytest.fixture()
def tmp_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Settings]:
    """Settings dengan vault, storage, dan log di direktori sementara."""
    monkeypatch.setenv("BRAIN_VAULT_PATH", str(tmp_path / "brain"))
    monkeypatch.setenv("STORAGE_PATH", str(tmp_path / "storage"))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("BACKUP_PATH", str(tmp_path / "backups"))
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    _clear_caches()
    yield get_settings()
    _clear_caches()


@pytest.fixture()
def db_ready(
    test_database_url: str | None, tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> Iterator[str]:
    if test_database_url is None:
        pytest.skip("PostgreSQL tidak berjalan. Jalankan: docker compose up -d")
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    _clear_caches()
    engine = create_engine(test_database_url)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM notifications"))
        conn.execute(text("DELETE FROM oauth_states"))
        conn.execute(text("DELETE FROM publishing_channels"))
        conn.execute(text("DELETE FROM office_events"))
        conn.execute(text("DELETE FROM employee_messages"))
        conn.execute(text("DELETE FROM task_runs"))
        conn.execute(text("DELETE FROM tasks"))
        conn.execute(text("DELETE FROM artifacts"))
        conn.execute(text("DELETE FROM mission_plans"))
        conn.execute(text("DELETE FROM ai_employees"))
        conn.execute(text("DELETE FROM departments"))
        conn.execute(text("DELETE FROM agent_templates WHERE NOT is_builtin"))
        conn.execute(text("DELETE FROM mission_templates WHERE NOT is_builtin"))
        conn.execute(text("DELETE FROM action_requests"))
        conn.execute(text("DELETE FROM autonomy_policies"))
        conn.execute(text("DELETE FROM missions"))
        conn.execute(text("DELETE FROM system_settings"))
        conn.execute(text("DELETE FROM context_snapshots"))
        conn.execute(text("DELETE FROM memory_notes"))
        conn.execute(text("DELETE FROM sessions"))
        conn.execute(text("DELETE FROM user_roles"))
        conn.execute(text("DELETE FROM users"))
    engine.dispose()
    yield test_database_url
    _clear_caches()


@pytest.fixture()
def client(tmp_settings: Settings) -> Iterator[TestClient]:
    """Client tanpa database (untuk endpoint publik)."""
    from backend.app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def db_client(db_ready: str) -> Iterator[TestClient]:
    from backend.app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


def make_user(username: str, password: str, roles: list[str]) -> None:
    from backend.app.database.session import get_session_factory
    from backend.app.services.users import create_user

    with get_session_factory()() as db:
        create_user(
            db,
            username=username,
            email=f"{username}@example.com",
            full_name=username.title(),
            password=password,
            role_names=roles,
            password_min_length=12,
        )
        db.commit()


def login(client: TestClient, username: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"login": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.fixture()
def manager_token(db_client: TestClient) -> str:
    make_user("boss", MANAGER_PASSWORD, ["manager"])
    return login(db_client, "boss", MANAGER_PASSWORD)


@pytest.fixture()
def operator_token(db_client: TestClient) -> str:
    make_user("operator1", OPERATOR_PASSWORD, ["operator"])
    return login(db_client, "operator1", OPERATOR_PASSWORD)


@pytest.fixture()
def viewer_token(db_client: TestClient) -> str:
    make_user("viewer1", VIEWER_PASSWORD, ["viewer"])
    return login(db_client, "viewer1", VIEWER_PASSWORD)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
