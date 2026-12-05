"""User, role, dan audit log (RBAC)."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import ActivityLog, Role, User
from backend.app.schemas.auth import AuditLogOut, AuditLogPage, RoleOut, UserCreate, UserOut, UserUpdate
from backend.app.security.deps import CurrentUser, require_permission
from backend.app.services import users as user_service
from backend.app.services.audit import RequestContext, record_event

router = APIRouter(prefix="/api/v1")


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        roles=user.role_names,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


@router.get("/users", response_model=list[UserOut], tags=["users"])
def list_users(
    _: CurrentUser = Depends(require_permission("users:read")), db: Session = Depends(get_db)
) -> list[UserOut]:
    return [_user_out(u) for u in db.scalars(select(User).order_by(User.created_at))]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED, tags=["users"])
def create_user(
    body: UserCreate,
    request: Request,
    current: CurrentUser = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserOut:
    try:
        user = user_service.create_user(
            db,
            username=body.username,
            email=body.email,
            full_name=body.full_name,
            password=body.password,
            role_names=body.roles,
            password_min_length=settings.password_min_length,
        )
    except user_service.UserServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    db.commit()
    record_event(
        action="user.create",
        outcome="success",
        actor_type="user",
        actor_id=current.user.id,
        actor_label=current.user.username,
        resource_type="user",
        resource_id=user.id,
        context=RequestContext.from_request(request),
        details={"username": user.username, "roles": user.role_names},
    )
    return _user_out(user)


@router.patch("/users/{user_id}", response_model=UserOut, tags=["users"])
def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    request: Request,
    current: CurrentUser = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
) -> UserOut:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User tidak ditemukan.")
    try:
        changes = user_service.update_user(
            db,
            user,
            acting_user_id=current.user.id,
            full_name=body.full_name,
            is_active=body.is_active,
            role_names=body.roles,
        )
    except user_service.UserServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    db.commit()
    if changes.get("is_active", {}).get("to") is False:  # type: ignore[union-attr]
        from backend.app.services.auth import revoke_all_sessions

        revoke_all_sessions(db, user.id, "user_deactivated")
    if changes:
        record_event(
            action="user.update",
            outcome="success",
            actor_type="user",
            actor_id=current.user.id,
            actor_label=current.user.username,
            resource_type="user",
            resource_id=user.id,
            context=RequestContext.from_request(request),
            details={"changes": changes},
        )
    return _user_out(user)


@router.get("/roles", response_model=list[RoleOut], tags=["users"])
def list_roles(
    _: CurrentUser = Depends(require_permission("users:read")), db: Session = Depends(get_db)
) -> list[RoleOut]:
    return [
        RoleOut(
            name=r.name,
            description=r.description,
            is_system=r.is_system,
            permissions=sorted(p.code for p in r.permissions),
        )
        for r in db.scalars(select(Role).order_by(Role.name))
    ]


@router.get("/audit-logs", response_model=AuditLogPage, tags=["audit"])
def list_audit_logs(
    _: CurrentUser = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
    action: str | None = Query(default=None, max_length=64),
    outcome: str | None = Query(default=None, pattern="^(success|failure|denied)$"),
    actor: str | None = Query(default=None, max_length=128, description="Cari di label aktor"),
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AuditLogPage:
    stmt = select(ActivityLog)
    if action:
        stmt = stmt.where(ActivityLog.action.ilike(f"{action}%"))
    if outcome:
        stmt = stmt.where(ActivityLog.outcome == outcome)
    if actor:
        stmt = stmt.where(ActivityLog.actor_label.ilike(f"%{actor}%"))
    if since:
        stmt = stmt.where(ActivityLog.created_at >= since)
    if until:
        stmt = stmt.where(ActivityLog.created_at <= until)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(ActivityLog.created_at.desc()).limit(limit).offset(offset))
    return AuditLogPage(
        items=[AuditLogOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset
    )
