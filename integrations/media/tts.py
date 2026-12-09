"""Text-to-speech lokal & gratis: Piper (bila dikonfigurasi) → eSpeak NG (bila terpasang) → MOCK.

* `TTS_PROVIDER=auto` memilih yang tersedia di komputer ini; `piper`, `espeak`, `mock` memaksa satu provider.
* MOCK menghasilkan nada sintetis (BUKAN ucapan) dan selalu berlabel MOCK — QC menandainya wajib diganti.
* Provider berbayar/cloud belum ada; tidak ada panggilan jaringan di modul ini.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from integrations.media.ffmpeg import MediaToolError, MediaToolMissing, Tools, mock_tone

PROVIDERS = ("auto", "piper", "espeak", "mock")
LABELS = {
    "piper": "Piper (lokal, gratis)",
    "espeak": "eSpeak NG (lokal, gratis)",
    "mock": "MOCK — nada sintetis, bukan suara",
}


@dataclass(frozen=True)
class Voice:
    provider: str  # piper | espeak | mock
    label: str
    mock: bool
    voice: str = ""
    executable: str = ""
    detail: str = ""


def _espeak() -> str | None:
    found = shutil.which("espeak-ng") or shutil.which("espeak")
    if found:
        return found
    # Installer Windows eSpeak NG (.msi) tidak menambahkan dirinya ke PATH — cek folder instalasi standar.
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env)
        if base:
            exe = Path(base) / "eSpeak NG" / "espeak-ng.exe"
            if exe.exists():
                return str(exe)
    return None


def _piper(piper_path: str) -> list[str] | None:
    if piper_path:
        return [piper_path] if Path(piper_path).exists() else None
    exe = shutil.which("piper")
    if exe:
        return [exe]
    try:
        import piper  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        return None
    return [sys.executable, "-m", "piper"]


def resolve(provider: str, *, voice: str = "id", piper_model: str = "", piper_path: str = "") -> Voice:
    provider = (provider or "auto").lower()
    if provider not in PROVIDERS:
        raise MediaToolMissing(f"TTS_PROVIDER '{provider}' tidak dikenal (pilihan: {', '.join(PROVIDERS)}).")
    if provider in ("auto", "piper"):
        cmd = _piper(piper_path)
        if piper_model and Path(piper_model).exists() and cmd:
            return Voice("piper", LABELS["piper"], False, voice=piper_model, executable=" ".join(cmd),
                         detail=Path(piper_model).name)  # fmt: skip
        if provider == "piper":
            raise MediaToolMissing(
                "Piper belum siap: pasang `piper` dan isi TTS_PIPER_MODEL dengan path model suara (.onnx)."
            )
    if provider in ("auto", "espeak"):
        exe = _espeak()
        if exe:
            return Voice("espeak", LABELS["espeak"], False, voice=voice or "id", executable=exe,
                         detail=f"suara '{voice or 'id'}'")  # fmt: skip
        if provider == "espeak":
            raise MediaToolMissing(
                "eSpeak NG tidak ditemukan (Linux: `sudo apt install espeak-ng`; "
                "Windows: installer eSpeak NG)."
            )
    if provider == "mock":
        return Voice("mock", LABELS["mock"], True, detail="TTS_PROVIDER=mock (dipilih di konfigurasi)")
    return Voice("mock", LABELS["mock"], True, detail="tidak ada TTS lokal terpasang (Piper/eSpeak NG)")


def synthesize(
    v: Voice, tools: Tools, text: str, dst: Path, *, words_per_minute: int = 150, timeout: float = 120
) -> None:
    """Tulis WAV ucapan `text` ke `dst`. Teks dikirim lewat file/stdin (bukan argumen shell)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if v.provider == "mock":
        words = max(1, len(text.split()))
        mock_tone(tools, dst, words / (words_per_minute / 60))
        return
    text_file = dst.with_suffix(".txt")
    text_file.write_text(text, encoding="utf-8")
    try:
        if v.provider == "espeak":
            args = [
                v.executable,
                "-v",
                v.voice,
                "-s",
                str(words_per_minute),
                "-w",
                str(dst),
                "-f",
                str(text_file),
            ]
            done = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603
        else:  # piper
            args = [*v.executable.split(" "), "--model", v.voice, "--output_file", str(dst)]
            if words_per_minute != 150:
                args += ["--length_scale", f"{150 / words_per_minute:.2f}"]
            done = subprocess.run(  # noqa: S603
                args, input=text, capture_output=True, text=True, timeout=timeout, check=False
            )
    except subprocess.TimeoutExpired as exc:
        raise MediaToolError(f"TTS {v.provider} melebihi batas waktu.") from exc
    finally:
        text_file.unlink(missing_ok=True)
    if done.returncode != 0 or not dst.exists() or dst.stat().st_size < 1000:
        raise MediaToolError(f"TTS {v.provider} gagal: {(done.stderr or done.stdout or '').strip()[-300:]}")
