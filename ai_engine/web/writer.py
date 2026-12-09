# ruff: noqa: E501 — file template teks/HTML/CSS; memecah kalimat prosa mengurangi keterbacaan.
"""Riset, cek fakta, rencana situs, dan penulisan artikel website (MOCK template writer).

Hanya klaim berstatus `verified` (punya URL http/https atau catatan Brain tepercaya) yang boleh masuk artikel.
Cek fakta memakai aturan yang sama dengan Content Factory (`ai_engine.content.writer.fact_check`).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from ai_engine.content.writer import Claim, Source, clean, fact_check, word_count

ARTICLE_WRITER = "mock-article-v1"
MAX_ARTICLES = 20
MAX_FACTS_PER_ARTICLE = 6

__all__ = ["fact_check", "research", "plan_site", "write_article", "slugify", "ARTICLE_WRITER"]


def slugify(text: str, limit: int = 60) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", norm.lower()).strip("-")
    return slug[:limit].strip("-")


def research(
    brief: dict[str, Any], brain_hits: list[dict[str, Any]] | None = None
) -> tuple[list[Source], list[Claim]]:
    """Sumber + klaim dari brief. Klaim website diberi `article` (indeks artikel) agar bisa ditempatkan."""
    sources: list[Source] = []
    claims: list[Claim] = []
    n = 0
    groups: list[tuple[int, list[dict[str, Any]]]] = []
    for a_idx, article in enumerate(brief.get("articles") or []):
        groups.append((a_idx, list(article.get("facts") or [])))
    if brief.get("facts"):
        groups.append((-1, list(brief["facts"])))
    for a_idx, facts in groups:
        for fact in facts:
            text = clean(str(fact.get("claim", "")), 400)
            if not text:
                continue
            n += 1
            url = clean(str(fact.get("source_url", "")), 500)
            title = clean(str(fact.get("source_title", "")), 200) or (url or "Tanpa sumber")
            sources.append(
                {"key": f"S{n}", "title": title, "url": url, "kind": "manager_brief", "trust": "manager"}
            )
            claim: dict[str, Any] = {
                "key": f"C{n}",
                "text": text,
                "source_key": f"S{n}",
                "important": bool(fact.get("important", True)),
                "article": a_idx,
            }
            claims.append(claim)  # type: ignore[arg-type]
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


def plan_site(brief: dict[str, Any]) -> dict[str, Any]:
    """Arsitektur informasi: halaman, slug unik, dan navigasi."""
    used: set[str] = {"tentang", "assets"}
    articles = []
    for i, article in enumerate((brief.get("articles") or [])[:MAX_ARTICLES]):
        base = slugify(str(article.get("title", ""))) or f"artikel-{i + 1}"
        slug, k = base, 2
        while slug in used:
            slug, k = f"{base}-{k}", k + 1
        used.add(slug)
        articles.append({"index": i, "slug": slug, "title": clean(str(article.get("title", "")), 120)})
    pages = [{"path": "index.html", "kind": "home", "title": brief.get("name", "")}]
    pages += [
        {"path": f"artikel/{a['slug']}/index.html", "kind": "article", "title": a["title"]} for a in articles
    ]
    if brief.get("kind") != "startup":
        pages.append({"path": "tentang/index.html", "kind": "about", "title": "Tentang"})
    pages.append({"path": "404.html", "kind": "404", "title": "Halaman tidak ditemukan"})
    return {"articles": articles, "pages": pages}


def _heading(text: str, limit: int = 70) -> str:
    first = re.split(r"[.;:!?]", text, maxsplit=1)[0].strip()
    words = first.split()
    if len(words) > 9:
        first = " ".join(words[:9]) + "…"
    return first[:limit] or text[:limit]


def write_article(
    site: dict[str, Any],
    article: dict[str, Any],
    plan_item: dict[str, Any],
    claims: list[Claim],
    sources: list[Source],
) -> dict[str, Any]:
    """Artikel dari klaim terverifikasi saja. Tanpa klaim terverifikasi → artikel tidak ditulis (dilaporkan)."""
    by_source = {s["key"]: s for s in sources}
    mine = [c for c in claims if c.get("article") == plan_item["index"]]
    usable = [c for c in mine if c.get("status") == "verified"][:MAX_FACTS_PER_ARTICLE]
    skipped = [c["key"] for c in mine if c.get("status") != "verified"]
    title = plan_item["title"]
    topic = clean(str(site.get("topic", "")), 120) or site.get("name", "")
    summary = clean(str(article.get("summary", "")), 300)
    if not usable:
        return {
            "slug": plan_item["slug"],
            "title": title,
            "written": False,
            "reason": "Tidak ada klaim terverifikasi untuk artikel ini — artikel tidak ditulis (penulis tidak mengarang).",
            "claim_keys": [],
            "skipped_claims": skipped,
        }
    intro = (
        summary
        or f"Artikel ini merangkum {len(usable)} fakta bersumber tentang {title.lower()} — bagian dari {topic}."
    )
    sections = []
    cited: list[dict[str, str]] = []
    for c in usable:
        src = by_source.get(c.get("source_key", ""), {})
        sections.append(
            {
                "heading": _heading(c["text"]),
                "paragraph": c["text"],
                "source_key": src.get("key", ""),
                "claim_key": c["key"],
            }
        )
        if src and src.get("key") not in [x["key"] for x in cited]:
            cited.append(
                {"key": src.get("key", ""), "title": src.get("title", ""), "url": src.get("url", "")}
            )
    closing = f"Itulah {len(usable)} fakta tentang {title.lower()}. Periksa sumber di bawah untuk membaca lebih lanjut."
    description = clean(summary or f"{len(usable)} fakta bersumber tentang {title}. {usable[0]['text']}", 155)
    body = " ".join([intro, *(s["paragraph"] for s in sections), closing])
    return {
        "slug": plan_item["slug"],
        "title": title,
        "written": True,
        "description": description,
        "intro": intro,
        "sections": sections,
        "closing": closing,
        "sources": cited,
        "claim_keys": [c["key"] for c in usable],
        "skipped_claims": skipped,
        "word_count": word_count(body),
        "writer": ARTICLE_WRITER,
        "mock": True,
    }
