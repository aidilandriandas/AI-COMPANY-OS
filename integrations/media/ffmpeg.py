"""FFmpeg & ffprobe: deteksi, render video 9:16, dan pengukuran untuk QC.

* Proses dijalankan tanpa shell (list argumen) dengan `cwd` = folder versi, dan path di dalam filter FFmpeg
  selalu RELATIF — menghindari masalah escape huruf drive (`C:`) di Windows.
* Output: MP4 H.264 (yuv420p, high, 30 fps) + AAC 128 kbps, 1080×1920, `+faststart` (bisa diputar sebelum
  selesai diunduh), plus preview ringan 540×960.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

WIDTH, HEIGHT, FPS = 1080, 1920, 30


class MediaToolMissing(RuntimeError):
    """FFmpeg/ffprobe/TTS tidak terpasang — error permanen (retry tidak membantu)."""


class MediaToolError(RuntimeError):
    pass


@dataclass(frozen=True)
class Tools:
    ffmpeg: str
    ffprobe: str


def find_tools(ffmpeg_path: str = "") -> Tools | None:
    if ffmpeg_path:
        exe = Path(ffmpeg_path)
        if exe.is_dir():
            exe = exe / ("ffmpeg.exe" if (exe / "ffmpeg.exe").exists() else "ffmpeg")
        probe = exe.with_name(exe.name.replace("ffmpeg", "ffprobe"))
        if exe.exists() and probe.exists():
            return Tools(str(exe), str(probe))
        return None
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    return Tools(ffmpeg, ffprobe) if ffmpeg and ffprobe else None


def require_tools(ffmpeg_path: str = "") -> Tools:
    tools = find_tools(ffmpeg_path)
    if tools is None:
        raise MediaToolMissing(
            "FFmpeg/ffprobe tidak ditemukan. Pasang FFmpeg (Linux: `sudo apt install ffmpeg`; Windows: "
            "`winget install Gyan.FFmpeg`) atau isi FFMPEG_PATH di .env."
        )
    return tools


def version(tools: Tools) -> str:
    out = run([tools.ffmpeg, "-hide_banner", "-version"], timeout=15)
    return out.splitlines()[0] if out else "?"


def run(args: list[str], *, cwd: Path | None = None, timeout: float = 600) -> str:
    try:
        done = subprocess.run(  # noqa: S603 — argumen list, tanpa shell
            args, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError as exc:
        raise MediaToolMissing(f"Program tidak ditemukan: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise MediaToolError(f"{Path(args[0]).name} melebihi batas waktu {timeout:.0f} dtk.") from exc
    if done.returncode != 0:
        tail = (done.stderr or done.stdout or "").strip().splitlines()[-6:]
        raise MediaToolError(
            f"{Path(args[0]).name} gagal (kode {done.returncode}): " + " | ".join(tail)[:800]
        )
    return (done.stdout or "") + (done.stderr or "")


def duration_of(tools: Tools, path: Path) -> float:
    out = run(
        [
            tools.ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        timeout=60,
    )
    try:
        return float(out.strip().splitlines()[0])
    except (ValueError, IndexError) as exc:
        raise MediaToolError(f"Durasi tidak terbaca: {path.name}") from exc


# ---------------------------------------------------------------------------- audio


def pad_audio(tools: Tools, src: Path, dst: Path, seconds: float) -> None:
    """Normalisasi ke 44.1 kHz stereo lalu tambahkan hening sampai durasi `seconds` persis."""
    run(
        [tools.ffmpeg, "-y", "-v", "error", "-i", str(src), "-af",
         f"aresample=44100,apad=whole_dur={seconds:.3f}", "-ac", "2", "-t", f"{seconds:.3f}", str(dst)],
        timeout=120,
    )  # fmt: skip


def concat_audio(tools: Tools, parts: list[Path], dst: Path, *, cwd: Path) -> None:
    """Gabung adegan lalu loudnorm (target -16 LUFS, puncak -1.5 dB) agar volume konsisten."""
    args = [tools.ffmpeg, "-y", "-v", "error"]
    for p in parts:
        args += ["-i", p.relative_to(cwd).as_posix()]
    inputs = "".join(f"[{i}:a]" for i in range(len(parts)))
    args += [
        "-filter_complex", f"{inputs}concat=n={len(parts)}:v=0:a=1,loudnorm=I=-16:TP=-1.5:LRA=11,"
        "aresample=44100[a]", "-map", "[a]", "-ac", "2", dst.relative_to(cwd).as_posix(),
    ]  # fmt: skip
    run(args, cwd=cwd, timeout=300)


def mock_tone(tools: Tools, dst: Path, seconds: float) -> None:
    """Audio MOCK: nada lembut berdenyut (BUKAN ucapan) dengan durasi sesuai perkiraan narasi."""
    run(
        [tools.ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i",
         f"sine=frequency=330:sample_rate=44100:duration={seconds:.3f}",
         "-af", "volume='0.25*(0.6+0.4*sin(2*PI*t*3))':eval=frame", "-ac", "1", str(dst)],
        timeout=60,
    )  # fmt: skip


# ---------------------------------------------------------------------------- video


def render_video(
    tools: Tools,
    *,
    cwd: Path,
    images: list[Path],
    durations: list[float],
    audio: Path,
    subtitles_ass: Path,
    fonts_dir: Path,
    output: Path,
    preset: str = "veryfast",
    crf: int = 20,
    timeout: float = 900,
) -> None:
    """Gambar adegan (gerak pan pelan) → concat → subtitle dibakar → H.264/AAC 1080×1920 30 fps."""
    rel = lambda p: p.relative_to(cwd).as_posix()  # noqa: E731
    args = [tools.ffmpeg, "-y", "-v", "error"]
    for img, dur in zip(images, durations, strict=True):
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", rel(img)]
    args += ["-i", rel(audio)]
    chains = []
    for i, dur in enumerate(durations):
        direction = "" if i % 2 == 0 else "1-"
        chains.append(
            f"[{i}:v]scale={int(WIDTH * 1.08)}:{int(HEIGHT * 1.08)},"
            f"crop={WIDTH}:{HEIGHT}:x='(in_w-out_w)/2':y='(in_h-out_h)*({direction}min(t/{dur:.3f},1))',"
            f"setsar=1,fps={FPS},format=yuv420p[v{i}]"
        )
    joined = "".join(f"[v{i}]" for i in range(len(images)))
    total = sum(durations)
    graph = (
        ";".join(chains)
        + f";{joined}concat=n={len(images)}:v=1:a=0[cat];"
        + f"[cat]subtitles=filename={rel(subtitles_ass)}:fontsdir={rel(fonts_dir)}[out]"
    )
    args += [
        "-filter_complex", graph, "-map", "[out]", "-map", f"{len(images)}:a",
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-profile:v", "high", "-level", "4.1",
        "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-t", f"{total:.3f}", "-movflags", "+faststart", rel(output),
    ]  # fmt: skip
    run(args, cwd=cwd, timeout=timeout)


def render_preview(tools: Tools, src: Path, dst: Path, *, timeout: float = 300) -> None:
    run(
        [tools.ffmpeg, "-y", "-v", "error", "-i", str(src), "-vf", "scale=540:960", "-c:v", "libx264",
         "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
         "-movflags", "+faststart", str(dst)],
        timeout=timeout,
    )  # fmt: skip


# ---------------------------------------------------------------------------- measurement (QC)


def probe(tools: Tools, path: Path) -> dict[str, Any]:
    out = run(
        [tools.ffprobe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
        timeout=60,
    )
    data = json.loads(out[out.index("{") :])
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    fps = 0.0
    if video and video.get("avg_frame_rate", "0/0") != "0/0":
        num, den = video["avg_frame_rate"].split("/")
        fps = round(float(num) / float(den or 1), 2)
    return {
        "has_video": video is not None,
        "has_audio": audio is not None,
        "video_codec": video.get("codec_name") if video else None,
        "pix_fmt": video.get("pix_fmt") if video else None,
        "profile": video.get("profile") if video else None,
        "width": video.get("width") if video else None,
        "height": video.get("height") if video else None,
        "fps": fps,
        "audio_codec": audio.get("codec_name") if audio else None,
        "sample_rate": int(audio.get("sample_rate", 0)) if audio else None,
        "channels": audio.get("channels") if audio else None,
        "duration": round(float(data.get("format", {}).get("duration", 0)), 3),
        "size_bytes": int(data.get("format", {}).get("size", 0)),
        "bit_rate": int(data.get("format", {}).get("bit_rate", 0) or 0),
    }


def decode_errors(tools: Tools, path: Path) -> str:
    """Dekode seluruh file; kosong = tidak ada error."""
    done = subprocess.run(  # noqa: S603
        [tools.ffmpeg, "-v", "error", "-i", str(path), "-f", "null", "-"],
        capture_output=True, text=True, timeout=600, check=False,
    )  # fmt: skip
    return (
        (done.stderr or "").strip()[:500]
        if done.returncode == 0
        else f"kode {done.returncode}: {done.stderr[-300:]}"
    )


def loudness(tools: Tools, path: Path) -> dict[str, float | None]:
    out = run([tools.ffmpeg, "-v", "info", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"])
    mean = re.search(r"mean_volume:\s*(-?[\d.]+|-inf) dB", out)
    peak = re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB", out)

    def val(m: re.Match[str] | None) -> float | None:
        if not m:
            return None
        return -120.0 if m.group(1) == "-inf" else float(m.group(1))

    return {"mean_volume": val(mean), "max_volume": val(peak)}


def black_ratio(tools: Tools, path: Path, duration: float) -> float:
    out = run(
        [tools.ffmpeg, "-v", "info", "-i", str(path), "-an", "-vf", "blackdetect=d=0.3:pix_th=0.10",
         "-f", "null", "-"],
    )  # fmt: skip
    black = sum(float(x) for x in re.findall(r"black_duration:([\d.]+)", out))
    return round(black / duration, 3) if duration else 0.0
