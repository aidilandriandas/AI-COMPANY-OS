"""Subtitle dari narasi + durasi audio nyata per adegan → SRT & ASS (dibakar ke video oleh FFmpeg)."""

from __future__ import annotations

from typing import Any

from ai_engine.content.writer import words

MAX_WORDS_PER_LINE = 5
MAX_CHARS_PER_LINE = 30


def _chunks(text: str) -> list[str]:
    parts = text.split()
    chunks: list[str] = []
    current: list[str] = []
    for word in parts:
        candidate = " ".join([*current, word])
        if current and (len(current) >= MAX_WORDS_PER_LINE or len(candidate) > MAX_CHARS_PER_LINE):
            chunks.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
        if word.endswith((".", "!", "?")) and len(current) >= 2:
            chunks.append(" ".join(current))
            current = []
    if current:
        chunks.append(" ".join(current))
    return chunks


def build_cues(scenes: list[dict[str, Any]], timings: list[dict[str, float]]) -> list[dict[str, Any]]:
    """`timings[i]` = {"start", "speech"} adegan i (detik). Waktu tiap potongan proporsional jumlah huruf."""
    cues: list[dict[str, Any]] = []
    for scene, timing in zip(scenes, timings, strict=True):
        chunks = _chunks(scene["narration"])
        total_chars = sum(len(c) for c in chunks) or 1
        t = float(timing["start"])
        speech = float(timing["speech"])
        for chunk in chunks:
            length = speech * len(chunk) / total_chars
            cues.append(
                {"start": round(t, 3), "end": round(t + length, 3), "text": chunk, "scene": scene["index"]}
            )
            t += length
    return cues


def _srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ass_time(seconds: float) -> str:
    cs = int(round(seconds * 100))
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def to_srt(cues: list[dict[str, Any]]) -> str:
    blocks = [
        f"{i}\n{_srt_time(c['start'])} --> {_srt_time(c['end'])}\n{c['text']}\n"
        for i, c in enumerate(cues, 1)
    ]
    return "\n".join(blocks)


def to_ass(
    cues: list[dict[str, Any]], *, font: str = "DejaVu Sans", width: int = 1080, height: int = 1920
) -> str:
    def esc(text: str) -> str:
        return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")

    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},68,&H00FFFFFF,&H0000E1FF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,5,2,"
        "2,80,80,420,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [
        f"Dialogue: 0,{_ass_time(c['start'])},{_ass_time(c['end'])},Default,,0,0,0,,{esc(c['text'])}"
        for c in cues
    ]
    return header + "\n".join(lines) + "\n"


def coverage_matches(scenes: list[dict[str, Any]], cues: list[dict[str, Any]]) -> bool:
    """Teks subtitle harus sama persis (urutan kata) dengan narasi naskah."""
    narration = [w.lower() for s in scenes for w in words(s["narration"])]
    subtitle = [w.lower() for c in cues for w in words(c["text"])]
    return narration == subtitle
