"""Audit log.

Setiap event ditulis dalam transaksi TERPISAH yang langsung di-commit, sehingga event
kegagalan/penolakan (mis. login gagal, akses ditolak) tetap tercatat walaupun transaksi
utama request di-rollback. Isi `details` disensor dari kunci sensitif.
"""

from __future__ import annotations

import ipaddress
import logging
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import Request

from backend.app.database.session import get_session_factory
from backend.app.models import ActivityLog

logger = logging.getLogger(__name__)

Outcome = Literal["success", "failure", "denied"]
ActorType = Literal["user", "agent", "system", "anonymous"]

_SENSITIVE_KEYS = ("password", "secret", "token", "api_key", "apikey", "authorization", "cookie", "key")


@dataclass(frozen=True)
class RequestContext:
    ip_address: str | None
    user_agent: str
    request_id: str | None

    @classmethod
    def from_request(cls, request: Request | None) -> RequestContext:
        if request is None:
            return cls(None, "", None)
        host = request.client.host if request.client else None
        try:
            ip = str(ipaddress.ip_address(host)) if host else None
        except ValueError:
            ip = None
        return cls(
            ip_address=ip,
            user_agent=(request.headers.get("user-agent") or "")[:512],
            request_id=getattr(request.state, "request_id", None),
        )


def sanitize_details(details: dict[str, Any] | None) -> dict[str, Any]:
    if not details:
        return {}
    clean: dict[str, Any] = {}
    for key, value in details.items():
        if any(word in key.lower() for word in _SENSITIVE_KEYS):
            clean[key] = "***REDACTED***"
        elif isinstance(value, dict):
            clean[key] = sanitize_details(value)
        elif isinstance(value, (str, int, float, bool)) or value is None:
            clean[key] = value
        elif isinstance(value, (list, tuple)):
            clean[key] = [str(v) for v in value][:50]
        else:
            clean[key] = str(value)
    return clean


def record_event(
    *,
    action: str,
    outcome: Outcome,
    actor_type: ActorType,
    actor_id: uuid.UUID | None = None,
    actor_label: str = "",
    resource_type: str | None = None,
    resource_id: str | uuid.UUID | None = None,
    context: RequestContext | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    ctx = context or RequestContext(None, "", None)
    entry = ActivityLog(
        actor_type=actor_type,
        actor_id=actor_id,
        actor_label=actor_label[:128],
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        outcome=outcome,
        ip_address=ctx.ip_address,
        user_agent=ctx.user_agent,
        request_id=ctx.request_id,
        details=sanitize_details(details),
    )
    session = get_session_factory()()
    try:
        session.add(entry)
        session.commit()
    except Exception:  # noqa: BLE001 — kegagalan audit tidak boleh menjatuhkan request, tapi wajib terlihat di log
        session.rollback()
        logger.exception("Gagal menulis audit log untuk action=%s outcome=%s", action, outcome)
    finally:
        session.close()
