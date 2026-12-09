"""Metadata per platform (judul, caption, hashtag, kategori) + hash kanonik (approval Phase 8).

Dibuat oleh **MOCK SEO writer** berbasis template dari naskah & sumber — bukan LLM.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

PLATFORMS: dict[str, dict[str, Any]] = {
    "youtube_shorts": {"label": "YouTube Shorts", "title_max": 100, "text_max": 5000, "hashtags_max": 15},
    "tiktok": {"label": "TikTok", "title_max": 0, "text_max": 2200, "hashtags_max": 8},
    "instagram_reels": {"label": "Instagram Reels", "title_max": 0, "text_max": 2200, "hashtags_max": 30},
    "facebook_reels": {"label": "Facebook Reels", "title_max": 0, "text_max": 2200, "hashtags_max": 10},
}
DEFAULT_PLATFORMS = list(PLATFORMS)
METADATA_WRITER = "mock-seo-v1"

_STOP = {
    "dan",
    "yang",
    "di",
    "ke",
    "dari",
    "untuk",
    "dengan",
    "pada",
    "dalam",
    "the",
    "of",
    "a",
    "tentang",
    "ini",
}


def hashtags(*texts: str, limit: int = 8) -> list[str]:
    tags: list[str] = []
    for text in texts:
        for word in re.findall(r"[A-Za-zÀ-ÿ0-9]+", text):
            if len(word) < 4 or word.lower() in _STOP:
                continue
            tag = "#" + word[:1].upper() + word[1:].lower()
            if tag.lower() not in (t.lower() for t in tags):
                tags.append(tag)
    return tags[:limit]


def build_metadata(
    script: dict[str, Any],
    sources: list[dict[str, Any]],
    *,
    platforms: list[str] | None = None,
    category: str = "Education",
) -> dict[str, Any]:
    title = script["title"]
    topic = script.get("topic", title)
    summary = " ".join(s["narration"] for s in script["scenes"][1:-1])[:600]
    cited = [s for s in sources if s.get("url")]
    source_lines = (
        "\n".join(f"- {s['title']}: {s['url']}" for s in cited) or "- (sumber dicantumkan di Brain)"
    )
    base_tags = hashtags(topic, title)
    result: dict[str, Any] = {"writer": METADATA_WRITER, "mock": True, "platforms": {}}
    for key in platforms or DEFAULT_PLATFORMS:
        spec = PLATFORMS[key]
        tags = list(base_tags)
        if key == "youtube_shorts":
            tags = ["#Shorts", *tags]
        elif key == "tiktok":
            tags = [*tags, "#FYP"]
        tags = tags[: spec["hashtags_max"]]
        body = f"{script['hook']}\n\n{summary}\n\nSumber:\n{source_lines}\n\n{' '.join(tags)}"
        entry: dict[str, Any] = {
            "label": spec["label"],
            "caption": body[: spec["text_max"]],
            "hashtags": tags,
            "category": category,
        }
        if spec["title_max"]:
            entry["title"] = title[: spec["title_max"]]
        result["platforms"][key] = entry
    result["hash"] = metadata_hash(result["platforms"])
    return result


def metadata_hash(platforms: dict[str, Any]) -> str:
    canonical = json.dumps(platforms, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_metadata(platforms: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for key, entry in platforms.items():
        spec = PLATFORMS.get(key)
        if spec is None:
            problems.append(f"Platform tidak dikenal: {key}")
            continue
        if spec["title_max"] and not (0 < len(entry.get("title", "")) <= spec["title_max"]):
            problems.append(f"{spec['label']}: judul wajib 1–{spec['title_max']} karakter")
        if len(entry.get("caption", "")) > spec["text_max"]:
            problems.append(f"{spec['label']}: caption melebihi {spec['text_max']} karakter")
        if len(entry.get("hashtags", [])) > spec["hashtags_max"]:
            problems.append(f"{spec['label']}: hashtag melebihi {spec['hashtags_max']}")
    return problems
