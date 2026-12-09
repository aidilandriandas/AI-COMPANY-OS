"""Tahap produksi berbasis file untuk satu versi video, di folder `storage/videos/<misi>/<konten>/v<N>/`.

Struktur folder versi:
    script.json, metadata.json
    audio/scene-01.wav … audio/voice.wav
    images/scene-01.png … images/thumbnail.png
    subtitles/subtitles.srt, subtitles/subtitles.ass
    video.mp4 (final 1080×1920), preview.mp4 (540×960)
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from ai_engine.content.subtitles import build_cues, coverage_matches, to_ass, to_srt
from ai_engine.content.writer import MAX_SECONDS, MIN_SECONDS
from integrations.media import ffmpeg, visuals
from integrations.media.tts import Voice, synthesize

SCENE_GAP = 0.45  # jeda setelah narasi tiap adegan (detik)
LEAD_IN = 0.3


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------- voice


def produce_voice(
    workdir: Path, script: dict[str, Any], voice: Voice, tools: ffmpeg.Tools, *, words_per_minute: int = 150
) -> dict[str, Any]:
    audio_dir = workdir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    raw: list[tuple[Path, float]] = []
    for scene in script["scenes"]:
        path = audio_dir / f"raw-{scene['index']:02d}.wav"
        synthesize(voice, tools, scene["narration"], path, words_per_minute=words_per_minute)
        raw.append((path, ffmpeg.duration_of(tools, path)))
    durations = [speech + SCENE_GAP for _, speech in raw]
    durations[0] += LEAD_IN
    total = sum(durations)
    if total > MAX_SECONDS:
        raise ffmpeg.MediaToolError(
            f"Narasi {total:.1f} dtk melebihi {MAX_SECONDS} dtk — naskah perlu dipersingkat."
        )
    if total < MIN_SECONDS:  # perpanjang adegan penutup (kartu CTA) sampai 30 dtk
        durations[-1] += MIN_SECONDS - total + 0.2
    timings: list[dict[str, float]] = []
    parts: list[Path] = []
    start = 0.0
    for i, ((path, speech), dur) in enumerate(zip(raw, durations, strict=True)):
        lead = LEAD_IN if i == 0 else 0.0
        padded = audio_dir / f"scene-{i + 1:02d}.wav"
        if lead:
            tmp = audio_dir / "lead.wav"
            ffmpeg.run(
                [tools.ffmpeg, "-y", "-v", "error", "-i", str(path), "-af",
                 f"adelay={int(lead * 1000)}:all=1", str(tmp)],
            )  # fmt: skip
            ffmpeg.pad_audio(tools, tmp, padded, dur)
            tmp.unlink(missing_ok=True)
        else:
            ffmpeg.pad_audio(tools, path, padded, dur)
        path.unlink(missing_ok=True)
        timings.append(
            {"start": round(start + lead, 3), "speech": round(speech, 3), "duration": round(dur, 3)}
        )
        parts.append(padded)
        start += dur
    ffmpeg.concat_audio(tools, parts, audio_dir / "voice.wav", cwd=workdir)
    return {
        "provider": voice.provider,
        "label": voice.label,
        "mock": voice.mock,
        "detail": voice.detail,
        "timings": timings,
        "total_seconds": round(sum(durations), 3),
    }


# ---------------------------------------------------------------------------- visuals


def produce_visuals(workdir: Path, script: dict[str, Any], *, seed: str, footer: str) -> list[Path]:
    total = len(script["scenes"])
    paths: list[Path] = []
    for scene in script["scenes"]:
        path = workdir / "images" / f"scene-{scene['index']:02d}.png"
        visuals.scene_card(
            path,
            seed=seed,
            index=scene["index"],
            total=total,
            headline=scene["headline"],
            footer=footer,
            kind=scene.get("kind", "fact"),
        )
        paths.append(path)
    thumb = workdir / "images" / "thumbnail.png"
    visuals.thumbnail(thumb, seed=seed, title=script["title"], subtitle=footer)
    paths.append(thumb)
    return paths


# ---------------------------------------------------------------------------- subtitles


def produce_subtitles(
    workdir: Path, script: dict[str, Any], timings: list[dict[str, float]]
) -> dict[str, Any]:
    cues = build_cues(script["scenes"], timings)
    sub_dir = workdir / "subtitles"
    sub_dir.mkdir(parents=True, exist_ok=True)
    (sub_dir / "subtitles.srt").write_text(to_srt(cues), encoding="utf-8")
    (sub_dir / "subtitles.ass").write_text(to_ass(cues), encoding="utf-8")
    return {"cue_count": len(cues), "last_end": cues[-1]["end"] if cues else 0, "cues": cues}


# ---------------------------------------------------------------------------- render


def render(
    workdir: Path,
    script: dict[str, Any],
    timings: list[dict[str, float]],
    tools: ffmpeg.Tools,
    *,
    preset: str,
) -> dict[str, Any]:
    fonts = workdir / "_work" / "fonts"
    fonts.mkdir(parents=True, exist_ok=True)
    for font in (visuals.FONT_BOLD, visuals.FONT_REGULAR):
        shutil.copy2(font, fonts / font.name)
    try:
        images = [workdir / "images" / f"scene-{s['index']:02d}.png" for s in script["scenes"]]
        output = workdir / "video.mp4"
        ffmpeg.render_video(
            tools,
            cwd=workdir,
            images=images,
            durations=[t["duration"] for t in timings],
            audio=workdir / "audio" / "voice.wav",
            subtitles_ass=workdir / "subtitles" / "subtitles.ass",
            fonts_dir=fonts,
            output=output,
            preset=preset,
        )
        ffmpeg.render_preview(tools, output, workdir / "preview.mp4")
    finally:
        shutil.rmtree(workdir / "_work", ignore_errors=True)
    return ffmpeg.probe(tools, workdir / "video.mp4")


# ---------------------------------------------------------------------------- measure (QC)


def measure(workdir: Path, script: dict[str, Any], tools: ffmpeg.Tools) -> dict[str, Any]:
    video = workdir / "video.mp4"
    probe = ffmpeg.probe(tools, video)
    probe["decode_errors"] = ffmpeg.decode_errors(tools, video)
    cues = build_cues_from_srt(workdir / "subtitles" / "subtitles.srt")
    return {
        "probe": probe,
        "audio": ffmpeg.loudness(tools, video),
        "visual": {"black_ratio": ffmpeg.black_ratio(tools, video, probe["duration"] or 0)},
        "subtitle": {
            "cue_count": len(cues),
            "last_end": cues[-1]["end"] if cues else 0,
            "matches": coverage_matches(script["scenes"], cues),
        },
    }


def build_cues_from_srt(path: Path) -> list[dict[str, Any]]:
    """Baca ulang SRT dari disk (yang benar-benar dibakar), bukan data di memori."""
    if not path.exists():
        return []
    cues: list[dict[str, Any]] = []
    for block in path.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = block.strip().splitlines()
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        start, end = (_parse_srt_time(x.strip()) for x in lines[1].split("-->"))
        cues.append({"start": start, "end": end, "text": " ".join(lines[2:])})
    return cues


def _parse_srt_time(value: str) -> float:
    hms, ms = value.split(",")
    h, m, s = (int(x) for x in hms.split(":"))
    return h * 3600 + m * 60 + s + int(ms) / 1000
