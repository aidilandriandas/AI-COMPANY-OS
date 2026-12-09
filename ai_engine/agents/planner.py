"""AI CEO — penyusun Mission Plan.

`MockMissionPlanner` adalah planner MOCK: deterministik, tanpa LLM, tanpa biaya. Ia menyusun rencana dari
template misi (departemen, peran, workflow), kata kunci tujuan (untuk Blank Mission), konteks Brain, dan
matriks Policy Engine. Setiap rencana ditandai `mock: true` dan berlabel MOCK di UI. Planner berbasis LLM
akan memakai antarmuka yang sama saat provider asli diaktifkan (Phase 10).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

PLANNER_PROVIDER = "mock"
PLANNER_MODEL = "mock-planner-v1"

#: Heuristik kata kunci untuk Blank Mission → peran (template key).
KEYWORD_ROLES: list[tuple[re.Pattern[str], list[str]]] = [
    (
        re.compile(r"video|konten|content|tiktok|youtube|shorts|reels|podcast", re.I),
        ["scriptwriter", "voice-artist", "video-editor", "content-reviewer"],
    ),
    (
        re.compile(r"website|situs|blog|seo|artikel|landing", re.I),
        ["web-developer", "content-writer", "seo-specialist"],
    ),
    (
        re.compile(r"startup|bisnis|usaha|saas|produk|mvp|umkm|aplikasi", re.I),
        ["market-researcher", "product-manager", "fullstack-developer"],
    ),
    (
        re.compile(r"sosial|instagram|facebook|promosi|marketing|followers", re.I),
        ["social-media-strategist", "growth-marketer"],
    ),
    (re.compile(r"riset|research|analisis|survei|data", re.I), ["researcher"]),
]
DEFAULT_ROLES = ["researcher", "project-executor", "quality-reviewer"]


@dataclass
class TemplateInfo:
    key: str
    title: str
    department: str
    tools: list[str]
    max_risk_level: str


@dataclass
class PlannerInput:
    mission_name: str
    mission_slug: str
    goal: str
    currency: str
    template_key: str | None
    template_name: str | None
    kpis: list[dict[str, Any]]
    has_budget: bool
    #: Dari template misi: [(nama departemen, [template key])]. Kosong → heuristik tujuan.
    role_groups: list[tuple[str, list[str]]]
    workflow: list[dict[str, Any]]
    catalog: dict[str, TemplateInfo]
    #: Mode efektif per tingkat risiko, mis. {"R1": "auto", "R3": "approval"}.
    policy_modes: dict[str, str]
    context_notes: list[str] = field(default_factory=list)
    context_tokens: int = 0
    context_snapshot_id: str | None = None


def _roles_from_goal(goal: str, catalog: dict[str, TemplateInfo]) -> list[str]:
    roles: list[str] = []
    for pattern, keys in KEYWORD_ROLES:
        if pattern.search(goal):
            roles.extend(k for k in keys if k not in roles)
    roles = [r for r in roles if r in catalog] or [r for r in DEFAULT_ROLES if r in catalog]
    if "quality-reviewer" not in roles and "content-reviewer" not in roles and "quality-reviewer" in catalog:
        roles.append("quality-reviewer")
    return roles


def _group(roles: list[str], catalog: dict[str, TemplateInfo]) -> list[tuple[str, list[str]]]:
    groups: dict[str, list[str]] = {}
    for key in roles:
        groups.setdefault(catalog[key].department or "Umum", []).append(key)
    return list(groups.items())


class MockMissionPlanner:
    provider = PLANNER_PROVIDER
    model = PLANNER_MODEL

    def plan(self, data: PlannerInput) -> dict[str, Any]:
        catalog = data.catalog
        groups = [(name, [k for k in keys if k in catalog]) for name, keys in data.role_groups]
        groups = [(n, ks) for n, ks in groups if ks]
        basis = "template"
        if not groups:
            groups = _group(_roles_from_goal(data.goal, catalog), catalog)
            basis = "goal_keywords"
        hired = {k for _n, keys in groups for k in keys}

        departments = [
            {
                "name": name,
                "employees": [
                    {
                        "template_key": k,
                        "title": catalog[k].title,
                        "max_risk_level": catalog[k].max_risk_level,
                    }
                    for k in keys
                ],
            }
            for name, keys in groups
        ]

        stages: list[dict[str, Any]] = []
        for stage in data.workflow:
            roles = [r for r in stage.get("roles", []) if r in hired]
            if stage.get("roles") and not roles:
                continue  # peran tahap ini tidak direkrut
            stages.append({**stage, "roles": roles})
        if basis == "goal_keywords":
            # urutkan sesuai peran yang direkrut: satu tahap per departemen + review Manager
            stages = [
                {
                    "key": f"stage-{i + 1}",
                    "name": f"Pekerjaan {name}",
                    "roles": keys,
                    "risk_level": "R1",
                    "note": "",
                }
                for i, (name, keys) in enumerate(groups)
            ] + [
                {
                    "key": "manager-review",
                    "name": "Review Manager",
                    "roles": [],
                    "risk_level": "R3",
                    "note": "Hasil yang keluar perusahaan selalu lewat Manager.",
                }
            ]

        tools = sorted({t for k in hired for t in catalog[k].tools})
        approvals = [
            {
                "stage": s["key"],
                "name": s["name"],
                "risk_level": s["risk_level"],
                "mode": data.policy_modes.get(s["risk_level"], "approval"),
            }
            for s in stages
            if data.policy_modes.get(s["risk_level"], "approval") != "auto"
        ]

        tasks: list[dict[str, Any]] = []
        for index, stage in enumerate(stages):
            if not stage["roles"]:
                continue
            tasks.append(
                {
                    "title": stage["name"],
                    "stage": stage["key"],
                    "role": stage["roles"][0],
                    "risk_level": stage["risk_level"],
                    "priority": 2 if index < 2 else 3,
                    "description": (
                        f"Tahap '{stage['name']}' untuk misi {data.mission_name}. "
                        "Dijalankan runtime agent saat Manager menjalankan misi (Production Monitor)."
                    ),
                }
            )
            if len(tasks) >= 12:
                break

        risks = [
            "Planner masih MOCK (tanpa LLM): struktur berasal dari template & kata kunci, bukan analisis AI.",
        ]
        r3 = [s["name"] for s in stages if s["risk_level"] in ("R3", "R5")]
        if r3:
            risks.append(f"Tahap {', '.join(r3)} wajib approval Manager (R3/R5) dan tidak dapat dilewati.")
        if {"tts.generate", "image.generate"} & set(tools):
            risks.append(
                "Provider TTS/gambar masih MOCK: hasil belum kualitas produksi sampai provider asli aktif."
            )
        if not data.has_budget:
            risks.append("Misi belum punya batas anggaran — atur sebelum provider berbayar diaktifkan.")
        if not data.kpis:
            risks.append("Belum ada KPI terukur; progres misi belum dapat dinilai.")
        if not data.context_notes:
            risks.append("Brain belum punya catatan relevan untuk misi ini; rencana hanya berbasis template.")

        total = sum(len(d["employees"]) for d in departments)
        summary = (
            f"[MOCK] Rencana AI CEO untuk '{data.mission_name}': {len(departments)} departemen, "
            f"{total} AI Employee, {len(stages)} tahap workflow, {len(tasks)} tugas awal."
        )
        return {
            "mock": True,
            "basis": basis,
            "provider": self.provider,
            "model": self.model,
            "summary": summary,
            "goal": data.goal,
            "template": data.template_key,
            "departments": departments,
            "workflow": stages,
            "tools": tools,
            "estimated_cost": {
                "currency": data.currency,
                "per_day": 0.0,
                "per_month": 0.0,
                "basis": (
                    "MOCK: provider mock tidak berbiaya. Estimasi riil tersedia saat provider asli aktif."
                ),
            },
            "risks": risks,
            "approvals_required": approvals,
            "initial_tasks": tasks,
            "kpis": data.kpis,
            "context": {
                "snapshot_id": data.context_snapshot_id,
                "notes": data.context_notes[:20],
                "tokens": data.context_tokens,
            },
        }
