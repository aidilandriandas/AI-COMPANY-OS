"""Phase 10: storage (pemakaian, kuota, temp, retensi terkonfirmasi), backup, housekeeping, integrations."""

from __future__ import annotations

import io
import json
import os
import tarfile
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import Artifact, ArtifactVersion, Mission
from backend.app.services import housekeeping, storage
from backend.app.services.errors import ConflictError
from backend.tests.conftest import auth
from backend.tests.test_orchestration import running_mission
from brain_engine.versioning.git_vault import git_available

API = "/api/v1/system"


def _old(path, hours: float) -> None:  # type: ignore[no-untyped-def]
    stamp = time.time() - hours * 3600
    os.utime(path, (stamp, stamp))


def make_version(mission_id: str, status: str, age_days: int, size: int = 2048) -> str:
    settings = get_settings()
    with get_session_factory()() as db:
        mission = db.get(Mission, uuid.UUID(mission_id))
        assert mission is not None
        slug = f"art-{uuid.uuid4().hex[:6]}"
        artifact = Artifact(mission_id=mission.id, kind="video", title=f"Video {status}", slug=slug)
        db.add(artifact)
        db.flush()
        version = ArtifactVersion(
            artifact_id=artifact.id, version=1, status=status, storage_dir=f"videos/{mission.slug}/{slug}/v1"
        )
        db.add(version)
        db.commit()
        folder = settings.storage_root / version.storage_dir
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "final.mp4").write_bytes(b"x" * size)
        db.execute(
            update(ArtifactVersion)
            .where(ArtifactVersion.id == version.id)
            .values(updated_at=datetime.now(UTC) - timedelta(days=age_days))
        )
        db.commit()
        return str(version.id)


def test_storage_usage_quota_and_temp_cleanup(
    db_client: TestClient,
    manager_token: str,
    operator_token: str,
    viewer_token: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mission = running_mission(db_client, manager_token)
    make_version(mission["id"], "approved", 1, size=5000)
    settings = get_settings()
    temp = settings.storage_root / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    (temp / "lama.wav").write_bytes(b"a" * 100)
    (temp / "baru.wav").write_bytes(b"b" * 100)
    _old(temp / "lama.wav", 48)

    assert db_client.get(f"{API}/monitor", headers=auth(viewer_token)).status_code == 403
    body = db_client.get(f"{API}/monitor", headers=auth(operator_token)).json()
    usage = body["storage"]
    assert usage["total_bytes"] >= 5200
    row = next(m for m in usage["missions"] if m["mission_id"] == mission["id"])
    assert row["bytes"] == 5000
    assert {j["job"] for j in body["housekeeping"]} == set(housekeeping.JOBS)

    assert db_client.post(f"{API}/storage/cleanup-temp", headers=auth(operator_token)).status_code == 403
    result = db_client.post(f"{API}/storage/cleanup-temp", headers=auth(manager_token)).json()
    assert result == {"files": 1, "bytes": 100}
    assert not (temp / "lama.wav").exists() and (temp / "baru.wav").exists()

    # kuota per misi: produksi baru ditolak, dengan pesan jelas
    monkeypatch.setenv("STORAGE_MAX_MISSION_GB", "0.000001")
    get_settings.cache_clear()
    with get_session_factory()() as db:
        m = db.get(Mission, uuid.UUID(mission["id"]))
        assert m is not None
        with pytest.raises(ConflictError, match="Kuota storage misi"):
            storage.ensure_quota(get_settings(), m)
    warn = db_client.get(f"{API}/monitor", headers=auth(manager_token)).json()["storage"]["warnings"]
    assert any(w["level"] == "critical" and "kuota per misi" in w["message"] for w in warn)


def test_retention_needs_manager_confirmation_and_never_touches_final(
    db_client: TestClient, manager_token: str, operator_token: str
) -> None:
    mission = running_mission(db_client, manager_token)
    old_rejected = make_version(mission["id"], "rejected", 60)
    make_version(mission["id"], "rejected", 2)  # belum cukup tua
    make_version(mission["id"], "published", 400)  # final: tidak pernah kandidat
    make_version(mission["id"], "producing", 400)  # sedang diproses: tidak pernah kandidat

    listed = db_client.get(f"{API}/storage/retention", headers=auth(operator_token)).json()
    assert [c["version_id"] for c in listed["candidates"]] == [old_rejected]
    body = {"version_ids": [old_rejected]}
    assert (
        db_client.post(f"{API}/storage/retention", headers=auth(operator_token), json=body).status_code == 403
    )
    done = db_client.post(f"{API}/storage/retention", headers=auth(manager_token), json=body)
    assert done.status_code == 200, done.text
    assert done.json()["deleted"] == 1 and done.json()["bytes"] == 2048
    with get_session_factory()() as db:
        version = db.get(ArtifactVersion, uuid.UUID(old_rejected))
        assert version is not None  # riwayat tetap ada, hanya file yang dihapus
        assert not (get_settings().storage_root / version.storage_dir).exists()
    # versi yang bukan (lagi) kandidat ditolak — tidak ada penghapusan di luar daftar yang ditinjau
    again = db_client.post(f"{API}/storage/retention", headers=auth(manager_token), json=body)
    assert again.status_code == 409


@pytest.mark.skipif(not git_available(), reason="git tidak terpasang")
def test_backup_archive_contains_database_and_vault(
    db_client: TestClient, manager_token: str, operator_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert db_client.post(f"{API}/backups", headers=auth(operator_token)).status_code == 403
    response = db_client.post(f"{API}/backups", headers=auth(manager_token))
    assert response.status_code == 201, response.text
    backup = response.json()
    if backup["status"] == "failed":
        pytest.skip(f"pg_dump tidak tersedia di lingkungan ini: {backup['error']}")
    assert backup["available"] and backup["size_bytes"] > 0 and len(backup["sha256"]) == 64

    blocked = db_client.get(f"{API}/backups/{backup['id']}/download", headers=auth(operator_token))
    assert blocked.status_code == 403
    download = db_client.get(f"{API}/backups/{backup['id']}/download", headers=auth(manager_token))
    assert download.status_code == 200
    with tarfile.open(fileobj=io.BytesIO(download.content), mode="r:gz") as tar:
        names = tar.getnames()
        manifest = json.loads(tar.extractfile("manifest.json").read())  # type: ignore[union-attr]
    assert "database.dump" in names and any(n.startswith("brain/") for n in names)
    assert manifest["database"]["format"] == "pg_dump custom" and manifest["database"]["bytes"] > 0
    assert "password" not in json.dumps(manifest).lower()

    # rotasi: BACKUP_KEEP=1 menyisakan satu arsip
    monkeypatch.setenv("BACKUP_KEEP", "1")
    get_settings.cache_clear()
    second = db_client.post(f"{API}/backups", headers=auth(manager_token)).json()
    assert second["status"] == "succeeded"
    rows = db_client.get(f"{API}/backups", headers=auth(operator_token)).json()
    assert [r["available"] for r in rows] == [True, False] and rows[1]["rotated"] is True
    assert len(list(get_settings().backup_root.glob("*.tar.gz"))) == 1


@pytest.mark.skipif(not git_available(), reason="git tidak terpasang")
def test_housekeeping_tick_runs_due_jobs_once(
    db_client: TestClient, manager_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BACKUP_INTERVAL_HOURS", "0")
    get_settings.cache_clear()
    settings = get_settings()
    now = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    with get_session_factory()() as db:
        ran = housekeeping.tick(db, settings, now=now)
        assert {"temp_cleanup", "analytics_snapshot", "brain_keeper", "weekly_report"} <= set(ran)
        assert "daily_standup" not in ran and "backup" not in ran  # nonaktif lewat konfigurasi
        # tick berikutnya di hari yang sama tidak mengulang tugas harian/mingguan
        assert housekeeping.tick(db, settings, now=now + timedelta(minutes=5)) == {}
        later = housekeeping.tick(db, settings, now=now + timedelta(days=1))
        assert {"analytics_snapshot", "brain_keeper", "temp_cleanup"} <= set(later)
        assert "weekly_report" not in later  # masih minggu ISO yang sama
        state = {s["job"]: s for s in housekeeping.status(db, settings)}
    assert state["brain_keeper"]["ok"] is True and state["backup"]["enabled"] is False
    assert "05-learnings/analytics/" in state["weekly_report"]["message"]


def test_integrations_report_real_state(db_client: TestClient, manager_token: str, viewer_token: str) -> None:
    mission = running_mission(db_client, manager_token)
    body = db_client.get(
        f"/api/v1/integrations?mission_id={mission['id']}", headers=auth(viewer_token)
    ).json()
    conns = {c["key"]: c for c in body["connections"]}
    assert conns["ai.ai"]["state"] == "mock" and conns["ai.ai"]["mock"] is True
    assert conns["deploy.netlify"]["state"] == "not_configured"
    assert any(k.startswith("publishing.") for k in conns)
    assert conns["system.git"]["state"] in {"available", "missing"}
    tools = {t["key"]: t for t in body["tools"]}
    assert "brain.read" in tools and tools["brain.read"]["employees"] >= 1
    assert all(h["name"] for h in tools["brain.read"]["holders"])


def test_backend_serves_built_frontend_on_one_origin(
    tmp_settings: object,
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,  # type: ignore[no-untyped-def]
) -> None:
    """Aplikasi desktop memuat UI dari backend: SPA fallback, aset statis, API tetap 404 JSON."""
    from backend.app.main import create_app

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>AI Company OS</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "rahasia.txt").write_text("jangan bocor", encoding="utf-8")
    monkeypatch.setenv("FRONTEND_DIST_PATH", str(dist))
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        assert "AI Company OS" in client.get("/").text
        office = client.get("/office")
        assert office.status_code == 200 and "AI Company OS" in office.text  # rute klien → index.html
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert "jangan bocor" not in client.get("/../rahasia.txt").text
        assert "jangan bocor" not in client.get("/%2e%2e/rahasia.txt").text
        missing = client.get("/api/v1/tidak-ada")
        assert missing.status_code == 404 and missing.headers["content-type"].startswith("application/json")
        assert client.get("/api/v1/health").status_code in (200, 401, 503)  # rute API asli, bukan SPA
