"""Definisi workflow bawaan per template misi — DATA, bukan alur hardcode.

Di Phase 5 workflow disimpan di Mission Plan dan ditampilkan. Runtime (LangGraph, checkpoint, retry)
yang menjalankan definisi ini dibangun di Phase 6; Workflow Studio untuk mengubahnya juga di Phase 6.
Setiap tahap mencatat agent (template key) dan tingkat risiko tindakannya.
"""

from __future__ import annotations

from typing import Any


def _s(key: str, name: str, roles: list[str], risk: str = "R1", note: str = "") -> dict[str, Any]:
    return {"key": key, "name": name, "roles": roles, "risk_level": risk, "note": note}


BUILTIN_WORKFLOWS: dict[str, list[dict[str, Any]]] = {
    "content-factory": [
        _s("research", "Riset topik & fakta", ["trend-researcher", "fact-researcher"], "R0"),
        _s("fact-check", "Cek fakta", ["fact-checker"], "R0"),
        _s("script", "Naskah & hook", ["scriptwriter", "hook-specialist", "creative-director"]),
        _s(
            "voice",
            "Voice over (TTS)",
            ["voice-artist"],
            "R2",
            "Memakai provider TTS; berbayar bila bukan mock/lokal.",
        ),
        _s("visual", "Visual & thumbnail", ["visual-designer", "thumbnail-designer"], "R2"),
        _s("subtitle", "Subtitle", ["subtitle-specialist"]),
        _s("edit", "Render video (FFmpeg)", ["video-editor"]),
        _s(
            "qc",
            "QC (skor ≥ 85, tanpa hard-fail)",
            ["content-reviewer", "copyright-reviewer", "technical-qa"],
        ),
        _s("metadata", "Metadata per platform", ["seo-specialist", "social-media-strategist"]),
        _s("review", "Review & approval Manager", [], "R3", "Wajib — tidak dapat dilewati."),
        _s("publish", "Upload setelah approval", ["publishing-agent"], "R3"),
        _s("analytics", "Analitik & pelajaran", ["analytics-agent"], "R0"),
    ],
    "startup-builder": [
        _s("market", "Riset pasar", ["market-researcher", "business-analyst"], "R0"),
        _s("fact-check", "Cek fakta pasar", ["fact-checker", "business-analyst"], "R0"),
        _s("validate", "Validasi ide (skor heuristik)", ["business-analyst"]),
        _s("business-plan", "Business plan (Lean Canvas)", ["business-analyst", "product-manager"]),
        _s("prd", "PRD & user stories", ["product-manager"]),
        _s("mvp", "Kode MVP + repository git", ["fullstack-developer"]),
        _s("landing", "Landing page", ["ux-designer", "fullstack-developer"]),
        _s("test", "QA: test MVP + audit landing page", ["qa-engineer"]),
        _s("pitch", "Pitch & posting peluncuran", ["pitch-writer"]),
        _s("review", "Review & approval Manager", [], "R3", "Wajib — tidak dapat dilewati."),
        _s("deploy", "Deploy landing page (setelah approval)", ["fullstack-developer"], "R3"),
    ],
    "website-growth": [
        _s("research", "Riset topik & fakta artikel", ["content-writer", "seo-specialist"], "R0"),
        _s("fact-check", "Cek fakta", ["fact-checker", "seo-specialist"], "R0"),
        _s("plan", "Arsitektur situs & SEO", ["seo-specialist"]),
        _s("write", "Tulis artikel", ["content-writer"]),
        _s("build", "Bangun website statis", ["web-developer"]),
        _s("qa", "QA: SEO, teknis, aksesibilitas", ["seo-specialist", "web-developer"]),
        _s("promo", "Posting promosi per platform", ["social-media-manager", "growth-marketer"]),
        _s("review", "Review & approval Manager", [], "R3", "Wajib — tidak dapat dilewati."),
        _s("deploy", "Deploy publik (setelah approval)", ["web-developer"], "R3"),
        _s("promote", "Promosi terjadwal (setelah approval)", ["social-media-manager"], "R3"),
        _s("analytics", "Laporan trafik", ["analytics-agent"], "R0"),
    ],
    "blank": [
        _s("research", "Riset", ["researcher"], "R0"),
        _s("execute", "Eksekusi", ["project-executor"]),
        _s("review", "Review kualitas", ["quality-reviewer"]),
        _s("manager", "Review Manager", [], "R3", "Hasil yang keluar perusahaan selalu lewat Manager."),
    ],
}
