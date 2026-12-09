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
        _s("market", "Riset pasar", ["market-researcher"], "R0"),
        _s("validate", "Validasi ide & business plan", ["business-analyst"]),
        _s("prd", "PRD & desain", ["product-manager", "ux-designer"]),
        _s("build", "Bangun MVP", ["fullstack-developer"]),
        _s("test", "QA", ["qa-engineer"]),
        _s("pitch", "Pitch", ["pitch-writer"]),
        _s("deploy", "Deploy landing page (approval Manager)", ["fullstack-developer"], "R3"),
    ],
    "website-growth": [
        _s("build", "Bangun website", ["web-developer"]),
        _s("content", "Artikel & SEO", ["content-writer", "seo-specialist"]),
        _s("deploy", "Deploy publik (approval Manager)", ["web-developer"], "R3"),
        _s(
            "promote",
            "Promosi terjadwal (approval Manager)",
            ["growth-marketer", "social-media-manager"],
            "R3",
        ),
        _s("analytics", "Laporan trafik", ["analytics-agent"], "R0"),
    ],
    "blank": [
        _s("research", "Riset", ["researcher"], "R0"),
        _s("execute", "Eksekusi", ["project-executor"]),
        _s("review", "Review kualitas", ["quality-reviewer"]),
        _s("manager", "Review Manager", [], "R3", "Hasil yang keluar perusahaan selalu lewat Manager."),
    ],
}
