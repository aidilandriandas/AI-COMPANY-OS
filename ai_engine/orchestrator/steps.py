"""Langkah eksekusi tugas — DATA, bukan alur hardcode.

Setiap tugas dijalankan sebagai graph LangGraph linear yang dibangun dari daftar langkah ini. Tahap
workflow boleh mengganti daftar langkahnya (`steps`) dan jumlah percobaan (`max_attempts`) lewat
Workflow Studio; langkah hanya boleh dipilih dari STEP_LIBRARY.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

StepKind = Literal["context", "llm", "tool", "handoff"]


class StepDef(TypedDict):
    key: str
    name: str
    kind: StepKind
    purpose: str


STEP_LIBRARY: dict[str, StepDef] = {
    "context": {"key": "context", "name": "Baca konteks Brain", "kind": "context", "purpose": "context"},
    "work": {"key": "work", "name": "Kerjakan tugas", "kind": "llm", "purpose": "work"},
    #: Phase 7: alat sungguhan (TTS, visual, FFmpeg, QC) untuk tugas produksi konten
    "produce": {"key": "produce", "name": "Jalankan alat produksi", "kind": "tool", "purpose": "produce"},
    "review": {"key": "review", "name": "Cek mandiri", "kind": "llm", "purpose": "review"},
    "handoff": {"key": "handoff", "name": "Tulis handoff note", "kind": "handoff", "purpose": "handoff"},
}

DEFAULT_STEPS: tuple[str, ...] = ("context", "work", "review", "handoff")
DEFAULT_MAX_ATTEMPTS = 3
MAX_ATTEMPTS_LIMIT = 5


class StepConfigError(ValueError):
    pass


def validate_steps(keys: list[str]) -> list[str]:
    if not keys:
        raise StepConfigError("Minimal satu langkah.")
    unknown = [k for k in keys if k not in STEP_LIBRARY]
    if unknown:
        raise StepConfigError(f"Langkah tidak dikenal: {', '.join(unknown)}.")
    if len(set(keys)) != len(keys):
        raise StepConfigError("Langkah tidak boleh berulang.")
    if keys[0] != "context":
        raise StepConfigError("Langkah pertama wajib 'context' (agent selalu membaca Brain lebih dulu).")
    if keys[-1] != "handoff":
        raise StepConfigError("Langkah terakhir wajib 'handoff' (write-back ke Brain).")
    return keys


def steps_for_stage(stage: dict[str, Any] | None) -> list[StepDef]:
    keys = list((stage or {}).get("steps") or DEFAULT_STEPS)
    try:
        keys = validate_steps(keys)
    except StepConfigError:
        keys = list(DEFAULT_STEPS)
    return [dict(STEP_LIBRARY[k]) for k in keys]  # type: ignore[misc]


def with_produce_step(steps: list[StepDef]) -> list[StepDef]:
    """Tugas produksi konten wajib punya langkah `produce` (disisipkan sebelum review bila belum ada)."""
    if any(s["key"] == "produce" for s in steps):
        return steps
    keys = [s["key"] for s in steps]
    at = keys.index("review") if "review" in keys else len(steps) - 1
    return [*steps[:at], dict(STEP_LIBRARY["produce"]), *steps[at:]]  # type: ignore[list-item]


def max_attempts_for_stage(stage: dict[str, Any] | None) -> int:
    value = (stage or {}).get("max_attempts", DEFAULT_MAX_ATTEMPTS)
    try:
        return max(1, min(int(value), MAX_ATTEMPTS_LIMIT))
    except (TypeError, ValueError):
        return DEFAULT_MAX_ATTEMPTS
