"""Login, refresh (rotasi + deteksi pemakaian ulang), logout, dan pengelolaan sesi."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import User, UserSession
from backend.app.security.passwords import hash_password, needs_rehash, verify_dummy, verify_password
from backend.app.security.tokens import create_access_token, hash_refresh_token, new_refresh_token
from backend.app.services.audit import RequestContext, record_event


class AuthError(Exception):
    def __init__(self, message: str, code: str = "invalid_credentials") -> None:
        super().__init__(message)
        self.code = code


@dataclass
class IssuedTokens:
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_at: datetime
    user: User
    session: UserSession


def _now() -> datetime:
    return datetime.now(UTC)


def find_user_by_login(db: Session, login: str) -> User | None:
    value = login.strip().lower()
    return db.scalar(
        select(User).where(or_(func.lower(User.username) == value, func.lower(User.email) == value))
    )


def _issue(db: Session, settings: Settings, user: User, ctx: RequestContext) -> IssuedTokens:
    refresh = new_refresh_token()
    expires_at = _now() + timedelta(days=settings.refresh_token_expire_days)
    session = UserSession(
        id=uuid.uuid4(),
        user_id=user.id,
        refresh_token_hash=hash_refresh_token(refresh),
        user_agent=ctx.user_agent,
        ip_address=ctx.ip_address,
        expires_at=expires_at,
    )
    db.add(session)
    db.flush()
    access, ttl = create_access_token(settings, user.id, session.id)
    return IssuedTokens(access, ttl, refresh, expires_at, user, session)


def login(
    db: Session, settings: Settings, login_name: str, password: str, ctx: RequestContext
) -> IssuedTokens:
    user = find_user_by_login(db, login_name)
    generic = AuthError("Username/email atau password salah.")

    if user is None:
        verify_dummy(password)  # samakan waktu respons
        record_event(
            action="auth.login",
            outcome="failure",
            actor_type="anonymous",
            actor_label=login_name[:64],
            context=ctx,
            details={"reason": "unknown_user"},
        )
        raise generic

    now = _now()
    if user.locked_until and user.locked_until > now:
        record_event(
            action="auth.login",
            outcome="denied",
            actor_type="user",
            actor_id=user.id,
            actor_label=user.username,
            context=ctx,
            details={"reason": "account_locked", "locked_until": user.locked_until.isoformat()},
        )
        minutes = max(1, int((user.locked_until - now).total_seconds() // 60) + 1)
        raise AuthError(
            f"Akun dikunci sementara karena terlalu banyak percobaan. Coba lagi dalam {minutes} menit.",
            "locked",
        )

    if not verify_password(user.password_hash, password):
        user.failed_login_count += 1
        reason = "bad_password"
        if user.failed_login_count >= settings.login_max_failed_attempts:
            user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
            user.failed_login_count = 0
            reason = "bad_password_locked"
        db.commit()
        record_event(
            action="auth.login",
            outcome="failure",
            actor_type="user",
            actor_id=user.id,
            actor_label=user.username,
            context=ctx,
            details={"reason": reason},
        )
        raise generic

    if not user.is_active or user.account_type != "human":
        record_event(
            action="auth.login",
            outcome="denied",
            actor_type="user",
            actor_id=user.id,
            actor_label=user.username,
            context=ctx,
            details={"reason": "inactive"},
        )
        raise AuthError("Akun tidak aktif.", "inactive")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    tokens = _issue(db, settings, user, ctx)
    db.commit()
    record_event(
        action="auth.login",
        outcome="success",
        actor_type="user",
        actor_id=user.id,
        actor_label=user.username,
        resource_type="session",
        resource_id=tokens.session.id,
        context=ctx,
    )
    return tokens


def refresh(db: Session, settings: Settings, refresh_token: str, ctx: RequestContext) -> IssuedTokens:
    token_hash = hash_refresh_token(refresh_token)
    now = _now()
    session = db.scalar(select(UserSession).where(UserSession.refresh_token_hash == token_hash))

    if session is None:
        reused = db.scalar(select(UserSession).where(UserSession.previous_token_hash == token_hash))
        if reused is not None:
            # Token lama dipakai lagi: kemungkinan dicuri. Cabut SEMUA sesi user tersebut.
            db.execute(
                update(UserSession)
                .where(UserSession.user_id == reused.user_id, UserSession.revoked_at.is_(None))
                .values(revoked_at=now, revoked_reason="refresh_token_reuse")
            )
            db.commit()
            record_event(
                action="auth.refresh_reuse_detected",
                outcome="denied",
                actor_type="user",
                actor_id=reused.user_id,
                resource_type="session",
                resource_id=reused.id,
                context=ctx,
                details={"action_taken": "all_sessions_revoked"},
            )
        raise AuthError("Sesi tidak valid. Silakan login kembali.", "invalid_session")

    user = session.user
    if session.revoked_at is not None or session.expires_at <= now or not user.is_active:
        raise AuthError("Sesi berakhir. Silakan login kembali.", "invalid_session")

    new_token = new_refresh_token()
    session.previous_token_hash = token_hash
    session.refresh_token_hash = hash_refresh_token(new_token)
    session.last_used_at = now
    access, ttl = create_access_token(settings, user.id, session.id)
    db.commit()
    return IssuedTokens(access, ttl, new_token, session.expires_at, user, session)


def revoke_session(db: Session, session: UserSession, reason: str) -> None:
    if session.revoked_at is None:
        session.revoked_at = _now()
        session.revoked_reason = reason
        db.commit()


def revoke_all_sessions(
    db: Session, user_id: uuid.UUID, reason: str, except_session: uuid.UUID | None = None
) -> int:
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=_now(), revoked_reason=reason)
    )
    if except_session is not None:
        stmt = stmt.where(UserSession.id != except_session)
    result = db.execute(stmt)
    db.commit()
    return result.rowcount or 0
