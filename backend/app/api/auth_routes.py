from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import UserSession
from backend.app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    MeOut,
    SessionOut,
    TokenResponse,
)
from backend.app.security.deps import CurrentUser, get_current_user
from backend.app.security.passwords import hash_password, validate_password_strength, verify_password
from backend.app.services import auth as auth_service
from backend.app.services.audit import RequestContext, record_event

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

REFRESH_COOKIE = "aicos_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def _me(current_user, session_id: uuid.UUID) -> MeOut:  # type: ignore[no-untyped-def]
    return MeOut(
        id=current_user.id,
        username=current_user.username,
        email=current_user.email,
        full_name=current_user.full_name,
        is_active=current_user.is_active,
        roles=current_user.role_names,
        last_login_at=current_user.last_login_at,
        created_at=current_user.created_at,
        permissions=sorted(current_user.permission_codes),
        session_id=session_id,
    )


def _set_refresh_cookie(response: Response, settings: Settings, tokens: auth_service.IssuedTokens) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh_token,
        max_age=settings.refresh_token_expire_days * 86400,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="strict",
        path=REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:  # noqa: D401
    response.delete_cookie(
        REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="strict",
    )


def _token_response(tokens: auth_service.IssuedTokens) -> TokenResponse:
    return TokenResponse(
        access_token=tokens.access_token,
        expires_in=tokens.expires_in,
        user=_me(tokens.user, tokens.session.id),
    )


@router.post("/login", response_model=TokenResponse, summary="Login Manager/user")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    try:
        tokens = auth_service.login(
            db, settings, body.login, body.password, RequestContext.from_request(request)
        )
    except auth_service.AuthError as exc:
        code = status.HTTP_423_LOCKED if exc.code == "locked" else status.HTTP_401_UNAUTHORIZED
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    _set_refresh_cookie(response, settings, tokens)
    return _token_response(tokens)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Perbarui access token (rotasi refresh token)",
    responses={401: {"description": "Sesi tidak valid; cookie refresh dihapus"}},
)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
) -> TokenResponse | JSONResponse:
    if not refresh_token:
        return JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"detail": "Belum login."})
    try:
        tokens = auth_service.refresh(db, settings, refresh_token, RequestContext.from_request(request))
    except auth_service.AuthError as exc:
        failed = JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"detail": str(exc)})
        _clear_refresh_cookie(failed, settings)
        return failed
    _set_refresh_cookie(response, settings, tokens)
    return _token_response(tokens)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Logout sesi ini")
def logout(
    request: Request,
    response: Response,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    auth_service.revoke_session(db, current.session, "logout")
    record_event(
        action="auth.logout",
        outcome="success",
        actor_type="user",
        actor_id=current.user.id,
        actor_label=current.user.username,
        resource_type="session",
        resource_id=current.session.id,
        context=RequestContext.from_request(request),
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    _clear_refresh_cookie(response, settings)
    return response


@router.get("/me", response_model=MeOut, summary="User yang sedang login")
def me(current: CurrentUser = Depends(get_current_user)) -> MeOut:
    return _me(current.user, current.session.id)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT, summary="Ganti password sendiri")
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    ctx = RequestContext.from_request(request)
    user = current.user
    if not verify_password(user.password_hash, body.current_password):
        record_event(
            action="auth.change_password",
            outcome="failure",
            actor_type="user",
            actor_id=user.id,
            actor_label=user.username,
            context=ctx,
            details={"reason": "bad_current_password"},
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password saat ini salah.")
    problems = validate_password_strength(
        body.new_password, settings.password_min_length, username=user.username, email=user.email
    )
    if body.new_password == body.current_password:
        problems.append("Password baru harus berbeda dari password lama.")
    if problems:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=" ".join(problems))
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = datetime.now(UTC)
    db.commit()
    revoked = auth_service.revoke_all_sessions(
        db, user.id, "password_changed", except_session=current.session.id
    )
    record_event(
        action="auth.change_password",
        outcome="success",
        actor_type="user",
        actor_id=user.id,
        actor_label=user.username,
        context=ctx,
        details={"other_sessions_revoked": revoked},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sessions", response_model=list[SessionOut], summary="Sesi aktif milik saya")
def my_sessions(
    current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[SessionOut]:
    rows = db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == current.user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        )
        .order_by(UserSession.last_used_at.desc())
    )
    return [
        SessionOut(
            id=s.id,
            user_agent=s.user_agent,
            ip_address=s.ip_address,
            created_at=s.created_at,
            last_used_at=s.last_used_at,
            expires_at=s.expires_at,
            current=s.id == current.session.id,
        )
        for s in rows
    ]


@router.delete(
    "/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Cabut salah satu sesi saya"
)
def revoke_my_session(
    session_id: uuid.UUID,
    request: Request,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    session = db.get(UserSession, session_id)
    if session is None or session.user_id != current.user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesi tidak ditemukan.")
    auth_service.revoke_session(db, session, "revoked_by_user")
    record_event(
        action="auth.session_revoked",
        outcome="success",
        actor_type="user",
        actor_id=current.user.id,
        actor_label=current.user.username,
        resource_type="session",
        resource_id=session.id,
        context=RequestContext.from_request(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
