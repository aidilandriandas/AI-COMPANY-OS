# ruff: noqa: F811 — fixture `queue` diimpor
"""Phase 10: Budget Engine — buku besar biaya, batas anggaran, dan penegakan sebelum panggilan berbayar."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import AiEmployee, CostRecord, Mission, Notification, TaskRun
from backend.app.services import budget
from backend.tests.conftest import auth
from backend.tests.test_orchestration import drain, first_task, queue, running_mission, start  # noqa: F401

API = "/api/v1"


def set_global(client: TestClient, token: str, **values: float | None) -> None:
    body = {"daily": None, "monthly": None, "output": None, **values}
    response = client.put(f"{API}/finance/limits/global", headers=auth(token), json=body)
    assert response.status_code == 200, response.text


def set_provider(employee_id: str, provider: str, model: str = "paid-model") -> None:
    """Provider berbayar tiruan langsung di database (validasi API hanya menerima provider yang terpasang)."""
    with get_session_factory()() as db:
        employee = db.get(AiEmployee, uuid.UUID(employee_id))
        assert employee is not None
        employee.provider, employee.model = provider, model
        db.commit()


def test_period_start_uses_app_timezone(tmp_settings) -> None:  # type: ignore[no-untyped-def]
    settings = tmp_settings.model_copy(update={"app_timezone": "Asia/Makassar"})  # UTC+8
    now = datetime(2026, 12, 9, 17, 30, tzinfo=UTC)  # 01:30 tanggal 10 di Makassar
    assert budget.period_start(settings, "daily", now) == datetime(2026, 12, 9, 16, 0, tzinfo=UTC)
    assert budget.period_start(settings, "monthly", now) == datetime(2026, 11, 30, 16, 0, tzinfo=UTC)
    assert budget.period_start(settings, "total", now) is None
    assert budget.is_mock("llm", "mock-alt") and budget.is_mock("tts", "mock")
    assert not budget.is_mock("tts", "espeak") and not budget.is_mock("llm", "anthropic")


def test_runtime_records_mock_usage_with_zero_cost(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    run = start(db_client, manager_token, task["id"])
    assert drain(queue)[0] == "succeeded"

    with get_session_factory()() as db:
        rows = list(db.scalars(select(CostRecord).where(CostRecord.run_id == uuid.UUID(run["id"]))))
    assert rows and all(r.kind == "llm" and r.is_mock and r.cost == 0 for r in rows)
    assert all(r.input_tokens > 0 and r.output_tokens > 0 for r in rows)
    assert {r.purpose for r in rows} >= {"work"}

    report = db_client.get(
        f"{API}/finance/report?period=all&mission_id={mission['id']}", headers=auth(manager_token)
    ).json()
    assert report["calls"] == report["mock_calls"] == len(rows)
    assert report["total_cost"] == 0 and report["input_tokens"] > 0
    assert "MOCK" in report["note"]
    assert report["by_employee"][0]["label"].startswith(task["assignee_name"])
    assert len(report["series"]) == 30 and report["series"][-1]["tokens"] > 0
    records = db_client.get(
        f"{API}/finance/records?mission_id={mission['id']}", headers=auth(manager_token)
    ).json()
    assert len(records) == len(rows) and records[0]["is_mock"]


def test_exhausted_budget_pauses_paid_work_but_never_mock(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    set_global(db_client, manager_token, daily=0)  # tidak ada anggaran sama sekali

    # MOCK tidak berbiaya → tetap jalan
    task = first_task(db_client, manager_token, mission["id"])
    start(db_client, manager_token, task["id"])
    assert drain(queue)[0] == "succeeded"

    # provider berbayar → ditahan SEBELUM panggilan apa pun, bukan gagal
    paid = first_task(db_client, manager_token, mission["id"])
    set_provider(paid["assignee_id"], "anthropic")
    run = start(db_client, manager_token, paid["id"])
    assert drain(queue) == ["paused"]
    detail = db_client.get(f"{API}/runs/{run['id']}", headers=auth(manager_token)).json()
    assert detail["last_error"].startswith("Menunggu budget: batas Global harian tercapai")
    assert detail["step_index"] == 0
    employee = db_client.get(f"{API}/employees/{paid['assignee_id']}", headers=auth(manager_token)).json()
    assert employee["status"] == "waiting" and "Menunggu budget" in employee["status_message"]
    with get_session_factory()() as db:
        notes = list(db.scalars(select(Notification).where(Notification.kind == "budget.exceeded")))
        assert len(notes) == 1 and notes[0].link == "/finance"
        assert not db.scalars(select(CostRecord).where(CostRecord.run_id == uuid.UUID(run["id"]))).first()

    # Manager menaikkan batas → pekerjaan dilanjutkan (provider asli belum terpasang → gagal permanen jujur)
    set_global(db_client, manager_token, daily=None)
    response = db_client.post(f"{API}/runs/{run['id']}/resume", headers=auth(manager_token))
    assert response.status_code == 200, response.text
    assert drain(queue) == ["failed"]
    detail = db_client.get(f"{API}/runs/{run['id']}", headers=auth(manager_token)).json()
    assert "ProviderUnavailable" in detail["last_error"]


def test_mission_employee_and_output_limits(db_client: TestClient, manager_token: str, queue) -> None:  # type: ignore[no-untyped-def]
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    settings = get_settings()
    with get_session_factory()() as db:
        m = db.get(Mission, uuid.UUID(mission["id"]))
        e = db.get(AiEmployee, uuid.UUID(task["assignee_id"]))
        assert m is not None and e is not None
        version_id = uuid.uuid4()
        # biaya kemarin tidak dihitung untuk batas harian, tetapi dihitung untuk total
        old = budget.record_cost(
            db, kind="llm", provider="anthropic", mission_id=m.id, employee_id=e.id, cost=3
        )
        old.created_at = datetime.now(UTC) - timedelta(days=3)
        budget.record_cost(db, kind="llm", provider="anthropic", mission_id=m.id, employee_id=e.id, cost=1.5)
        db.commit()

        m.budget_daily, m.budget_total = Decimal("2"), None
        db.commit()
        assert budget.check(db, settings, provider="anthropic", mission=m, employee=e, notify=False).ok
        assert budget.check(db, settings, provider="mock", mission=m, notify=False).ok

        m.budget_total = Decimal("4")
        db.commit()
        verdict = budget.check(db, settings, provider="anthropic", mission=m, employee=e, notify=False)
        assert not verdict.ok and "total" in verdict.reason
        assert budget.check(db, settings, provider="mock-alt", mission=m, employee=e).ok  # MOCK selalu lolos

        m.budget_total = None
        e.budget_daily = Decimal("1")
        db.commit()
        verdict = budget.check(db, settings, provider="anthropic", mission=m, employee=e, notify=False)
        assert not verdict.ok and e.name in verdict.reason

        e.budget_daily = None
        db.commit()
        # estimasi biaya yang melampaui sisa batas juga ditahan
        m.budget_daily = Decimal("2")
        db.commit()
        assert not budget.check(
            db, settings, provider="anthropic", mission=m, estimated_cost=0.6, notify=False
        ).ok
    set_global(db_client, manager_token, output=0.5)
    with get_session_factory()() as db:
        budget.record_cost(db, kind="llm", provider="anthropic", artifact_version_id=None, cost=0.4)
        db.commit()
        assert budget.check(
            db, settings, provider="anthropic", artifact_version_id=version_id, notify=False
        ).ok


def test_limits_api_permissions_and_validation(
    db_client: TestClient, manager_token: str, operator_token: str, viewer_token: str
) -> None:
    mission = running_mission(db_client, manager_token)
    for token in (operator_token, viewer_token):
        response = db_client.put(f"{API}/finance/limits/global", headers=auth(token), json={"daily": 1})
        assert response.status_code == 403
        response = db_client.put(
            f"{API}/finance/limits/missions/{mission['id']}", headers=auth(token), json={}
        )
        assert response.status_code == 403
    assert db_client.get(f"{API}/finance/report", headers=auth(viewer_token)).status_code == 200
    bad = db_client.put(f"{API}/finance/limits/global", headers=auth(manager_token), json={"daily": -1})
    assert bad.status_code == 422

    response = db_client.put(
        f"{API}/finance/limits/missions/{mission['id']}",
        headers=auth(manager_token),
        json={"daily": 5, "monthly": 50, "total": None},
    )
    assert response.status_code == 200, response.text
    employees = db_client.get(
        f"{API}/finance/employees?mission_id={mission['id']}", headers=auth(manager_token)
    ).json()
    target = employees[0]
    assert target["mock"] and target["budget_daily"] is None
    response = db_client.put(
        f"{API}/finance/limits/employees/{target['id']}", headers=auth(manager_token), json={"daily": 0.25}
    )
    assert response.status_code == 200
    set_global(db_client, manager_token, daily=10, monthly=100, output=2)
    report = db_client.get(
        f"{API}/finance/report?mission_id={mission['id']}", headers=auth(manager_token)
    ).json()
    scopes = {(lim["scope"], lim["period"]) for lim in report["limits"]}
    assert {
        ("global", "daily"),
        ("global", "monthly"),
        ("mission", "daily"),
        ("mission", "monthly"),
    } <= scopes
    assert ("employee", "daily") in scopes
    assert report["global_limits"] == {"daily": 10.0, "monthly": 100.0, "output": 2.0}
    audit = db_client.get(f"{API}/audit-logs?action=budget.update", headers=auth(manager_token)).json()
    assert audit["total"] >= 2


def test_talk_to_employee_respects_budget(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    task = first_task(db_client, manager_token, mission["id"])
    response = db_client.post(
        f"{API}/employees/{task['assignee_id']}/messages",
        headers=auth(manager_token),
        json={"body": "Halo, progres?"},
    )
    assert response.status_code == 201, response.text
    with get_session_factory()() as db:
        assert db.scalars(select(CostRecord).where(CostRecord.purpose == "reply")).first() is not None

    set_global(db_client, manager_token, daily=0)
    set_provider(task["assignee_id"], "anthropic")
    response = db_client.post(
        f"{API}/employees/{task['assignee_id']}/messages",
        headers=auth(manager_token),
        json={"body": "Ringkas tugasmu"},
    )
    assert response.status_code == 201, response.text
    assert "Menunggu budget" in response.json()["reply"]["body"]
    with get_session_factory()() as db:
        runs = list(db.scalars(select(TaskRun)))
        assert all(r.status != "running" for r in runs)
