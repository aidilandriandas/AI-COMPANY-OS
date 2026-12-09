"""Aturan inti Policy Engine (murni, tanpa database).

Tingkat risiko R0–R5 (MASTER PROMPT §6.1). Dua aturan TIDAK dapat diubah dari mana pun
(Settings, .env, API, AI CEO, agent, maupun baris database yang diedit langsung):

* R3 — Publish  : selalu wajib review + approval Manager sebelum upload.
* R5 — Critical : selalu wajib approval Manager.

Mode diurutkan dari paling longgar ke paling ketat: auto < approval < blocked.
Nilai efektif = max(mode tersimpan, batas minimum level). Kill Switch memblokir R2–R5.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

RiskLevel = Literal["R0", "R1", "R2", "R3", "R4", "R5"]
Mode = Literal["auto", "approval", "blocked"]
Outcome = Literal["allowed", "requires_approval", "blocked"]

MODE_ORDER: Final[dict[str, int]] = {"auto": 0, "approval": 1, "blocked": 2}
MODE_TO_OUTCOME: Final[dict[str, Outcome]] = {
    "auto": "allowed",
    "approval": "requires_approval",
    "blocked": "blocked",
}
MODE_LABELS: Final[dict[str, str]] = {
    "auto": "Otomatis",
    "approval": "Butuh approval Manager",
    "blocked": "Dilarang",
}


@dataclass(frozen=True)
class RiskLevelDef:
    code: RiskLevel
    name: str
    examples: str
    default_mode: Mode
    #: Mode paling longgar yang diizinkan. None = bebas.
    floor: Mode | None
    #: Kill Switch menghentikan level ini.
    stopped_by_kill_switch: bool
    locked_reason: str = ""

    @property
    def locked(self) -> bool:
        return self.floor is not None


RISK_LEVELS: Final[dict[str, RiskLevelDef]] = {
    "R0": RiskLevelDef("R0", "Read", "Riset, membaca data, analisis", "auto", None, False),
    "R1": RiskLevelDef(
        "R1", "Internal Write", "Menulis naskah, kode, memori, render video", "auto", None, False
    ),
    "R2": RiskLevelDef(
        "R2",
        "Spend",
        "Memanggil API berbayar (otomatis dalam budget; berhenti bila budget habis)",
        "auto",
        None,
        True,
    ),
    "R3": RiskLevelDef(
        "R3",
        "Publish",
        "Upload konten, posting media sosial, deploy website publik",
        "approval",
        "approval",
        True,
        "Setiap upload/publikasi wajib direview & di-approve Manager. Tidak dapat dimatikan.",
    ),
    "R4": RiskLevelDef(
        "R4",
        "External Communication",
        "Mengirim email/DM ke orang lain, membalas komentar",
        "approval",
        None,
        True,
    ),
    "R5": RiskLevelDef(
        "R5",
        "Critical",
        "Pembayaran, membuat akun, beli domain/iklan, kontrak, legal, hapus data produksi",
        "approval",
        "approval",
        True,
        "Tindakan kritis selalu butuh approval Manager. Tidak dapat diubah.",
    ),
}


class PolicyRuleError(ValueError):
    """Perubahan policy melanggar aturan terkunci."""


def risk_level(code: str) -> RiskLevelDef:
    try:
        return RISK_LEVELS[code]
    except KeyError as exc:
        raise PolicyRuleError(f"Tingkat risiko tidak dikenal: {code!r} (gunakan R0–R5).") from exc


def stricter(a: str, b: str) -> str:
    return a if MODE_ORDER[a] >= MODE_ORDER[b] else b


def enforce_floor(level: RiskLevelDef, mode: str) -> str:
    """Mode efektif: tidak pernah lebih longgar dari batas minimum level (pertahanan berlapis)."""
    if mode not in MODE_ORDER:
        # Nilai rusak / tak dikenal di database diperlakukan paling ketat.
        return "blocked"
    return stricter(mode, level.floor) if level.floor else mode


def validate_mode_change(level: RiskLevelDef, mode: str) -> None:
    if mode not in MODE_ORDER:
        raise PolicyRuleError(f"Mode tidak dikenal: {mode!r} (gunakan auto, approval, atau blocked).")
    if level.floor and MODE_ORDER[mode] < MODE_ORDER[level.floor]:
        raise PolicyRuleError(f"{level.code} ({level.name}) terkunci: {level.locked_reason}")
