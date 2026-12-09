# ruff: noqa: F811 — fixture `queue` diimpor
"""Phase 10: Analytics Center — metrik nyata, rekomendasi rules-v1, snapshot harian, pelajaran ke Brain."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import AnalyticsSnapshot
from backend.app.services import analytics
from backend.tests.conftest import auth
from backend.tests.test_orchestration import drain, first_task, queue, running_mission, start  # noqa: F401

API = "/api/v1"


def _metrics(**over: object) -> dict:
    base = {
        "period": {"start": "2026-12-01", "end": "2026-12-07", "days": 7},
        "outputs": {
            "total": 4,
            "by_kind": {"video": 4},
            "by_status": {},
            "versions": 4,
            "revisions": 0,
            "qc_failed": 0,
            "qc_avg": 92.0,
        },
        "reviews": {
            "decided": 0,
            "approved": 0,
            "revision_requested": 0,
            "rejected": 0,
            "approval_rate": None,
            "revision_rate": None,
            "pending": 0,
        },
        "publishing": {"platforms": [], "published": 0, "failed": 0, "mock": 0, "api_connected": []},
        "runs": {"by_status": {}, "succeeded": 10, "failed": 0, "failure_rate": 0.0, "avg_seconds": 2.0},
        "cost": {"total": 0.0, "tokens": 0, "calls": 0, "mock_calls": 0},
        "by_mission": [],
    }
    base.update(over)  # type: ignore[arg-type]
    return base


def test_rules_v1_recommendations_carry_evidence() -> None:
    quiet = analytics.recommend(_metrics())
    assert [r["id"] for r in quiet] == ["no-issues"]
    assert quiet[0]["method"] == "rules-v1"

    recs = analytics.recommend(
        _metrics(
            outputs={
                "total": 3,
                "by_kind": {},
                "by_status": {},
                "versions": 5,
                "revisions": 2,
                "qc_failed": 2,
                "qc_avg": 80.5,
            },
            reviews={
                "decided": 5,
                "approved": 1,
                "revision_requested": 2,
                "rejected": 2,
                "approval_rate": 0.2,
                "revision_rate": 0.4,
                "pending": 0,
            },
            runs={"by_status": {}, "succeeded": 4, "failed": 3, "failure_rate": 0.43, "avg_seconds": 1.0},
            publishing={
                "platforms": [
                    {
                        "platform": "x",
                        "total": 4,
                        "mock": 0,
                        "by_status": {},
                        "published": 1,
                        "failed": 3,
                        "manual": 0,
                        "success_rate": 0.25,
                    }
                ],
                "published": 1,
                "failed": 3,
                "mock": 0,
                "api_connected": [],
            },
            cost={"total": 0.0, "tokens": 50, "calls": 2, "mock_calls": 2},
            by_mission=[
                {
                    "mission_id": "m",
                    "name": "Diam",
                    "slug": "diam",
                    "status": "running",
                    "outputs": 0,
                    "published": 0,
                    "failed_runs": 0,
                    "cost": 0.0,
                }
            ],
        )
    )
    ids = {r["id"] for r in recs}
    assert {
        "high-revision-rate",
        "rejections",
        "low-qc",
        "run-failures",
        "publish-failures-x",
        "mock-ai",
        "idle-mission-diam",
    } <= ids
    assert "no-issues" not in ids
    low_qc = next(r for r in recs if r["id"] == "low-qc")
    assert low_qc["severity"] == "warning" and low_qc["evidence"]["qc_avg"] == 80.5


def test_overview_counts_real_runs_and_rejects_bad_period(
    db_client: TestClient, manager_token: str, viewer_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    start(db_client, manager_token, task["id"])
    assert drain(queue)[0] == "succeeded"

    body = db_client.get(
        f"{API}/analytics/overview?days=7&mission_id={mission['id']}", headers=auth(viewer_token)
    ).json()
    assert body["period"]["days"] == 7 and len(body["series"]) == 7
    assert body["runs"]["succeeded"] >= 1 and body["runs"]["failure_rate"] == 0
    assert body["cost"]["calls"] == body["cost"]["mock_calls"] > 0
    assert body["external"]["connected"] is False and "belum tersedia" in body["external"]["note"]
    assert [m["mission_id"] for m in body["by_mission"]] == [mission["id"]]
    assert body["method"] == "rules-v1" and "bukan LLM" in body["method_label"]
    assert any(r["id"] == "mock-ai" for r in body["recommendations"])

    assert db_client.get(f"{API}/analytics/overview?days=0", headers=auth(viewer_token)).status_code == 422
    assert db_client.get(f"{API}/analytics/overview?days=91", headers=auth(viewer_token)).status_code == 422


def test_report_writes_learning_note_and_requires_manager(
    db_client: TestClient, manager_token: str, viewer_token: str
) -> None:
    denied = db_client.post(f"{API}/analytics/reports", headers=auth(viewer_token), json={"days": 7})
    assert denied.status_code == 403

    created = db_client.post(f"{API}/analytics/reports", headers=auth(manager_token), json={"days": 7})
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["method"] == "rules-v1" and report["recommendations"]
    assert report["brain_path"].startswith("05-learnings/analytics/") and report["brain_path"].endswith(
        "-7h.md"
    )

    settings = get_settings()
    note = (settings.brain_path / report["brain_path"]).read_text(encoding="utf-8")
    assert "type: learning" in note and "rules-v1" in note and "## Rekomendasi" in note
    assert "Batasan data" in note

    # laporan kedua pada hari yang sama memperbarui catatan yang sama (bukan konflik)
    again = db_client.post(f"{API}/analytics/reports", headers=auth(manager_token), json={"days": 7}).json()
    assert again["brain_path"] == report["brain_path"]

    listed = db_client.get(f"{API}/analytics/reports", headers=auth(viewer_token)).json()
    assert [r["id"] for r in listed[:2]] == [again["id"], report["id"]]
    logs = db_client.get(f"{API}/audit-logs?action=analytics.report", headers=auth(manager_token)).json()
    assert logs["total"] >= 2

    missing = db_client.post(
        f"{API}/analytics/reports",
        headers=auth(manager_token),
        json={"days": 7, "mission_id": str(uuid.uuid4())},
    )
    assert missing.status_code == 404


def test_snapshot_day_is_idempotent(db_client: TestClient, manager_token: str) -> None:
    running_mission(db_client, manager_token)
    settings = get_settings()
    day = datetime.now(UTC).date()
    with get_session_factory()() as db:
        first = analytics.snapshot_day(db, settings, day)
        second = analytics.snapshot_day(db, settings, day)
        count = db.scalar(
            select(func.count()).select_from(AnalyticsSnapshot).where(AnalyticsSnapshot.day == day)
        )
    assert first == second == count >= 2  # "all" + misi berjalan
    rows = db_client.get(f"{API}/analytics/snapshots?scope=all", headers=auth(manager_token)).json()
    assert rows[-1]["day"] == day.isoformat() and "outputs" in rows[-1]["metrics"]
