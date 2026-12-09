"""Helper bersama: cek izin manusia + audit untuk layanan Company (employee, template, plan, task)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from backend.app.services.audit import RequestContext, record_event
from backend.app.services.errors import ForbiddenError
from backend.app.services.policy import PolicyActor


def audit(
    actor: PolicyActor,
    action: str,
    outcome: Literal["success", "failure", "denied"] = "success",
    *,
    resource_type: str,
    resource_id: str | uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
    context: RequestContext | None = None,
) -> None:
    record_event(
        action=action,
        outcome=outcome,
        actor_type=actor.audit_type,
        actor_id=actor.user_id,
        actor_label=actor.label,
        resource_type=resource_type,
        resource_id=resource_id,
        context=context,
        details=details or {},
    )


def require_human(
    actor: PolicyActor,
    permission: str,
    action: str,
    *,
    resource_type: str,
    resource_id: str | uuid.UUID | None = None,
    context: RequestContext | None = None,
    message: str = "Hanya Manager yang boleh melakukan tindakan ini.",
) -> None:
    """AI Employee (kind=agent) dan proses sistem tidak pernah lolos: hanya manusia ber-permission."""
    if actor.is_human_with(permission):
        return
    audit(
        actor,
        action,
        "denied",
        resource_type=resource_type,
        resource_id=resource_id,
        details={"missing_permissions": [permission], "actor_kind": actor.kind},
        context=context,
    )
    raise ForbiddenError(message)
