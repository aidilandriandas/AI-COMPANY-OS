"""Metadata deploy + posting promosi media sosial per platform (MOCK copywriter berbasis template).

Teks promosi memakai placeholder `{url}` yang diganti URL situs yang sudah ter-deploy tepat saat posting —
placeholder ikut di-hash, jadi teks yang disetujui Manager tetap sama persis.
"""

from __future__ import annotations

from typing import Any

from ai_engine.content.metadata import hashtags as make_hashtags
from ai_engine.content.metadata import metadata_hash as md_hash

PROMO_WRITER = "mock-promo-v1"
URL_PLACEHOLDER = "{url}"
URL_WEIGHT = 23  # X menghitung setiap tautan sebagai 23 karakter

#: Platform Website + Growth. `kind` = deploy | social. `text_max` = batas karakter teks posting.
PLATFORMS: dict[str, dict[str, Any]] = {
    "website": {
        "label": "Website (deploy)",
        "kind": "deploy",
        "title_max": 70,
        "text_max": 160,
        "hashtags_max": 0,
    },
    "x": {"label": "X (Twitter)", "kind": "social", "title_max": 0, "text_max": 280, "hashtags_max": 3},
    "linkedin": {"label": "LinkedIn", "kind": "social", "title_max": 0, "text_max": 3000, "hashtags_max": 5},
    "facebook_page": {
        "label": "Facebook Page",
        "kind": "social",
        "title_max": 0,
        "text_max": 2000,
        "hashtags_max": 5,
    },
    "instagram_post": {
        "label": "Instagram (feed)",
        "kind": "social",
        "title_max": 0,
        "text_max": 2200,
        "hashtags_max": 15,
    },
}
SOCIAL = [k for k, v in PLATFORMS.items() if v["kind"] == "social"]


def x_length(text: str) -> int:
    """Panjang menurut aturan X: setiap URL = 23 karakter."""
    return len(text.replace(URL_PLACEHOLDER, "")) + text.count(URL_PLACEHOLDER) * URL_WEIGHT


def _trim(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def build_metadata(
    site: dict[str, Any], articles: list[dict[str, Any]], *, platforms: list[str]
) -> dict[str, Any]:
    """Entri per platform: `website` (judul & deskripsi situs) + posting promosi per platform sosial."""
    written = [a for a in articles if a.get("written")]
    name = site["name"]
    tagline = site.get("tagline") or site.get("description", "")
    tags_all = make_hashtags(name, site.get("topic", ""), *(a["title"] for a in written), limit=15)
    out: dict[str, Any] = {}
    for key in platforms:
        spec = PLATFORMS[key]
        if key == "website":
            out[key] = {
                "label": spec["label"],
                "title": _trim(name, spec["title_max"]),
                "caption": _trim(tagline or name, spec["text_max"]),
                "hashtags": [],
                "category": "website",
            }
            continue
        tags = tags_all[: spec["hashtags_max"]]
        if site.get("kind") == "startup":
            lead = f"Kenalkan {name}: {tagline}".strip()
            lines = [lead]
            if site.get("problem") and key != "x":
                lines.append(f"Masalahnya: {site['problem']}")
            feats = [f["title"] for f in site.get("features", [])][:3]
            if feats and key != "x":
                lines.append("Fitur: " + ", ".join(feats) + ".")
        else:
            lead = f"{name} — {tagline}".strip(" —")
            lines = [lead]
            if written and key != "x":
                lines.append("Artikel baru:")
                lines += [f"• {a['title']}" for a in written[:5]]
            elif written:
                lines.append(f"Baca: {written[0]['title']}")
        cta = "Kunjungi " + URL_PLACEHOLDER if key != "instagram_post" else "Tautan ada di bio."
        body = "\n".join(lines)
        tag_text = " ".join(tags)
        if key == "x":
            budget = spec["text_max"] - x_length(f"\n{cta}\n{tag_text}")
            body = _trim(body, max(40, budget))
        text = f"{body}\n\n{cta}" + (f"\n\n{tag_text}" if tag_text else "")
        if key != "x":
            text = _trim(text, spec["text_max"])
        out[key] = {
            "label": spec["label"],
            "caption": text,
            "hashtags": tags,
            "category": "promotion",
            "image": "assets/og/home.png" if key == "instagram_post" else "",
        }
    return out


def metadata_hash(platforms: dict[str, Any]) -> str:
    """Sama persis dengan hash metadata Content Factory (dipakai bersama approval)."""
    return md_hash(platforms)


def validate_metadata(platforms: dict[str, Any]) -> list[str]:
    problems = []
    for key, entry in platforms.items():
        spec = PLATFORMS.get(key)
        if spec is None:
            problems.append(f"Platform tidak dikenal: {key}")
            continue
        text = entry.get("caption", "")
        length = x_length(text) if key == "x" else len(text)
        if length > spec["text_max"]:
            problems.append(f"{spec['label']}: teks {length} > {spec['text_max']} karakter")
        if spec["title_max"] and len(entry.get("title", "")) > spec["title_max"]:
            problems.append(f"{spec['label']}: judul terlalu panjang")
        if len(entry.get("hashtags", [])) > spec["hashtags_max"]:
            problems.append(f"{spec['label']}: hashtag > {spec['hashtags_max']}")
    return problems


def render_caption(text: str, url: str) -> str:
    """Ganti placeholder `{url}` dengan URL situs yang sudah ter-deploy."""
    return text.replace(URL_PLACEHOLDER, url)
