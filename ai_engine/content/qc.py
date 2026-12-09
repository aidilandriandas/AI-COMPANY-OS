"""Skor QC Content Factory (MASTER_PROMPT 4.6) dari pengukuran nyata (ffprobe, volumedetect, blackdetect).

Bobot: akurasi fakta 25, storytelling 20, audio 15, visual 15, subtitle 10, hak aset 10, teknis 5. Lulus ≥ 85
**dan** tanpa hard-fail. Hard-fail: info menyesatkan / fakta penting tak terverifikasi, pelanggaran hak cipta
/ aset tanpa hak jelas, audio/video rusak, subtitle tidak sesuai.
"""

from __future__ import annotations

from typing import Any

from ai_engine.content.writer import MAX_SECONDS, MIN_SECONDS, word_count

WEIGHTS: dict[str, int] = {
    "facts": 25,
    "storytelling": 20,
    "audio": 15,
    "visual": 15,
    "subtitle": 10,
    "rights": 10,
    "technical": 5,
}
LABELS = {
    "facts": "Akurasi fakta",
    "storytelling": "Storytelling",
    "audio": "Audio",
    "visual": "Visual",
    "subtitle": "Subtitle",
    "rights": "Hak aset",
    "technical": "Teknis",
}
PASS_SCORE = 85
TARGET = {"width": 1080, "height": 1920, "fps": 30.0, "video_codec": "h264", "audio_codec": "aac"}
ALLOWED_LICENSES = {"owned-generated", "owned-procedural", "owned-tts", "manager-provided", "cc0", "cc-by"}


class _Category:
    def __init__(self, key: str) -> None:
        self.key = key
        self.score = 100.0
        self.findings: list[dict[str, Any]] = []
        self.hard_fails: list[str] = []

    def warn(self, message: str, penalty: float) -> None:
        self.score -= penalty
        self.findings.append({"category": self.key, "severity": "warning", "message": message})

    def info(self, message: str) -> None:
        self.findings.append({"category": self.key, "severity": "info", "message": message})

    def fail(self, message: str) -> None:
        self.score = 0
        self.hard_fails.append(message)
        self.findings.append({"category": self.key, "severity": "hard_fail", "message": message})


def evaluate(m: dict[str, Any]) -> dict[str, Any]:
    cats = {k: _Category(k) for k in WEIGHTS}
    probe = m.get("probe", {})

    # --- teknis
    tech = cats["technical"]
    if not probe.get("has_video") or not probe.get("has_audio"):
        tech.fail("Video atau audio rusak / stream tidak ada.")
    elif probe.get("decode_errors"):
        tech.fail(f"Video rusak: {probe['decode_errors'][:200]}")
    else:
        for key, want in TARGET.items():
            got = probe.get(key)
            if key == "fps":
                if abs(float(got or 0) - want) > 0.5:
                    tech.warn(f"FPS {got} (target {want:.0f}).", 30)
            elif got != want:
                tech.warn(f"{key} = {got} (target {want}).", 30)
        if probe.get("pix_fmt") != "yuv420p":
            tech.warn(f"pix_fmt {probe.get('pix_fmt')} (target yuv420p).", 20)
    duration = float(probe.get("duration") or 0)
    if probe.get("has_video") and not (MIN_SECONDS - 0.5 <= duration <= MAX_SECONDS + 0.5):
        tech.warn(f"Durasi {duration:.1f} dtk di luar 30–60 dtk.", 60)

    # --- audio
    audio = cats["audio"]
    a = m.get("audio", {})
    mean = a.get("mean_volume")
    peak = a.get("max_volume")
    if probe.get("has_audio"):
        if mean is None or mean < -60:
            audio.fail("Audio senyap / rusak (volume rata-rata < -60 dB).")
        else:
            if mean < -30:
                audio.warn(f"Narasi terlalu pelan ({mean:.1f} dB).", 25)
            if peak is not None and peak > -0.1:
                audio.warn(f"Audio clipping (puncak {peak:.1f} dB).", 25)
    if a.get("mock"):
        audio.warn("Suara MOCK (nada sintetis, bukan ucapan) — wajib diganti TTS nyata sebelum publish.", 50)
    elif a.get("provider"):
        audio.info(f"Narasi TTS lokal: {a['provider']}.")
    audio.info("Tanpa musik latar (menghindari masalah hak cipta).")

    # --- visual
    visual = cats["visual"]
    v = m.get("visual", {})
    black = float(v.get("black_ratio") or 0)
    if black > 0.5:
        visual.fail(f"Video sebagian besar hitam ({black:.0%}) — visual rusak.")
    elif black > 0.1:
        visual.warn(f"Frame hitam {black:.0%}.", 40)
    if probe.get("width") != TARGET["width"] or probe.get("height") != TARGET["height"]:
        visual.warn("Resolusi bukan 1080×1920 (9:16).", 40)
    if v.get("procedural"):
        visual.warn("Visual prosedural sederhana (gradien + teks), belum ada gambar/klip ilustrasi.", 10)

    # --- subtitle
    sub = cats["subtitle"]
    s = m.get("subtitle", {})
    if not s.get("cue_count"):
        sub.fail("Subtitle tidak ada.")
    elif not s.get("matches"):
        sub.fail("Subtitle tidak sesuai dengan narasi naskah.")
    elif duration and float(s.get("last_end") or 0) > duration + 0.5:
        sub.fail("Subtitle melewati akhir video (tidak sinkron).")

    # --- fakta
    facts = cats["facts"]
    f = m.get("facts", {})
    claims = {c["key"]: c for c in f.get("claims", [])}
    used = list(f.get("used_keys", []))
    if not used:
        facts.fail("Tidak ada fakta terverifikasi di naskah — konten tidak boleh dipublikasikan.")
    for key in used:
        claim = claims.get(key)
        if claim is None or claim.get("status") != "verified":
            facts.fail(f"Naskah memuat klaim yang tidak terverifikasi ({key}).")
    for claim in claims.values():
        if claim.get("important") and claim.get("status") != "verified":
            facts.fail(f'Fakta penting tidak terverifikasi: "{claim["text"][:80]}".')
        elif claim.get("status") != "verified":
            facts.warn(f"Klaim {claim['key']} tidak terverifikasi — tidak dipakai di naskah.", 5)
    if used and not facts.hard_fails:
        low = [k for k in used if float(claims[k].get("confidence", 0)) < 0.8]
        if low:
            facts.warn(
                f"{len(low)} klaim hanya bersumber URL dari brief (isi sumber belum dibuka otomatis)"
                " — cek saat review.",
                min(10, 3 * len(low)),
            )

    # --- storytelling
    story = cats["storytelling"]
    script = m.get("script", {})
    scenes = script.get("scenes", [])
    hook_words = word_count(scenes[0]["narration"]) if scenes else 0
    if not scenes:
        story.fail("Naskah kosong.")
    else:
        if hook_words > 30:
            story.warn(f"Hook terlalu panjang ({hook_words} kata).", 15)
        if not (3 <= len(scenes) <= 7):
            story.warn(f"Jumlah adegan {len(scenes)} (ideal 3–7).", 15)
        if scenes[-1].get("kind") != "cta":
            story.warn("Tidak ada ajakan (CTA) di akhir.", 10)
        if sum(1 for x in scenes if x.get("kind") == "fact") < 2:
            story.warn("Kurang dari 2 adegan fakta.", 10)
    if script.get("mock"):
        story.info("Naskah ditulis MOCK scriptwriter (template), bukan LLM.")

    # --- hak aset
    rights = cats["rights"]
    for asset in m.get("assets", []):
        if asset.get("license") not in ALLOWED_LICENSES:
            rights.fail(
                f"Aset tanpa hak jelas: {asset.get('kind')} ({asset.get('license') or 'tanpa lisensi'})."
            )

    scores = {k: max(0.0, round(c.score, 1)) for k, c in cats.items()}
    total = round(sum(scores[k] * WEIGHTS[k] / 100 for k in WEIGHTS), 1)
    hard_fails = [msg for c in cats.values() for msg in c.hard_fails]
    findings = [x for c in cats.values() for x in c.findings]
    return {
        "scores": scores,
        "weights": WEIGHTS,
        "total": total,
        "pass_score": PASS_SCORE,
        "hard_fail": bool(hard_fails),
        "hard_fails": hard_fails,
        "passed": total >= PASS_SCORE and not hard_fails,
        "findings": findings,
    }
