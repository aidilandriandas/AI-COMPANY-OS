"""AI Office v3 API (Phase 10): rapat, daily standup, editor tata letak, replay.

Baca = `missions:read`. Memanggil/membatalkan rapat, menjalankan standup, dan mengubah tata letak =
`missions:manage` (manusia saja — AI Employee tidak pernah memanggil rapat sendiri).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.mission_routes import actor_of
from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import meetings
from backend.app.services.audit import RequestContext
from backend.app.services.budget import _tz

router = APIRouter(prefix="/api/v1/office", tags=["office"])
READ = require_permission("missions:read")
MANAGE = require_permission("missions:manage")


class MeetingIn(BaseModel):
    agenda: str = Field(min_length=5, max_length=1000)
    participant_ids: list[uuid.UUID] = Field(min_length=2, max_length=8)
    mission_id: uuid.UUID | None = None
    max_rounds: int | None = Field(default=None, ge=1, le=20)


class StandupIn(BaseModel):
    mission_id: uuid.UUID | None = None


class LayoutIn(BaseModel):
    rooms: list[dict[str, Any]] = Field(default_factory=list, max_length=meetings.MAX_ROOMS)
    desks: dict[str, dict[str, Any]] = Field(default_factory=dict)
    base_version: int = Field(ge=0)


@router.get("/meetings")
def list_meetings(
    mission_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> list[dict[str, Any]]:
    rows = meetings.list_meetings(db, mission_id=mission_id)
    return [meetings.meeting_out(db, m, with_turns=False) for m in rows]


@router.get("/meetings/config")
def meeting_config(
    settings: Settings = Depends(get_settings), _: CurrentUser = Depends(READ)
) -> dict[str, Any]:
    return {
        "max_rounds": settings.office_meeting_max_rounds,
        "min_participants": meetings.MIN_PARTICIPANTS,
        "max_participants": meetings.MAX_PARTICIPANTS,
        "daily_standup": settings.office_daily_standup,
    }


@router.post("/meetings", status_code=201)
def start_meeting(
    body: MeetingIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    meeting = meetings.start_meeting(
        db, settings, actor_of(current), agenda=body.agenda, participant_ids=body.participant_ids,
        mission_id=body.mission_id, max_rounds=body.max_rounds, context=RequestContext.from_request(request),
    )
    return meetings.meeting_out(db, meeting)


@router.get("/meetings/{meeting_id}")
def get_meeting(
    meeting_id: uuid.UUID, db: Session = Depends(get_db), _: CurrentUser = Depends(READ)
) -> dict[str, Any]:
    return meetings.meeting_out(db, meetings.get_meeting(db, meeting_id))


@router.post("/meetings/{meeting_id}/cancel")
def cancel_meeting(
    meeting_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    meeting = meetings.cancel_meeting(db, actor_of(current), meeting_id, RequestContext.from_request(request))
    return meetings.meeting_out(db, meeting)


@router.get("/standup")
def standup(
    day: date | None = None,
    mission_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(READ),
) -> dict[str, Any]:
    day = day or datetime.now(UTC).astimezone(_tz(settings)).date()
    return {
        "day": day.isoformat(),
        "enabled": settings.office_daily_standup,
        "reports": meetings.standup_reports(db, day=day, mission_id=mission_id),
    }


@router.post("/standup/run")
def run_standup(
    body: StandupIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    return meetings.run_standup(db, settings, mission_id=body.mission_id)


@router.get("/layout/{floor}")
def get_layout(floor: str, db: Session = Depends(get_db), _: CurrentUser = Depends(READ)) -> dict[str, Any]:
    return meetings.get_layout(db, floor[:40])


@router.put("/layout/{floor}")
def save_layout(
    floor: str,
    body: LayoutIn,
    request: Request,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(MANAGE),
) -> dict[str, Any]:
    return meetings.save_layout(
        db, actor_of(current), floor[:40], rooms=body.rooms, desks=body.desks, base_version=body.base_version,
        context=RequestContext.from_request(request),
    )


@router.delete("/layout/{floor}")
def reset_layout(
    floor: str, request: Request, db: Session = Depends(get_db), current: CurrentUser = Depends(MANAGE)
) -> dict[str, Any]:
    return meetings.reset_layout(db, actor_of(current), floor[:40], RequestContext.from_request(request))


@router.get("/replay")
def replay(
    hours: int = Query(default=24, ge=1, le=168),
    mission_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(READ),
) -> dict[str, Any]:
    until = datetime.now(UTC)
    return meetings.replay(db, since=until - timedelta(hours=hours), until=until, mission_id=mission_id)
