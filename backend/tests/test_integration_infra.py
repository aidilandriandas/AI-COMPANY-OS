"""Tes integrasi terhadap PostgreSQL & Redis NYATA (docker compose up -d).

Dilewati (skip) dengan pesan jelas bila infrastruktur tidak berjalan.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.app.core.config import get_settings
from backend.app.database.engine import get_engine
from backend.app.database.redis_client import get_redis

pytestmark = pytest.mark.integration


def _infra_available() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        get_redis().ping()
        return True
    except Exception:
        return False


@pytest.fixture(scope="module", autouse=True)
def require_infra() -> None:
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_redis.cache_clear()
    if not _infra_available():
        pytest.skip("PostgreSQL/Redis tidak berjalan. Jalankan: docker compose up -d")


def test_postgres_query_and_transaction_rollback() -> None:
    engine = get_engine()
    with engine.connect() as conn:
        trans = conn.begin()
        conn.execute(text("CREATE TEMP TABLE aicos_probe (id int)"))
        conn.execute(text("INSERT INTO aicos_probe VALUES (1)"))
        assert conn.execute(text("SELECT count(*) FROM aicos_probe")).scalar_one() == 1
        trans.rollback()


def test_pgvector_extension_active_and_working() -> None:
    with get_engine().connect() as conn:
        version = conn.execute(
            text("SELECT extversion FROM pg_extension WHERE extname='vector'")
        ).scalar_one_or_none()
        assert version is not None, "Jalankan: uv run alembic upgrade head"
        distance = conn.execute(text("SELECT '[1,2,3]'::vector <-> '[1,2,4]'::vector")).scalar_one()
        assert distance == pytest.approx(1.0)


def test_redis_set_get_expire() -> None:
    client = get_redis()
    key = f"aicos:test:{uuid.uuid4().hex}"
    client.set(key, "halo", ex=10)
    assert client.get(key) == "halo"
    assert 0 < client.ttl(key) <= 10
    client.delete(key)


def test_health_report_with_real_infra(client: TestClient) -> None:
    import asyncio

    from backend.app.services.health import build_health_report

    report = asyncio.run(build_health_report(get_settings()))
    assert report.components["database"].status == "ok"
    assert report.components["database"].details["pgvector_installed"] is True
    assert report.components["redis"].status == "ok"
    assert report.status == "ok"
    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200 and ready.json()["status"] == "ok"
