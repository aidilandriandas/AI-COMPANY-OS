"""Agent Template Library: sinkronisasi template bawaan, CRUD template kustom, ekspor/impor YAML/JSON.

Template bawaan (`is_builtin`) hanya dapat diduplikasi — tidak diubah/dihapus — agar pembaruan dari kode
tetap aman. Template kustom dapat dihapus selama belum dipakai AI Employee mana pun.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.agent_templates.builtin import BUILTIN_AGENT_TEMPLATES
from ai_engine.tools.catalog import TOOL_CATALOG
from backend.app.core.config import Settings
from backend.app.models import AgentTemplate, AiEmployee, MissionTemplate
from backend.app.policy.rules import RISK_LEVELS
from backend.app.services.actors import audit, require_human
from backend.app.services.audit import RequestContext
from backend.app.services.errors import ConflictError, NotFoundError, ValidationFailed
from backend.app.services.policy import PolicyActor
from brain_engine.security.secret_scanner import scan_text

KEY_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
EXPORT_FORMAT = "aicos.agent-template/v1"
MISSION_EXPORT_FORMAT = "aicos.mission-template/v1"
ExportFormat = Literal["yaml", "json"]
MAX_PROMPT = 8000
MAX_LIST = 30


@dataclass
class TemplateInput:
    key: str
    title: str
    department: str = ""
    description: str = ""
    system_prompt: str = ""
    skills: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    max_risk_level: str = "R1"


def sync_builtin_agent_templates(db: Session) -> int:
    existing = {t.key: t for t in db.scalars(select(AgentTemplate))}
    changed = 0
    for data in BUILTIN_AGENT_TEMPLATES:
        row = existing.get(data["key"])
        if row is None:
            db.add(AgentTemplate(is_builtin=True, **data))
            changed += 1
        elif row.is_builtin and row.version < data["version"]:
            for name, value in data.items():
                setattr(row, name, value)
            changed += 1
    if changed:
        db.commit()
    return changed


def list_templates(db: Session) -> list[AgentTemplate]:
    return list(db.scalars(select(AgentTemplate).order_by(AgentTemplate.department, AgentTemplate.title)))


def get_template(db: Session, template_id: Any) -> AgentTemplate:
    row = db.get(AgentTemplate, template_id)
    if row is None:
        raise NotFoundError("Agent template tidak ditemukan.")
    return row


def usage_counts(db: Session) -> dict[Any, int]:
    rows = db.execute(
        select(AiEmployee.template_id, func.count())
        .where(AiEmployee.template_id.is_not(None))
        .group_by(AiEmployee.template_id)
    )
    return {template_id: count for template_id, count in rows}


def _clean_list(values: list[str], label: str) -> list[str]:
    cleaned: list[str] = []
    for value in values:
        text = str(value).strip()
        if not text:
            continue
        if len(text) > 64:
            raise ValidationFailed(f"Isi {label} maksimal 64 karakter: '{text[:20]}…'.")
        if text not in cleaned:
            cleaned.append(text)
    if len(cleaned) > MAX_LIST:
        raise ValidationFailed(f"Maksimal {MAX_LIST} {label}.")
    return cleaned


def validate_profile(
    settings: Settings, *, title: str, system_prompt: str, skills: list[str], tools: list[str], max_risk: str
) -> tuple[list[str], list[str]]:
    """Validasi bersama untuk template & profil employee. Mengembalikan (skills, tools) yang dibersihkan."""
    if not title.strip():
        raise ValidationFailed("Judul/jabatan wajib diisi.")
    if len(system_prompt) > MAX_PROMPT:
        raise ValidationFailed(f"System prompt maksimal {MAX_PROMPT} karakter.")
    if max_risk not in RISK_LEVELS:
        raise ValidationFailed(f"Tingkat risiko tidak dikenal: {max_risk}.")
    clean_skills = _clean_list(skills, "skill")
    clean_tools = _clean_list(tools, "tool")
    unknown = [t for t in clean_tools if t not in TOOL_CATALOG]
    if unknown:
        raise ValidationFailed(f"Tool tidak dikenal: {', '.join(unknown)}.", unknown_tools=unknown)
    findings = scan_text("\n".join([title, system_prompt, *clean_skills]), settings.secret_values())
    if findings:
        raise ValidationFailed(
            "Teks tampak berisi rahasia (API key/token). Rahasia tidak boleh disimpan di profil agent.",
            findings=[{"kind": f.kind, "line": f.line} for f in findings],
        )
    return clean_skills, clean_tools


def _apply(settings: Settings, row: AgentTemplate, data: TemplateInput) -> None:
    skills, tools = validate_profile(
        settings,
        title=data.title,
        system_prompt=data.system_prompt,
        skills=data.skills,
        tools=data.tools,
        max_risk=data.max_risk_level,
    )
    row.title = data.title.strip()[:128]
    row.department = data.department.strip()[:128]
    row.description = data.description.strip()[:2000]
    row.system_prompt = data.system_prompt.strip()
    row.skills = skills
    row.tools = tools
    row.max_risk_level = data.max_risk_level


def _check_key(db: Session, key: str) -> None:
    if not KEY_RE.match(key) or len(key) > 64:
        raise ValidationFailed("Key hanya boleh huruf kecil, angka, dan tanda hubung (maks 64).")
    if db.scalar(select(func.count()).where(AgentTemplate.key == key)):
        raise ConflictError(f"Key '{key}' sudah dipakai template lain.")


def create_template(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    data: TemplateInput,
    *,
    action: str = "agent_template.create",
    context: RequestContext | None = None,
) -> AgentTemplate:
    require_human(actor, "missions:manage", action, resource_type="agent_template", context=context)
    _check_key(db, data.key)
    row = AgentTemplate(key=data.key, is_builtin=False, version=1)
    _apply(settings, row, data)
    db.add(row)
    db.commit()
    audit(
        actor,
        action,
        resource_type="agent_template",
        resource_id=row.id,
        details={"key": row.key},
        context=context,
    )
    return row


def update_template(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    row: AgentTemplate,
    data: TemplateInput,
    *,
    context: RequestContext | None = None,
) -> AgentTemplate:
    require_human(
        actor,
        "missions:manage",
        "agent_template.update",
        resource_type="agent_template",
        resource_id=row.id,
        context=context,
    )
    if row.is_builtin:
        raise ConflictError("Template bawaan tidak dapat diubah. Duplikasi dulu, lalu ubah salinannya.")
    _apply(settings, row, data)
    row.version += 1
    db.commit()
    audit(
        actor,
        "agent_template.update",
        resource_type="agent_template",
        resource_id=row.id,
        details={"key": row.key, "version": row.version},
        context=context,
    )
    return row


def duplicate_template(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    row: AgentTemplate,
    *,
    new_key: str | None = None,
    context: RequestContext | None = None,
) -> AgentTemplate:
    key = new_key or f"{row.key}-custom"
    if not new_key:
        base, n = key, 2
        while db.scalar(select(func.count()).where(AgentTemplate.key == key)):
            key, n = f"{base}-{n}", n + 1
    data = TemplateInput(
        key=key,
        title=f"{row.title} (salinan)"[:128],
        department=row.department,
        description=row.description,
        system_prompt=row.system_prompt,
        skills=list(row.skills),
        tools=list(row.tools),
        max_risk_level=row.max_risk_level,
    )
    return create_template(db, settings, actor, data, action="agent_template.duplicate", context=context)


def delete_template(
    db: Session, actor: PolicyActor, row: AgentTemplate, *, context: RequestContext | None = None
) -> None:
    require_human(
        actor,
        "missions:manage",
        "agent_template.delete",
        resource_type="agent_template",
        resource_id=row.id,
        context=context,
    )
    if row.is_builtin:
        raise ConflictError("Template bawaan tidak dapat dihapus.")
    used = usage_counts(db).get(row.id, 0)
    if used:
        raise ConflictError(f"Template masih dipakai {used} AI Employee.", employees=used)
    key = row.key
    db.delete(row)
    db.commit()
    audit(
        actor,
        "agent_template.delete",
        resource_type="agent_template",
        resource_id=row.id,
        details={"key": key},
        context=context,
    )


# ---------------------------------------------------------------------------- export / import


def _dump(data: dict[str, Any], fmt: ExportFormat) -> str:
    if fmt == "json":
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)


def _load(text: str) -> dict[str, Any]:
    if len(text) > 200_000:
        raise ValidationFailed("File template terlalu besar (maks 200 KB).")
    try:
        data = json.loads(text) if text.lstrip().startswith("{") else yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise ValidationFailed(f"File bukan YAML/JSON yang valid: {str(exc)[:200]}") from exc
    if not isinstance(data, dict):
        raise ValidationFailed("Isi file harus berupa objek (mapping).")
    return data


def export_agent_template(row: AgentTemplate, fmt: ExportFormat) -> str:
    return _dump(
        {
            "format": EXPORT_FORMAT,
            "key": row.key,
            "title": row.title,
            "department": row.department,
            "description": row.description,
            "max_risk_level": row.max_risk_level,
            "skills": list(row.skills),
            "tools": list(row.tools),
            "system_prompt": row.system_prompt,
        },
        fmt,
    )


def _str(data: dict[str, Any], name: str, default: str = "") -> str:
    value = data.get(name, default)
    if value is None:
        return default
    if not isinstance(value, str | int | float):
        raise ValidationFailed(f"Field '{name}' harus teks.")
    return str(value)


def _str_list(data: dict[str, Any], name: str) -> list[str]:
    value = data.get(name) or []
    if not isinstance(value, list):
        raise ValidationFailed(f"Field '{name}' harus daftar.")
    return [str(v) for v in value]


def import_agent_template(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    text: str,
    *,
    key_override: str | None = None,
    context: RequestContext | None = None,
) -> AgentTemplate:
    data = _load(text)
    if data.get("format") != EXPORT_FORMAT:
        raise ValidationFailed(f"Format tidak dikenal. Harus '{EXPORT_FORMAT}'.")
    item = TemplateInput(
        key=key_override or _str(data, "key"),
        title=_str(data, "title"),
        department=_str(data, "department"),
        description=_str(data, "description"),
        system_prompt=_str(data, "system_prompt"),
        skills=_str_list(data, "skills"),
        tools=_str_list(data, "tools"),
        max_risk_level=_str(data, "max_risk_level", "R1"),
    )
    return create_template(db, settings, actor, item, action="agent_template.import", context=context)


def export_mission_template(row: MissionTemplate, fmt: ExportFormat) -> str:
    return _dump(
        {
            "format": MISSION_EXPORT_FORMAT,
            "key": row.key,
            "name": row.name,
            "description": row.description,
            "goal_template": row.goal_template,
            "default_kpis": row.default_kpis,
            "departments": row.departments,
            "workflow": row.workflow,
        },
        fmt,
    )


def import_mission_template(
    db: Session,
    settings: Settings,
    actor: PolicyActor,
    text: str,
    *,
    key_override: str | None = None,
    context: RequestContext | None = None,
) -> MissionTemplate:
    require_human(
        actor, "missions:manage", "mission_template.import", resource_type="mission_template", context=context
    )
    data = _load(text)
    if data.get("format") != MISSION_EXPORT_FORMAT:
        raise ValidationFailed(f"Format tidak dikenal. Harus '{MISSION_EXPORT_FORMAT}'.")
    key = key_override or _str(data, "key")
    if not KEY_RE.match(key) or len(key) > 64:
        raise ValidationFailed("Key hanya boleh huruf kecil, angka, dan tanda hubung (maks 64).")
    if db.scalar(select(func.count()).where(MissionTemplate.key == key)):
        raise ConflictError(f"Key '{key}' sudah dipakai template misi lain.")
    name = _str(data, "name").strip()
    if not name:
        raise ValidationFailed("Nama template wajib diisi.")
    kpis = data.get("default_kpis") or []
    departments = data.get("departments") or []
    workflow = data.get("workflow") or []
    if not all(isinstance(x, list) for x in (kpis, departments, workflow)):
        raise ValidationFailed("default_kpis, departments, dan workflow harus berupa daftar.")
    clean_kpis = []
    for kpi in kpis[:20]:
        if not isinstance(kpi, dict) or not str(kpi.get("name", "")).strip():
            raise ValidationFailed("Setiap KPI wajib punya nama.")
        try:
            target = float(kpi.get("target_value", 0))
        except (TypeError, ValueError) as exc:
            raise ValidationFailed("target_value KPI harus angka.") from exc
        period = str(kpi.get("period", "total"))
        if period not in ("daily", "weekly", "monthly", "total"):
            raise ValidationFailed(f"Periode KPI tidak dikenal: {period}.")
        clean_kpis.append(
            {
                "name": str(kpi["name"])[:128],
                "target_value": target,
                "unit": str(kpi.get("unit", ""))[:32],
                "period": period,
            }
        )
    clean_departments = []
    for dept in departments[:12]:
        if not isinstance(dept, dict) or not str(dept.get("name", "")).strip():
            raise ValidationFailed("Setiap departemen wajib punya nama.")
        roles = dept.get("roles") or []
        if not isinstance(roles, list):
            raise ValidationFailed("roles departemen harus daftar.")
        clean_departments.append(
            {"name": str(dept["name"])[:128], "roles": [str(r)[:128] for r in roles[:20]]}
        )
    clean_workflow = []
    for stage in workflow[:30]:
        if not isinstance(stage, dict) or not str(stage.get("key", "")).strip():
            raise ValidationFailed("Setiap tahap workflow wajib punya key.")
        risk = str(stage.get("risk_level", "R1"))
        if risk not in RISK_LEVELS:
            raise ValidationFailed(f"Tingkat risiko tahap tidak dikenal: {risk}.")
        roles = stage.get("roles") or []
        if not isinstance(roles, list):
            raise ValidationFailed("roles tahap harus daftar.")
        clean_workflow.append(
            {
                "key": str(stage["key"])[:64],
                "name": str(stage.get("name", stage["key"]))[:128],
                "roles": [str(r)[:64] for r in roles[:10]],
                "risk_level": risk,
                "note": str(stage.get("note", ""))[:500],
            }
        )
    text_blob = "\n".join([name, _str(data, "description"), _str(data, "goal_template")])
    if scan_text(text_blob, settings.secret_values()):
        raise ValidationFailed("Template tampak berisi rahasia (API key/token).")
    row = MissionTemplate(
        key=key,
        name=name[:128],
        description=_str(data, "description")[:4000],
        goal_template=_str(data, "goal_template")[:4000],
        default_kpis=clean_kpis,
        departments=clean_departments,
        workflow=clean_workflow,
        is_builtin=False,
        version=1,
    )
    db.add(row)
    db.commit()
    audit(
        actor,
        "mission_template.import",
        resource_type="mission_template",
        resource_id=row.id,
        details={"key": key},
        context=context,
    )
    return row
