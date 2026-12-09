# ruff: noqa: E501 — file template teks/HTML/CSS; memecah kalimat prosa mengurangi keterbacaan.
"""Generator situs statis orisinal: HTML semantik + CSS tanpa skrip pihak ketiga, sitemap, robots, RSS, JSON-LD.

Semua tautan internal relatif terhadap halaman (situs bisa dipratinjau di subfolder mana pun dan di-deploy ke
hosting statis apa pun). URL absolut (canonical, og:url, sitemap, RSS) hanya dibuat bila `base_url` diisi.
Gambar OG (PNG 1200×630) dirender terpisah oleh `integrations/web/og.py`; builder hanya mereferensikannya.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from html import escape
from typing import Any
from xml.sax.saxutils import escape as xml_escape

BUILDER = "aicos-static-v1"
PALETTES = [
    ("#0f172a", "#4f46e5", "#eef2ff"),
    ("#111827", "#0d9488", "#ecfdf5"),
    ("#1c1917", "#c2410c", "#fff7ed"),
    ("#172554", "#2563eb", "#eff6ff"),
    ("#3b0764", "#9333ea", "#faf5ff"),
]


def palette(seed: str) -> tuple[str, str, str]:
    return PALETTES[int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(PALETTES)]


def og_images(site: dict[str, Any], articles: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Daftar gambar OG yang harus dirender (path, judul, subjudul)."""
    items = [{"path": "assets/og/home.png", "title": site["name"], "subtitle": site.get("tagline", "")}]
    for a in articles:
        if a.get("written"):
            items.append(
                {"path": f"assets/og/{a['slug']}.png", "title": a["title"], "subtitle": site["name"]}
            )
    return items


def _jsonld(data: dict[str, Any]) -> str:
    """JSON aman di dalam <script>: `<`, `>`, `&` di-escape agar input tidak bisa menutup tag."""
    text = json.dumps(data, ensure_ascii=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _rel(depth: int) -> str:
    return "../" * depth


def _abs(base_url: str, path: str) -> str:
    clean = path.removesuffix("index.html")
    return base_url.rstrip("/") + "/" + clean


def _css(seed: str) -> str:
    dark, accent, soft = palette(seed)
    return f""":root {{ --ink: {dark}; --accent: {accent}; --soft: {soft}; --muted: #475569; --line: #e2e8f0; }}
* {{ box-sizing: border-box; }}
html {{ -webkit-text-size-adjust: 100%; }}
body {{ margin: 0; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; color: var(--ink);
  line-height: 1.65; background: #fff; }}
a {{ color: var(--accent); }}
a:focus-visible, button:focus-visible {{ outline: 3px solid var(--accent); outline-offset: 2px; }}
.skip {{ position: absolute; left: -999px; }} .skip:focus {{ left: 1rem; top: 1rem; background: #fff; padding: .5rem; }}
.wrap {{ max-width: 960px; margin: 0 auto; padding: 0 1.25rem; }}
header.site {{ border-bottom: 1px solid var(--line); }}
header.site .wrap {{ display: flex; align-items: center; justify-content: space-between; gap: 1rem; padding-top: 1rem;
  padding-bottom: 1rem; flex-wrap: wrap; }}
.brand {{ font-weight: 700; font-size: 1.15rem; color: var(--ink); text-decoration: none; }}
nav ul {{ list-style: none; display: flex; gap: 1rem; margin: 0; padding: 0; }}
nav a {{ color: var(--muted); text-decoration: none; }} nav a:hover {{ color: var(--accent); }}
.hero {{ background: var(--soft); padding: 3.5rem 0 3rem; }}
.hero h1 {{ font-size: clamp(1.9rem, 4vw, 2.8rem); line-height: 1.15; margin: 0 0 .75rem; }}
.hero p {{ font-size: 1.15rem; color: var(--muted); max-width: 46rem; margin: 0; }}
.cta {{ display: inline-block; margin-top: 1.5rem; background: var(--accent); color: #fff; padding: .75rem 1.25rem;
  border-radius: .6rem; text-decoration: none; font-weight: 600; }}
main {{ padding: 2.5rem 0 3rem; }}
.grid {{ display: grid; gap: 1.25rem; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); }}
.card {{ border: 1px solid var(--line); border-radius: .9rem; padding: 1.25rem; }}
.card h2, .card h3 {{ font-size: 1.15rem; margin: 0 0 .5rem; line-height: 1.3; }}
.card p {{ margin: 0; color: var(--muted); }}
article.post {{ max-width: 46rem; }}
article.post h1 {{ font-size: clamp(1.7rem, 3.5vw, 2.4rem); line-height: 1.2; }}
article.post h2 {{ margin-top: 2rem; font-size: 1.3rem; }}
.lead {{ font-size: 1.15rem; color: var(--muted); }}
.sources {{ border-top: 1px solid var(--line); margin-top: 2.5rem; padding-top: 1rem; font-size: .95rem; }}
.badge {{ display: inline-block; font-size: .8rem; background: var(--soft); color: var(--accent); border-radius: 999px;
  padding: .15rem .6rem; }}
footer.site {{ border-top: 1px solid var(--line); color: var(--muted); font-size: .9rem; padding: 1.5rem 0 2.5rem; }}
@media (prefers-reduced-motion: no-preference) {{ html {{ scroll-behavior: smooth; }} }}
"""


def _page(
    site: dict[str, Any],
    path: str,
    *,
    title: str,
    description: str,
    body: str,
    og_image: str = "assets/og/home.png",
    og_type: str = "website",
    jsonld: dict[str, Any] | None = None,
    nav: list[tuple[str, str]],
) -> str:
    depth = path.count("/")
    rel = _rel(depth)
    base = site.get("base_url", "")
    head_abs = ""
    if base:
        head_abs = (
            f'<link rel="canonical" href="{escape(_abs(base, path))}">\n'
            f'<meta property="og:url" content="{escape(_abs(base, path))}">\n'
            f'<meta property="og:image" content="{escape(_abs(base, og_image))}">\n'
        )
    else:
        head_abs = f'<meta property="og:image" content="{rel}{og_image}">\n'
    ld = f'<script type="application/ld+json">{_jsonld(jsonld)}</script>\n' if jsonld else ""
    nav_html = "".join(f'<li><a href="{rel}{href}">{escape(label)}</a></li>' for href, label in nav)
    full_title = title if title == site["name"] else f"{title} — {site['name']}"
    return f"""<!DOCTYPE html>
<html lang="{escape(site.get("language", "id"))}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(full_title)}</title>
<meta name="description" content="{escape(description)}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(description)}">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="{escape(site["name"])}">
<meta name="twitter:card" content="summary_large_image">
<meta name="generator" content="AI Company OS ({BUILDER})">
{head_abs}<link rel="icon" href="{rel}favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{rel}assets/style.css">
{ld}</head>
<body>
<a class="skip" href="#isi">Langsung ke isi</a>
<header class="site"><div class="wrap"><a class="brand" href="{rel}index.html">{escape(site["name"])}</a>
<nav aria-label="Navigasi utama"><ul>{nav_html}</ul></nav></div></header>
{body}
<footer class="site"><div class="wrap">© {escape(site["name"])}. Dibuat dengan AI Company OS — setiap fakta mencantumkan sumbernya.</div></footer>
</body>
</html>
"""


def _nav(site: dict[str, Any]) -> list[tuple[str, str]]:
    if site.get("kind") == "startup":
        return [("index.html#fitur", "Fitur"), ("index.html#kontak", "Kontak")]
    return [("index.html", "Beranda"), ("index.html#artikel", "Artikel"), ("tentang/index.html", "Tentang")]


def _home(site: dict[str, Any], articles: list[dict[str, Any]]) -> str:
    written = [a for a in articles if a.get("written")]
    cards = "".join(
        f'<li class="card"><h3><a href="artikel/{a["slug"]}/index.html">{escape(a["title"])}</a></h3>'
        f"<p>{escape(a['description'])}</p></li>"
        for a in written
    )
    listing = (
        f'<ul class="grid" style="list-style:none;padding:0">{cards}</ul>'
        if cards
        else "<p>Belum ada artikel terbit.</p>"
    )
    return f"""<section class="hero"><div class="wrap"><h1>{escape(site["name"])}</h1>
<p>{escape(site.get("tagline") or site.get("description", ""))}</p></div></section>
<main id="isi"><div class="wrap"><h2 id="artikel">Artikel terbaru</h2>{listing}</div></main>"""


def _landing(site: dict[str, Any], facts: list[dict[str, str]]) -> str:
    features = "".join(
        f'<li class="card"><h3>{escape(f["title"])}</h3><p>{escape(f["description"])}</p></li>'
        for f in site.get("features", [])
    )
    fact_items = "".join(
        f'<li>{escape(f["text"])} <a href="{escape(f["url"])}" rel="noopener">[{escape(f["source"])}]</a></li>'
        for f in facts
        if f.get("url")
    )
    facts_html = (
        f'<section aria-labelledby="pasar"><h2 id="pasar">Kenapa sekarang</h2><ul>{fact_items}</ul></section>'
        if fact_items
        else ""
    )
    email = site.get("contact_email", "")
    subject = f"Tertarik dengan {site['name']}"
    contact = (
        f'<a class="cta" href="mailto:{escape(email)}?subject={escape(subject)}">Hubungi kami</a>'
        if email
        else ""
    )
    return f"""<section class="hero"><div class="wrap"><span class="badge">{escape(site.get("audience", ""))}</span>
<h1>{escape(site["name"])}</h1><p>{escape(site.get("tagline", ""))}</p>{contact}</div></section>
<main id="isi"><div class="wrap">
<section aria-labelledby="masalah"><h2 id="masalah">Masalah</h2><p>{escape(site.get("problem", ""))}</p></section>
<section aria-labelledby="solusi"><h2 id="solusi">Solusi</h2><p>{escape(site.get("solution", ""))}</p></section>
<section aria-labelledby="fitur-h"><h2 id="fitur">Fitur</h2><ul class="grid" style="list-style:none;padding:0">{features}</ul></section>
{facts_html}
<section aria-labelledby="kontak-h"><h2 id="kontak">Kontak</h2>
<p>{"Tertarik mencoba lebih awal? Kirim email ke " + escape(email) + "." if email else "Kontak belum diisi."}</p>
</section></div></main>"""


def _article(site: dict[str, Any], a: dict[str, Any]) -> str:
    sections = "".join(
        f'<h2>{escape(s["heading"])}</h2><p>{escape(s["paragraph"])} <a href="#sumber-{escape(s["source_key"])}">'
        f"[{escape(s['source_key'])}]</a></p>"
        for s in a["sections"]
    )
    sources = "".join(
        f'<li id="sumber-{escape(s["key"])}">{escape(s["key"])} — '
        + (
            f'<a href="{escape(s["url"])}" rel="noopener">{escape(s["title"])}</a>'
            if s["url"]
            else escape(s["title"])
        )
        + "</li>"
        for s in a["sources"]
    )
    return f"""<main id="isi"><div class="wrap"><article class="post">
<p><a href="../../index.html">← Semua artikel</a></p>
<h1>{escape(a["title"])}</h1><p class="lead">{escape(a["intro"])}</p>
{sections}<p>{escape(a["closing"])}</p>
<section class="sources" aria-labelledby="sumber"><h2 id="sumber">Sumber</h2><ol>{sources}</ol></section>
</article></div></main>"""


def _about(site: dict[str, Any]) -> str:
    return f"""<main id="isi"><div class="wrap"><article class="post"><h1>Tentang {escape(site["name"])}</h1>
<p class="lead">{escape(site.get("description") or site.get("tagline", ""))}</p>
<p>Setiap artikel di situs ini hanya memuat fakta yang memiliki sumber, dan sumber itu dicantumkan di akhir artikel.
Konten disusun oleh tim AI dan diperiksa Manager sebelum terbit.</p></article></div></main>"""


def _sitemap(base: str, pages: list[str], built_on: str = "") -> str:
    today = built_on or datetime.now(UTC).date().isoformat()
    urls = "".join(
        f"<url><loc>{xml_escape(_abs(base, p))}</loc><lastmod>{today}</lastmod></url>" for p in pages
    )
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'


def _rss(site: dict[str, Any], articles: list[dict[str, Any]]) -> str:
    base = site["base_url"]
    items = []
    for a in articles:
        if not a.get("written"):
            continue
        link = _abs(base, f"artikel/{a['slug']}/")
        items.append(
            f"<item><title>{xml_escape(a['title'])}</title><link>{xml_escape(link)}</link>"
            f"<guid>{xml_escape(link)}</guid><description>{xml_escape(a['description'])}</description></item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
        f"<title>{xml_escape(site['name'])}</title><link>{xml_escape(base)}</link>"
        f"<description>{xml_escape(site.get('tagline', ''))}</description>{''.join(items)}</channel></rss>\n"
    )


def _favicon(site: dict[str, Any]) -> str:
    _, accent, _ = palette(site["name"])
    letter = escape((site["name"][:1] or "A").upper())
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        f'<rect width="64" height="64" rx="14" fill="{accent}"/>'
        f'<text x="32" y="44" font-size="34" text-anchor="middle" fill="#fff" font-family="sans-serif" '
        f'font-weight="700">{letter}</text></svg>\n'
    )


def build_site(
    site: dict[str, Any], articles: list[dict[str, Any]], *, facts: list[dict[str, str]] | None = None
) -> dict[str, bytes]:
    """Kembalikan {path relatif: isi}. Tidak termasuk PNG OG (dirender terpisah, lihat `og_images`)."""
    nav = _nav(site)
    files: dict[str, str] = {}
    is_startup = site.get("kind") == "startup"
    home_desc = (site.get("tagline") or site.get("description") or site["name"])[:155]
    org: dict[str, Any] = {"@context": "https://schema.org", "@type": "WebSite", "name": site["name"]}
    if site.get("base_url"):
        org["url"] = site["base_url"]
    files["index.html"] = _page(
        site,
        "index.html",
        title=site["name"],
        description=home_desc,
        body=_landing(site, facts or []) if is_startup else _home(site, articles),
        jsonld=org,
        nav=nav,
    )
    for a in articles:
        if not a.get("written"):
            continue
        path = f"artikel/{a['slug']}/index.html"
        ld = {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": a["title"],
            "description": a["description"],
            "publisher": {"@type": "Organization", "name": site["name"]},
            "citation": [s["url"] for s in a["sources"] if s.get("url")],
        }
        files[path] = _page(
            site,
            path,
            title=a["title"],
            description=a["description"],
            body=_article(site, a),
            og_image=f"assets/og/{a['slug']}.png",
            og_type="article",
            jsonld=ld,
            nav=nav,
        )
    if not is_startup:
        files["tentang/index.html"] = _page(
            site, "tentang/index.html", title="Tentang", description=home_desc, body=_about(site), nav=nav
        )
    files["404.html"] = _page(
        site,
        "404.html",
        title="Halaman tidak ditemukan",
        description="Halaman yang Anda cari tidak ada.",
        body='<main id="isi"><div class="wrap"><h1>Halaman tidak ditemukan</h1>'
        '<p><a href="index.html">Kembali ke beranda</a></p></div></main>',
        nav=nav,
    )
    files["assets/style.css"] = _css(site["name"])
    files["favicon.svg"] = _favicon(site)
    public = [p for p in files if p.endswith(".html") and p != "404.html"]
    robots = "User-agent: *\nAllow: /\n"
    if site.get("base_url"):
        files["sitemap.xml"] = _sitemap(site["base_url"], sorted(public), site.get("built_on", ""))
        robots += f"Sitemap: {site['base_url'].rstrip('/')}/sitemap.xml\n"
        if not is_startup:
            files["feed.xml"] = _rss(site, articles)
    files["robots.txt"] = robots
    return {path: text.encode("utf-8") for path, text in files.items()}
