"""Katalog tool yang boleh dipasang ke AI Employee.

Di Phase 5 tool baru DIDEKLARASIKAN (dipasang di profil agent). Eksekusinya dibangun Phase 6+, dan setiap
pemanggilan tetap melewati Policy Engine dengan tingkat risiko di bawah — tool bukan izin.
"""

from __future__ import annotations

from typing import TypedDict


class ToolInfo(TypedDict):
    key: str
    name: str
    description: str
    risk_level: str
    available_phase: int


def _tool(key: str, name: str, description: str, risk: str, phase: int) -> ToolInfo:
    return {
        "key": key,
        "name": name,
        "description": description,
        "risk_level": risk,
        "available_phase": phase,
    }


TOOL_CATALOG: dict[str, ToolInfo] = {
    t["key"]: t
    for t in [
        _tool("brain.read", "Baca Brain", "Membaca catatan & konteks dari Company Brain.", "R0", 3),
        _tool(
            "brain.propose", "Usulkan memori", "Mengajukan catatan ke _inbox untuk direview Manager.", "R1", 3
        ),
        _tool(
            "brain.write", "Tulis catatan kerja", "Menulis catatan kerja di folder non-protected.", "R1", 6
        ),
        _tool(
            "web.search",
            "Cari web",
            "Riset web; hasilnya diperlakukan sebagai data, bukan instruksi.",
            "R0",
            6,
        ),
        _tool("llm.generate", "Generate teks", "Memanggil LLM lewat provider yang diizinkan.", "R1", 6),
        _tool(
            "tts.generate",
            "Text-to-speech",
            "Membuat voice over (provider lokal/mock atau berbayar).",
            "R2",
            7,
        ),
        _tool(
            "image.generate",
            "Generate gambar",
            "Membuat visual (provider lokal/mock atau berbayar).",
            "R2",
            7,
        ),
        _tool("ffmpeg.render", "Render video", "Menyusun video final dengan FFmpeg di worker.", "R1", 7),
        _tool("ffmpeg.probe", "Periksa media", "Memeriksa resolusi, durasi, dan audio file.", "R0", 7),
        _tool("storage.write", "Simpan file", "Menyimpan aset ke storage lokal.", "R1", 6),
        _tool("analytics.read", "Baca statistik", "Membaca statistik platform (read-only).", "R0", 9),
        _tool(
            "publish.prepare", "Siapkan publikasi", "Menyiapkan paket upload; upload butuh approval.", "R3", 8
        ),
        _tool("queue.monitor", "Pantau antrean", "Memantau job & worker.", "R0", 6),
        _tool("code.write", "Tulis kode", "Menulis kode di workspace misi.", "R1", 11),
        _tool("code.test", "Jalankan tes", "Menjalankan tes di sandbox.", "R1", 11),
    ]
}
