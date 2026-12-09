"""Audit SEO, QA teknis, aksesibilitas, dan skor kualitas website (tanpa jaringan).

Pemeriksaan dilakukan pada file hasil build (HTML di-parse dengan `html.parser`). Skor kualitas berbobot:
fakta 25, konten 20, SEO 20, teknis 20, aksesibilitas 15. Lulus ≥ 85 **tanpa hard-fail**. Hard-fail:
klaim penting tak terverifikasi, tautan internal rusak, halaman wajib hilang, rahasia di file,
skrip eksternal.
"""

from __future__ import annotations

import json
import posixpath
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote, urlsplit

from brain_engine.security.secret_scanner import scan_text

PASS_SCORE = 85
WEIGHTS = {"facts": 25, "content": 20, "seo": 20, "technical": 20, "accessibility": 15}
LABELS = {
    "facts": "Akurasi fakta",
    "content": "Konten",
    "seo": "SEO",
    "technical": "Teknis",
    "accessibility": "Aksesibilitas",
}
MAX_PAGE_BYTES = 200_000
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang = ""
        self.title = ""
        self.meta: dict[str, str] = {}
        self.links: list[str] = []
        self.assets: list[str] = []
        self.images: list[dict[str, str]] = []
        self.headings: list[tuple[int, str]] = []
        self.anchors_without_text = 0
        self.ids: set[str] = set()
        self.external_scripts: list[str] = []
        self.jsonld: list[str] = []
        self.canonical = ""
        self.has_viewport = False
        self.stack: list[str] = []
        self.unclosed_errors = 0
        self._text_target: str | None = None
        self._buf: list[str] = []
        self._anchor_text: list[str] | None = None
        self.text_words = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "title":
            self._text_target, self._buf = "title", []
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._text_target, self._buf = tag, []
        elif tag == "meta":
            key = a.get("name") or a.get("property") or ""
            if key:
                self.meta[key] = a.get("content", "")
            if a.get("name") == "viewport":
                self.has_viewport = True
        elif tag == "link":
            if a.get("rel") == "canonical":
                self.canonical = a.get("href", "")
            elif a.get("href"):
                self.assets.append(a["href"])
        elif tag == "a":
            if a.get("href"):
                self.links.append(a["href"])
            self._anchor_text = []
        elif tag == "img":
            self.images.append({"src": a.get("src", ""), "alt": a.get("alt") if "alt" in a else None})  # type: ignore[dict-item]
            if a.get("src"):
                self.assets.append(a["src"])
        elif tag == "script":
            if a.get("src"):
                self.external_scripts.append(a["src"])
            if a.get("type") == "application/ld+json":
                self._text_target, self._buf = "jsonld", []
        if tag not in _VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if self._text_target and (
            tag == self._text_target or (self._text_target == "jsonld" and tag == "script")
        ):
            text = "".join(self._buf).strip()
            if self._text_target == "title":
                self.title = text
            elif self._text_target == "jsonld":
                self.jsonld.append(text)
            else:
                self.headings.append((int(self._text_target[1]), text))
            self._text_target = None
        if tag == "a" and self._anchor_text is not None:
            if not "".join(self._anchor_text).strip():
                self.anchors_without_text += 1
            self._anchor_text = None
        if tag in _VOID:
            return
        if tag in self.stack:
            while self.stack and self.stack[-1] != tag:
                self.stack.pop()
                self.unclosed_errors += 1
            self.stack.pop()
        else:
            self.unclosed_errors += 1

    def handle_data(self, data: str) -> None:
        if self._text_target:
            self._buf.append(data)
        if self._anchor_text is not None:
            self._anchor_text.append(data)
        if self._text_target != "jsonld":
            self.text_words += len(data.split())


def parse(html: str) -> _Page:
    page = _Page()
    page.feed(html)
    page.close()
    return page


def _resolve(page_path: str, href: str) -> tuple[str | None, str]:
    """Tautan relatif → path file di situs. None bila eksternal/mailto."""
    parts = urlsplit(href)
    if parts.scheme or href.startswith("//"):
        return None, ""
    if not parts.path:
        return page_path, parts.fragment
    target = posixpath.normpath(posixpath.join(posixpath.dirname(page_path), unquote(parts.path)))
    if parts.path.endswith("/"):
        target = posixpath.join(target, "index.html")
    return target, parts.fragment


def _check(
    key: str, label: str, passed: bool, message: str, severity: str = "warning", **extra: Any
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "passed": passed,
        "severity": "ok" if passed else severity,
        "message": message,
        **extra,
    }


def audit_site(
    files: dict[str, bytes], *, base_url: str = "", known_secrets: tuple[str, ...] = ()
) -> dict[str, Any]:
    """SEO + teknis + aksesibilitas per halaman dan per situs."""
    pages: dict[str, _Page] = {}
    for path, data in files.items():
        if path.endswith(".html"):
            pages[path] = parse(data.decode("utf-8", "replace"))
    broken: list[str] = []
    missing_assets: list[str] = []
    for path, page in pages.items():
        for href in page.links:
            target, frag = _resolve(path, href)
            if target is None:
                continue
            if target not in files:
                broken.append(f"{path} → {href}")
            elif frag and target.endswith(".html") and frag not in pages.get(target, page).ids:
                broken.append(f"{path} → {href} (anchor)")
        for src in page.assets:
            target, _ = _resolve(path, src)
            if target is not None and target not in files:
                missing_assets.append(f"{path} → {src}")
    public = [p for p in pages if p != "404.html"]
    titles = [pages[p].title for p in public]
    rows = []
    for path in sorted(public):
        p = pages[path]
        rows.append(
            {
                "path": path,
                "title": p.title,
                "title_length": len(p.title),
                "description_length": len(p.meta.get("description", "")),
                "h1": sum(1 for lvl, _ in p.headings if lvl == 1),
                "words": p.text_words,
                "links": len(p.links),
                "bytes": len(files[path]),
            }
        )
    seo: list[dict[str, Any]] = []
    tech: list[dict[str, Any]] = []
    a11y: list[dict[str, Any]] = []
    bad_titles = [r["path"] for r in rows if not 10 <= r["title_length"] <= 65]
    seo.append(
        _check(
            "title",
            "Judul 10–65 karakter",
            not bad_titles,
            "Semua judul pas." if not bad_titles else f"Perlu diperbaiki: {', '.join(bad_titles)}",
        )
    )
    bad_desc = [r["path"] for r in rows if not 50 <= r["description_length"] <= 160]
    seo.append(
        _check(
            "description",
            "Meta description 50–160 karakter",
            not bad_desc,
            "Semua deskripsi pas." if not bad_desc else f"Perlu diperbaiki: {', '.join(bad_desc)}",
        )
    )
    bad_h1 = [r["path"] for r in rows if r["h1"] != 1]
    seo.append(
        _check(
            "h1",
            "Tepat satu H1 per halaman",
            not bad_h1,
            "OK." if not bad_h1 else f"H1 tidak tunggal: {', '.join(bad_h1)}",
        )
    )
    dup = sorted({t for t in titles if titles.count(t) > 1})
    seo.append(
        _check(
            "unique_titles",
            "Judul halaman unik",
            not dup,
            "OK." if not dup else f"Judul ganda: {', '.join(dup)}",
        )
    )
    og_missing = [p for p in public if not pages[p].meta.get("og:title") or not pages[p].meta.get("og:image")]
    seo.append(
        _check(
            "open_graph",
            "Open Graph (judul & gambar) lengkap",
            not og_missing,
            "OK." if not og_missing else f"Kurang: {', '.join(og_missing)}",
        )
    )
    ld_bad = []
    for p in public:
        for block in pages[p].jsonld:
            try:
                json.loads(block)
            except ValueError:
                ld_bad.append(p)
    seo.append(
        _check(
            "jsonld",
            "Data terstruktur JSON-LD valid",
            not ld_bad,
            "OK." if not ld_bad else f"JSON-LD rusak: {', '.join(ld_bad)}",
        )
    )
    if base_url:
        sitemap = files.get("sitemap.xml", b"").decode("utf-8", "replace")
        uncovered = [
            p for p in public if base_url.rstrip("/") + "/" + p.removesuffix("index.html") not in sitemap
        ]
        seo.append(
            _check(
                "sitemap",
                "sitemap.xml mencakup semua halaman",
                bool(sitemap) and not uncovered,
                "OK." if not uncovered else f"Belum masuk sitemap: {', '.join(uncovered)}",
            )
        )
        no_canon = [p for p in public if not pages[p].canonical.startswith(base_url.rstrip("/"))]
        seo.append(
            _check(
                "canonical",
                "URL canonical",
                not no_canon,
                "OK." if not no_canon else f"Tanpa canonical: {', '.join(no_canon)}",
            )
        )
        robots = files.get("robots.txt", b"").decode()
        seo.append(
            _check(
                "robots",
                "robots.txt menunjuk sitemap",
                "Sitemap:" in robots,
                "OK." if "Sitemap:" in robots else "robots.txt tanpa Sitemap.",
            )
        )
    else:
        seo.append(
            _check(
                "base_url",
                "Alamat situs (base URL)",
                False,
                "Base URL belum diisi — sitemap, canonical, dan RSS tidak dibuat. "
                "Isi alamat situs lalu produksi ulang.",
            )
        )
    tech.append(
        _check(
            "links",
            "Tautan internal tidak rusak",
            not broken,
            "Semua tautan internal valid." if not broken else "Rusak: " + "; ".join(broken[:8]),
            "hard_fail",
        )
    )
    tech.append(
        _check(
            "assets",
            "Aset yang dirujuk ada",
            not missing_assets,
            "OK." if not missing_assets else "Hilang: " + "; ".join(missing_assets[:8]),
            "hard_fail",
        )
    )
    required = ["index.html", "404.html", "robots.txt"]
    missing_required = [r for r in required if r not in files]
    tech.append(
        _check(
            "required",
            "Halaman wajib ada (beranda, 404, robots)",
            not missing_required,
            "OK." if not missing_required else f"Hilang: {', '.join(missing_required)}",
            "hard_fail",
        )
    )
    ext = sorted({s for p in pages.values() for s in p.external_scripts})
    tech.append(
        _check(
            "no_third_party_js",
            "Tanpa skrip pihak ketiga",
            not ext,
            "OK — tanpa pelacak/skrip eksternal." if not ext else f"Skrip eksternal: {', '.join(ext)}",
            "hard_fail",
        )
    )
    heavy = [r["path"] for r in rows if r["bytes"] > MAX_PAGE_BYTES]
    tech.append(
        _check(
            "weight",
            "Ukuran HTML ≤ 200 KB per halaman",
            not heavy,
            "OK." if not heavy else f"Terlalu besar: {', '.join(heavy)}",
        )
    )
    malformed = [p for p, pg in pages.items() if pg.unclosed_errors]
    tech.append(
        _check(
            "markup",
            "Struktur HTML rapi (tag tertutup)",
            not malformed,
            "OK." if not malformed else f"Tag tidak seimbang: {', '.join(malformed)}",
        )
    )
    no_vp = [p for p, pg in pages.items() if not pg.has_viewport]
    tech.append(
        _check(
            "viewport",
            "Responsif (meta viewport)",
            not no_vp,
            "OK." if not no_vp else f"Tanpa viewport: {', '.join(no_vp)}",
        )
    )
    leaks = []
    for path, data in files.items():
        if path.endswith((".html", ".css", ".js", ".xml", ".txt", ".json", ".md", ".svg")):
            if scan_text(data.decode("utf-8", "replace"), known_secrets):
                leaks.append(path)
    tech.append(
        _check(
            "secrets",
            "Tidak ada rahasia/API key di file",
            not leaks,
            "OK." if not leaks else f"Rahasia terdeteksi di: {', '.join(leaks)}",
            "hard_fail",
        )
    )
    no_lang = [p for p, pg in pages.items() if not pg.lang]
    a11y.append(
        _check(
            "lang",
            "Atribut bahasa (lang)",
            not no_lang,
            "OK." if not no_lang else f"Tanpa lang: {', '.join(no_lang)}",
        )
    )
    no_alt = [f"{p}: {img['src']}" for p, pg in pages.items() for img in pg.images if img["alt"] is None]
    a11y.append(
        _check(
            "alt",
            "Semua gambar punya teks alt",
            not no_alt,
            "OK." if not no_alt else "Tanpa alt: " + "; ".join(no_alt[:6]),
        )
    )
    empty_links = [p for p, pg in pages.items() if pg.anchors_without_text]
    a11y.append(
        _check(
            "link_text",
            "Tautan punya teks",
            not empty_links,
            "OK." if not empty_links else f"Tautan kosong di: {', '.join(empty_links)}",
        )
    )
    skips = []
    for p, pg in pages.items():
        last = 0
        for lvl, _ in pg.headings:
            if last and lvl > last + 1:
                skips.append(p)
                break
            last = lvl
    a11y.append(
        _check(
            "heading_order",
            "Urutan heading tidak melompat",
            not skips,
            "OK." if not skips else f"Heading melompat: {', '.join(skips)}",
        )
    )
    no_skip = [p for p, pg in pages.items() if "isi" not in pg.ids]
    a11y.append(
        _check(
            "skip_link",
            "Tautan 'langsung ke isi'",
            not no_skip,
            "OK." if not no_skip else f"Tanpa target #isi: {', '.join(no_skip)}",
        )
    )
    return {"pages": rows, "seo": seo, "technical": tech, "accessibility": a11y, "broken_links": broken}


def _score(checks: list[dict[str, Any]]) -> float:
    if not checks:
        return 100.0
    return round(100.0 * sum(1 for c in checks if c["passed"]) / len(checks), 1)


def evaluate(
    audit: dict[str, Any],
    claims: list[dict[str, Any]],
    articles: list[dict[str, Any]],
    *,
    kind: str = "website",
) -> dict[str, Any]:
    """Skor kualitas berbobot + hard-fail. `articles` = hasil `write_article` (website) atau [] (startup)."""
    important = [c for c in claims if c.get("important")]
    unverified_important = [c["key"] for c in important if c.get("status") != "verified"]
    verified = [c for c in claims if c.get("status") == "verified"]
    facts_score = 100.0 if not claims else round(100.0 * len(verified) / len(claims), 1)
    findings: list[dict[str, str]] = []
    hard_fails: list[str] = []
    if unverified_important:
        hard_fails.append(
            f"Klaim penting tanpa sumber yang dapat ditelusuri: {', '.join(unverified_important)}"
        )
    if kind == "website":
        written = [a for a in articles if a.get("written")]
        not_written = [a["title"] for a in articles if not a.get("written")]
        content_score = (
            100.0
            if articles and not not_written
            else (round(100.0 * len(written) / len(articles), 1) if articles else 0.0)
        )
        thin = [a["title"] for a in written if a.get("word_count", 0) < 60]
        if thin:
            content_score = max(0.0, content_score - 10 * len(thin))
            findings.append(
                {
                    "category": "content",
                    "severity": "warning",
                    "message": f"Artikel pendek (< 60 kata): {', '.join(thin)}",
                }
            )
        if not written:
            hard_fails.append("Tidak ada satu pun artikel yang bisa ditulis dari fakta terverifikasi.")
        for title in not_written:
            findings.append(
                {
                    "category": "content",
                    "severity": "warning",
                    "message": f"Artikel '{title}' tidak ditulis: tidak ada fakta terverifikasi.",
                }
            )
    else:
        content_score = 100.0
    scores = {
        "facts": facts_score,
        "content": content_score,
        "seo": _score(audit["seo"]),
        "technical": _score(audit["technical"]),
        "accessibility": _score(audit["accessibility"]),
    }
    for group in ("seo", "technical", "accessibility"):
        for c in audit[group]:
            if c["passed"]:
                continue
            if c["severity"] == "hard_fail":
                hard_fails.append(f"{c['label']}: {c['message']}")
            else:
                findings.append(
                    {"category": group, "severity": "warning", "message": f"{c['label']}: {c['message']}"}
                )
    total = round(sum(scores[k] * WEIGHTS[k] for k in WEIGHTS) / 100.0, 1)
    return {
        "total": total,
        "passed": total >= PASS_SCORE and not hard_fails,
        "hard_fail": bool(hard_fails),
        "pass_score": PASS_SCORE,
        "scores": scores,
        "weights": WEIGHTS,
        "labels": LABELS,
        "hard_fails": hard_fails,
        "findings": findings,
    }
