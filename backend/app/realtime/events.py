"""Event bus kantor: setiap kejadian DISIMPAN (office_events) lalu dipublikasikan ke Redis pub/sub.

WebSocket AI Office berlangganan channel Redis. Bila Redis mati, event tetap tersimpan dan terlihat
di Activity Feed (REST) — hanya pengiriman langsungnya yang tertunda; tidak ada status palsu.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database.redis_client import get_redis
from backend.app.models import OfficeEvent
from backend.app.services.audit import sanitize_details

CHANNEL = "aicos:office-events"
log = logging.getLogger("aicos.realtime")


def event_payload(event: OfficeEvent) -> dict[str, Any]:
    return {
        "id": str(event.id),
        "type": event.type,
        "level": event.level,
        "message": event.message,
        "mission_id": str(event.mission_id) if event.mission_id else None,
        "task_id": str(event.task_id) if event.task_id else None,
        "employee_id": str(event.employee_id) if event.employee_id else None,
        "run_id": str(event.run_id) if event.run_id else None,
        "actor_label": event.actor_label,
        "data": event.data,
        "created_at": (event.created_at or datetime.now(UTC)).isoformat(),
    }


def publish(payload: dict[str, Any]) -> bool:
    try:
        get_redis().publish(CHANNEL, json.dumps(payload, default=str))
        return True
    except Exception as exc:  # noqa: BLE001 — Redis mati tidak boleh menggagalkan pekerjaan
        log.warning("Event bus: publish gagal (%s). Event tetap tersimpan di database.", type(exc).__name__)
        return False


def emit(
    db: Session,
    type_: str,
    message: str,
    *,
    level: str = "info",
    mission_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    actor_label: str = "",
    data: dict[str, Any] | None = None,
) -> OfficeEvent:
    """Simpan + commit + publikasikan. Dipanggil setelah perubahan state yang dilaporkan sudah di-commit."""
    event = OfficeEvent(
        id=uuid.uuid4(),
        created_at=datetime.now(UTC),
        type=type_[:48],
        level=level if level in ("info", "warn", "error") else "info",
        message=message[:1000],
        mission_id=mission_id,
        task_id=task_id,
        employee_id=employee_id,
        run_id=run_id,
        actor_label=actor_label[:128],
        data=sanitize_details(data or {}),
    )
    db.add(event)
    db.commit()
    publish(event_payload(event))
    return event


def recent_events(
    db: Session, *, limit: int = 50, mission_id: uuid.UUID | None = None, employee_id: uuid.UUID | None = None
) -> list[OfficeEvent]:
    stmt = select(OfficeEvent).order_by(OfficeEvent.created_at.desc()).limit(max(1, min(limit, 200)))
    if mission_id is not None:
        stmt = stmt.where(OfficeEvent.mission_id == mission_id)
    if employee_id is not None:
        stmt = stmt.where(OfficeEvent.employee_id == employee_id)
    return list(db.scalars(stmt))
