"""Template misi bawaan (MASTER PROMPT §1 & §4.6).

Template adalah DATA, bukan hardcode alur: disinkronkan ke tabel `mission_templates` saat backend
start (upsert per `key`, naikkan `version` untuk memperbarui). Daftar departemen/role dipakai AI CEO
(Phase 5) untuk menyusun Mission Plan; `workflow` berasal dari `ai_engine/workflows/builtin.py` dan
dijalankan runtime Phase 6. Template dapat diekspor/impor sebagai YAML/JSON.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.workflows.builtin import BUILTIN_WORKFLOWS
from backend.app.models import MissionTemplate

logger = logging.getLogger(__name__)

BUILTIN_TEMPLATES: list[dict[str, Any]] = [
    {
        "key": "content-factory",
        "name": "Content Factory",
        "version": 2,
        "description": (
            "Konten video faceless 9:16 untuk YouTube Shorts, TikTok, Instagram Reels, dan Facebook Reels. "
            "Upload otomatis HANYA setelah direview & di-approve Manager."
        ),
        "goal_template": (
            "Produksi video faceless 9:16 berdurasi 30–60 detik tentang <topik>, lolos QC (skor ≥ 85), "
            "lalu upload setelah di-approve Manager."
        ),
        "default_kpis": [
            {"name": "Video lolos QC", "target_value": 5, "unit": "video", "period": "daily"},
            {"name": "Skor QC rata-rata", "target_value": 85, "unit": "poin", "period": "weekly"},
        ],
        "departments": [
            {"name": "Research", "roles": ["Trend Researcher", "Fact Researcher", "Fact Checker"]},
            {"name": "Creative", "roles": ["Creative Director", "Scriptwriter", "Hook Specialist"]},
            {
                "name": "Production",
                "roles": ["Visual Designer", "Voice Artist", "Subtitle Specialist", "Video Editor"],
            },
            {
                "name": "Marketing",
                "roles": ["SEO Specialist", "Social Media Strategist", "Thumbnail Designer"],
            },
            {"name": "QC", "roles": ["Content Reviewer", "Copyright Reviewer", "Technical QA"]},
            {"name": "Publishing & Analytics", "roles": ["Publishing Agent", "Analytics Agent"]},
        ],
    },
    {
        "key": "startup-builder",
        "name": "Startup Builder",
        "version": 3,
        "description": (
            "Riset pasar, validasi ide, business plan, PRD, kode MVP di repository git, dan landing page. "
            "Deploy landing page HANYA setelah di-approve Manager."
        ),
        "goal_template": (
            "Riset dan validasi ide startup di bidang <bidang>, lalu bangun MVP dan landing page."
        ),
        "default_kpis": [
            {"name": "Ide tervalidasi", "target_value": 1, "unit": "ide", "period": "total"},
            {"name": "Landing page live", "target_value": 1, "unit": "halaman", "period": "total"},
        ],
        "departments": [
            {"name": "Research", "roles": ["Market Researcher", "Business Analyst", "Fact Checker"]},
            {"name": "Product", "roles": ["Product Manager", "UX Designer"]},
            {"name": "Engineering", "roles": ["Fullstack Developer", "QA Engineer"]},
            {"name": "Pitch", "roles": ["Pitch Writer"]},
        ],
    },
    {
        "key": "website-growth",
        "name": "Website + Growth",
        "version": 3,
        "description": "Bangun website, deploy (dengan approval R3), SEO, konten blog, promosi media sosial.",
        "goal_template": (
            "Bangun website tentang <topik>, isi <jumlah> artikel, lalu promosikan di media sosial."
        ),
        "default_kpis": [
            {"name": "Artikel terbit", "target_value": 20, "unit": "artikel", "period": "total"},
            {"name": "Pengunjung", "target_value": 100, "unit": "pengunjung", "period": "weekly"},
        ],
        "departments": [
            {"name": "Web", "roles": ["Web Developer"]},
            {"name": "Content", "roles": ["Content Writer", "SEO Specialist", "Fact Checker"]},
            {"name": "Growth", "roles": ["Growth Marketer", "Social Media Manager", "Analytics Agent"]},
        ],
    },
    {
        "key": "blank",
        "name": "Blank Mission",
        "version": 2,
        "description": ("Misi kosong: Manager menulis tujuan, AI CEO menyusun rencana organisasinya."),
        "goal_template": "",
        "default_kpis": [],
        "departments": [],
    },
]


for _template in BUILTIN_TEMPLATES:
    _template["workflow"] = BUILTIN_WORKFLOWS[_template["key"]]


def sync_builtin_templates(db: Session) -> int:
    """Upsert template bawaan. Mengembalikan jumlah template yang dibuat/diperbarui."""
    existing = {t.key: t for t in db.scalars(select(MissionTemplate))}
    changed = 0
    for data in BUILTIN_TEMPLATES:
        row = existing.get(data["key"])
        if row is None:
            db.add(MissionTemplate(is_builtin=True, **data))
            changed += 1
        elif row.is_builtin and row.version < data["version"]:
            for field, value in data.items():
                setattr(row, field, value)
            changed += 1
    if changed:
        db.commit()
    return changed
