"""Dependency FastAPI untuk autentikasi & RBAC.

Setiap request terautentikasi memvalidasi token DAN sesinya di database, sehingga
logout / pencabutan sesi langsung berlaku tanpa menunggu token kedaluwarsa.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.models import User, UserSession
from backend.app.security.tokens import TokenError, decode_access_token
from backend.app.services.audit import RequestContext, record_event

_bearer = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    user: User
    session: UserSession
    permissions: frozenset[str]

    def has(self, permission: str) -> bool:
        return permission in self.permissions


def _unauthorized(message: str = "Silakan login terlebih dahulu.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail=message, headers={"WWW-Authenticate": "Bearer"}
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        return authenticate_token(db, settings, credentials.credentials)
    except AuthFailed as exc:
        raise _unauthorized(str(exc)) from exc


class AuthFailed(Exception):
    """Token/sesi tidak valid (dipakai juga oleh WebSocket)."""


def authenticate_token(db: Session, settings: Settings, token: str) -> CurrentUser:
    """Validasi access token DAN sesinya di database."""
    try:
        claims = decode_access_token(settings, token)
    except TokenError as exc:
        raise AuthFailed("Sesi tidak valid atau kedaluwarsa.") from exc
    session = db.get(UserSession, claims.session_id)
    if (
        session is None
        or session.user_id != claims.user_id
        or session.revoked_at is not None
        or session.expires_at <= datetime.now(UTC)
    ):
        raise AuthFailed("Sesi sudah berakhir. Silakan login kembali.")
    user = session.user
    if not user.is_active or user.account_type != "human":
        raise AuthFailed("Akun tidak aktif.")
    return CurrentUser(user=user, session=session, permissions=frozenset(user.permission_codes))


def require_permission(*permissions: str) -> Callable[..., CurrentUser]:
    """Mewajibkan SEMUA permission yang disebut. Penolakan dicatat di audit log."""

    def dependency(request: Request, current: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        missing = [p for p in permissions if not current.has(p)]
        if missing:
            record_event(
                action="access.denied",
                outcome="denied",
                actor_type="user",
                actor_id=current.user.id,
                actor_label=current.user.username,
                resource_type="endpoint",
                resource_id=f"{request.method} {request.url.path}"[:64],
                context=RequestContext.from_request(request),
                details={"missing_permissions": missing},
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Anda tidak memiliki izin untuk tindakan ini."
            )
        return current

    return dependency
