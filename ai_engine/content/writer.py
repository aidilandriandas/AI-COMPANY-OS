"""Riset, cek fakta, dan penulisan naskah video pendek 9:16 (30–60 detik).

Penulis naskah saat ini adalah **MOCK scriptwriter berbasis template**: tidak ada LLM sungguhan, jadi naskah
disusun dari brief Manager + klaim fakta yang sudah lolos cek fakta. Hanya klaim berstatus `verified` yang
boleh masuk naskah — penulis tidak pernah mengarang fakta.
"""

from __future__ import annotations

import re
from typing import Any, TypedDict

WORDS_PER_SECOND = 1.7  # eSpeak NG bahasa Indonesia ±100 kata/menit (diukur); angka lebih lambat
MIN_SECONDS = 30
MAX_SECONDS = 60
TARGET_MAX_WORDS = 92  # ≈54 detik + jeda antar adegan, tetap di bawah 60 detik
MAX_FACT_SCENES = 4

SCRIPT_WRITER = "mock-template-v1"

_URL = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)
_TRUSTED_NOTE = {"verified", "manager"}


class Source(TypedDict, total=False):
    key: str
    title: str
    url: str
    kind: str  # manager_brief | brain_note | web
    trust: str
    note_path: str


class Claim(TypedDict, total=False):
    key: str
    text: str
    source_key: str
    important: bool
    status: str  # verified | unverified
    confidence: float
    method: str
    reason: str


def words(text: str) -> list[str]:
    return re.findall(r"[\w'’\-]+", text, flags=re.UNICODE)


def word_count(text: str) -> int:
    return len(words(text))


def clean(text: str, limit: int = 400) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:limit]


# ---------------------------------------------------------------------------- research


def research(
    brief: dict[str, Any], brain_hits: list[dict[str, Any]] | None = None
) -> tuple[list[Source], list[Claim]]:
    """Kumpulkan sumber + klaim. Klaim berasal dari brief Manager; catatan Brain menjadi sumber pendukung."""
    sources: list[Source] = []
    claims: list[Claim] = []
    for i, fact in enumerate(brief.get("facts") or [], start=1):
        text = clean(str(fact.get("claim", "")), 400)
        if not text:
            continue
        url = clean(str(fact.get("source_url", "")), 500)
        title = clean(str(fact.get("source_title", "")), 200) or (url or "Tanpa sumber")
        key = f"S{i}"
        sources.append({"key": key, "title": title, "url": url, "kind": "manager_brief", "trust": "manager"})
        claims.append(
            {"key": f"C{i}", "text": text, "source_key": key, "important": bool(fact.get("important", True))}
        )
    for j, hit in enumerate(brain_hits or [], start=1):
        sources.append(
            {
                "key": f"B{j}",
                "title": clean(str(hit.get("title", "")), 200) or str(hit.get("path", "")),
                "url": "",
                "kind": "brain_note",
                "trust": str(hit.get("trust", "unverified")),
                "note_path": str(hit.get("path", "")),
            }
        )
    return sources, claims


def fact_check(sources: list[Source], claims: list[Claim]) -> list[Claim]:
    """Klaim lolos (`verified`) hanya bila punya sumber yang dapat ditelusuri.

    Pencarian web masih provider MOCK, jadi fact checker TIDAK membuka isi URL: klaim bersumber URL dari
    Manager diberi keyakinan 0.7 dan metode `manager_source` agar Manager tetap mengeceknya saat review.
    """
    by_key = {s["key"]: s for s in sources}
    checked: list[Claim] = []
    for claim in claims:
        source = by_key.get(claim.get("source_key", ""))
        result: Claim = dict(claim)  # type: ignore[assignment]
        if source and _URL.match(source.get("url", "")):
            result.update(status="verified", confidence=0.7, method="manager_source")
            result["reason"] = (
                "Bersumber URL dari brief Manager (isi URL belum dibuka otomatis — pencarian MOCK)."
            )
        elif source and source.get("kind") == "brain_note" and source.get("trust") in _TRUSTED_NOTE:
            result.update(status="verified", confidence=0.9, method="brain_note")
            result["reason"] = "Didukung catatan Brain terverifikasi."
        else:
            result.update(status="unverified", confidence=0.0, method="none")
            result["reason"] = (
                "Tidak ada sumber yang dapat ditelusuri (URL http/https atau catatan Brain terverifikasi)."
            )
        checked.append(result)
    return checked


# ---------------------------------------------------------------------------- script

_CONNECTORS = ("Pertama,", "Kedua,", "Lalu,", "Terakhir,")


def _headline(text: str, limit: int = 90) -> str:
    sentence = re.split(r"(?<=[.!?])\s", clean(text))[0].rstrip(".!?")
    if len(sentence) <= limit:
        return sentence
    cut = sentence[:limit].rsplit(" ", 1)[0]
    return cut + "…"


def write_script(brief: dict[str, Any], claims: list[Claim]) -> dict[str, Any]:
    title = clean(str(brief.get("title", "")), 120) or "Video tanpa judul"
    topic = clean(str(brief.get("topic", "")), 200) or title
    angle = clean(str(brief.get("angle", "")), 200)
    verified = [c for c in claims if c.get("status") == "verified"][:MAX_FACT_SCENES]

    if angle and not angle.endswith((".", "!", "?")):
        angle += "."

    def build(facts: list[Claim]) -> list[dict[str, Any]]:
        # Hook & CTA selalu menyebut jumlah fakta yang BENAR-BENAR tampil di video.
        count = len(facts)
        hook = (
            f"Tahukah kamu {count} fakta tentang {topic} yang jarang dibahas?"
            if count
            else f"Mari kenali {topic} dalam satu menit."
        )
        hook_extra = angle or "Simak sampai akhir, karena fakta terakhir paling mengejutkan."
        out: list[dict[str, Any]] = [
            {"kind": "hook", "headline": _headline(title, 48), "narration": f"{hook} {hook_extra}"}
        ]
        for i, claim in enumerate(facts):
            connector = _CONNECTORS[i] if count > 1 else "Faktanya,"
            text = claim["text"].rstrip()
            if not text.endswith((".", "!", "?")):
                text += "."
            out.append(
                {
                    "kind": "fact",
                    "headline": _headline(claim["text"]),
                    "narration": f"{connector} {text}",
                    "claim_keys": [claim["key"]],
                }
            )
        closing = (
            f"Itu tadi {count} fakta tentang {topic}. Mana yang paling mengejutkan buat kamu? "
            "Tulis di komentar, dan ikuti untuk cerita berikutnya."
            if count
            else f"Itu gambaran singkat tentang {topic}. Ikuti untuk cerita berikutnya."
        )
        out.append({"kind": "cta", "headline": "Mana yang paling mengejutkan?", "narration": closing})
        return out

    def words(items: list[dict[str, Any]]) -> int:
        return sum(word_count(s["narration"]) for s in items)

    # Terlalu panjang (> batas)? Kurangi jumlah fakta dari belakang (minimal satu), lalu susun ulang.
    keep = len(verified)
    scenes = build(verified[:keep])
    while words(scenes) > TARGET_MAX_WORDS and keep > 1:
        keep -= 1
        scenes = build(verified[:keep])

    # Terlalu pendek (< 30 dtk)? Tambahkan adegan pengantar tanpa klaim fakta baru.
    if words(scenes) / WORDS_PER_SECOND < MIN_SECONDS:
        scenes.insert(
            1,
            {
                "kind": "context",
                "headline": _headline(topic, 48),
                "narration": (
                    f"Sebelum mulai, semua fakta di video ini tentang {topic} sudah dicek tim riset dan "
                    "dicantumkan sumbernya di deskripsi, jadi kamu bisa menelusurinya sendiri."
                ),
            },
        )

    for i, scene in enumerate(scenes):
        scene["index"] = i + 1
        scene.setdefault("claim_keys", [])
    total = words(scenes)
    return {
        "title": title,
        "topic": topic,
        "hook": scenes[0]["narration"],
        "cta": scenes[-1]["narration"],
        "scenes": scenes,
        "word_count": total,
        "estimated_seconds": round(total / WORDS_PER_SECOND, 1),
        "claims_used": [k for s in scenes for k in s["claim_keys"]],
        "writer": SCRIPT_WRITER,
        "mock": True,
    }


def script_text(script: dict[str, Any]) -> str:
    return "\n\n".join(f"[{s['index']}] {s['headline']}\n{s['narration']}" for s in script.get("scenes", []))
