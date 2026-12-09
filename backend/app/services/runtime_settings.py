"""Pengaturan runtime: nilai efektif = override database (diubah Manager) atau nilai `.env`.

Hanya kunci dalam `EDITABLE_SETTINGS` yang boleh diubah dari dashboard, masing-masing dengan
permission sendiri. Aturan keamanan terkunci & rahasia TIDAK PERNAH bisa diubah atau dibaca
lewat API ini.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import SystemSetting
from backend.app.services.audit import RequestContext, record_event
from backend.app.services.errors import ForbiddenError, ValidationFailed
from backend.app.services.policy import PolicyActor


@dataclass(frozen=True)
class SettingDef:
    key: str
    label: str
    description: str
    kind: Literal["int", "money"]
    permission: str
    minimum: float
    maximum: float
    nullable: bool = False
    group: str = "operations"


EDITABLE_SETTINGS: dict[str, SettingDef] = {
    d.key: d
    for d in (
        SettingDef(
            "approval_expiry_days",
            "Masa berlaku approval (hari)",
            "Approval yang belum dipakai upload setelah sekian hari wajib direview ulang.",
            "int",
            "settings:manage",
            1,
            30,
            group="publishing",
        ),
        SettingDef(
            "daily_video_target",
            "Target video harian",
            "Target produksi Content Factory per hari (dipakai mulai Phase 7).",
            "int",
            "settings:manage",
            0,
            100,
        ),
        SettingDef(
            "max_concurrent_workers",
            "Maks. worker paralel",
            "Batas worker AI yang berjalan bersamaan (dipakai mulai Phase 6).",
            "int",
            "settings:manage",
            1,
            8,
        ),
        SettingDef(
            "max_concurrent_render_jobs",
            "Maks. render paralel",
            "Batas render FFmpeg bersamaan (dipakai mulai Phase 7).",
            "int",
            "settings:manage",
            1,
            4,
        ),
        SettingDef(
            "daily_budget_limit",
            "Batas anggaran harian (USD)",
            "Kosongkan = tanpa batas global. Ditegakkan Budget Engine sebelum panggilan berbayar.",
            "money",
            "budget:manage",
            0,
            1_000_000,
            nullable=True,
            group="budget",
        ),
        SettingDef(
            "monthly_budget_limit",
            "Batas anggaran bulanan (USD)",
            "Kosongkan = tanpa batas global. Ditegakkan Budget Engine sebelum panggilan berbayar.",
            "money",
            "budget:manage",
            0,
            10_000_000,
            nullable=True,
            group="budget",
        ),
        SettingDef(
            "output_budget_limit",
            "Batas anggaran per output (USD)",
            "Biaya maksimum untuk satu versi konten/situs. Kosongkan = tanpa batas.",
            "money",
            "budget:manage",
            0,
            1_000_000,
            nullable=True,
            group="budget",
        ),
    )
}


@dataclass(frozen=True)
class EffectiveSetting:
    definition: SettingDef
    value: int | float | None
    env_value: int | float | None
    source: Literal["env", "database"]


def _coerce(definition: SettingDef, raw: Any) -> int | float | None:
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        if definition.nullable:
            return None
        raise ValidationFailed(f"{definition.label} wajib diisi.")
    if isinstance(raw, bool):
        raise ValidationFailed(f"{definition.label} harus berupa angka.")
    try:
        value: int | float = int(raw) if definition.kind == "int" else round(float(raw), 2)
    except (TypeError, ValueError) as exc:
        raise ValidationFailed(f"{definition.label} harus berupa angka.") from exc
    if definition.kind == "int" and isinstance(raw, float) and not raw.is_integer():
        raise ValidationFailed(f"{definition.label} harus bilangan bulat.")
    if not definition.minimum <= value <= definition.maximum:
        raise ValidationFailed(
            f"{definition.label} harus antara {definition.minimum:g} dan {definition.maximum:g}."
        )
    return value


def effective_settings(db: Session, settings: Settings) -> dict[str, EffectiveSetting]:
    stored = {
        row.key: row.value
        for row in db.scalars(select(SystemSetting).where(SystemSetting.key.in_(EDITABLE_SETTINGS)))
    }
    result: dict[str, EffectiveSetting] = {}
    for key, definition in EDITABLE_SETTINGS.items():
        env_value = getattr(settings, key)
        if key in stored:
            try:
                value = _coerce(definition, stored[key])
                result[key] = EffectiveSetting(definition, value, env_value, "database")
                continue
            except ValidationFailed:
                pass  # nilai rusak di database → abaikan, pakai .env
        result[key] = EffectiveSetting(definition, env_value, env_value, "env")
    return result


def update_settings(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    values: dict[str, Any],
    *,
    reset: list[str] | None = None,
    context: RequestContext | None = None,
) -> dict[str, EffectiveSetting]:
    reset = reset or []
    unknown = sorted((set(values) | set(reset)) - set(EDITABLE_SETTINGS))
    if unknown:
        record_event(
            action="settings.update",
            outcome="denied",
            actor_type=actor.audit_type,
            actor_id=actor.user_id,
            actor_label=actor.label,
            resource_type="settings",
            resource_id=",".join(unknown)[:64],
            context=context,
            details={"reason": "tidak dapat diubah dari dashboard", "names": unknown},
        )
        raise ForbiddenError(
            "Pengaturan berikut tidak dapat diubah dari dashboard: "
            + ", ".join(unknown)
            + ". Aturan keamanan terkunci & rahasia hanya diatur di backend."
        )
    needed = {EDITABLE_SETTINGS[k].permission for k in [*values, *reset]}
    missing = sorted(p for p in needed if not actor.is_human_with(p))
    if missing:
        record_event(
            action="settings.update",
            outcome="denied",
            actor_type=actor.audit_type,
            actor_id=actor.user_id,
            actor_label=actor.label,
            resource_type="settings",
            resource_id=",".join(sorted([*values, *reset]))[:64],
            context=context,
            details={"missing_permissions": missing},
        )
        raise ForbiddenError("Anda tidak memiliki izin untuk mengubah pengaturan ini.")

    coerced = {key: _coerce(EDITABLE_SETTINGS[key], raw) for key, raw in values.items()}
    before = effective_settings(db, settings)
    for key, value in coerced.items():
        row = db.get(SystemSetting, key)
        if row is None:
            db.add(SystemSetting(key=key, value=value, updated_by=actor.user_id))
        else:
            row.value = value
            row.updated_by = actor.user_id
    for key in reset:
        row = db.get(SystemSetting, key)
        if row is not None:
            db.delete(row)
    db.commit()
    after = effective_settings(db, settings)
    changes = {
        key: {"from": before[key].value, "to": after[key].value}
        for key in [*coerced, *reset]
        if before[key].value != after[key].value or before[key].source != after[key].source
    }
    if changes:
        record_event(
            action="settings.update",
            outcome="success",
            actor_type=actor.audit_type,
            actor_id=actor.user_id,
            actor_label=actor.label,
            resource_type="settings",
            resource_id=",".join(sorted(changes))[:64],
            context=context,
            details={"changes": changes},
        )
    return after
