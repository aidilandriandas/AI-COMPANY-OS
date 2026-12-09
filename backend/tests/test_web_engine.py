"""Unit test mesin Website + Growth & Startup Builder (fungsi murni, tanpa DB)."""

from __future__ import annotations

import io
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from ai_engine.web import audit, builder, bundle, mvp, promo, startup, writer

WEBSITE = {
    "name": "Kebun Kota",
    "tagline": "Panduan berkebun praktis di lahan sempit perkotaan",
    "description": "Panduan berkebun urban untuk pemula di kota besar Indonesia, setiap fakta bersumber.",
    "topic": "berkebun urban",
    "language": "id",
    "base_url": "https://kebun.example.org",
    "kind": "website",
    "built_on": "2026-12-01",
    "articles": [
        {
            "title": "Menanam cabai di pot",
            "facts": [
                {
                    "claim": "Cabai membutuhkan sinar matahari langsung minimal enam jam setiap hari.",
                    "source_title": "Kementan",
                    "source_url": "https://www.pertanian.go.id/cabai",
                },
                {
                    "claim": "Pot berdiameter sekitar tiga puluh sentimeter cukup untuk satu tanaman cabai.",
                    "source_title": "Balitsa",
                    "source_url": "https://balitsa.litbang.pertanian.go.id/pot",
                },
            ],
        },
        {
            "title": "Kompos dari sampah dapur",
            "facts": [
                {
                    "claim": "Kompos dari sisa sayur umumnya matang dalam empat sampai delapan minggu.",
                    "source_title": "KLHK",
                    "source_url": "https://www.menlhk.go.id/kompos",
                }
            ],
        },
    ],
}

STARTUP = {
    "name": "AntriKu",
    "tagline": "Antrean klinik tanpa menunggu di ruang tunggu",
    "kind": "startup",
    "problem": (
        "Pasien klinik kecil menunggu berjam-jam di ruang tunggu tanpa tahu kapan giliran mereka dipanggil."
    ),
    "solution": "Nomor antrean digital yang bisa dipantau dari ponsel.",
    "audience": "Pasien klinik pratama",
    "differentiation": "Tanpa aplikasi, cukup tautan web.",
    "revenue_model": "Langganan bulanan per klinik.",
    "contact_email": "halo@antriku.example",
    "base_url": "",
    "features": [
        {"title": "Ambil nomor antrean", "description": "Pasien mendapat nomor tanpa datang lebih awal."},
        {"title": "Pantau giliran", "description": "Pasien tahu kapan harus datang."},
    ],
    "facts": [
        {
            "claim": "Survei contoh menyebut waktu tunggu rata-rata klinik lebih dari satu jam.",
            "source_title": "Laporan contoh",
            "source_url": "https://example.org/laporan",
        },
        {
            "claim": "Sebagian besar pasien memiliki ponsel pintar.",
            "source_title": "Statistik contoh",
            "source_url": "https://example.org/statistik",
        },
    ],
}


def _website():
    sources, claims = writer.research(WEBSITE, [])
    claims = writer.fact_check(sources, claims)
    plan = writer.plan_site(WEBSITE)
    articles = [
        writer.write_article(WEBSITE, WEBSITE["articles"][p["index"]], p, claims, sources)
        for p in plan["articles"]
    ]
    files = builder.build_site(WEBSITE, articles)
    return sources, claims, plan, articles, files


def test_research_assigns_claims_to_articles_and_fact_check_requires_traceable_source():
    brief = {**WEBSITE, "articles": [{"title": "A", "facts": [{"claim": "Klaim tanpa sumber."}]}]}
    sources, claims = writer.research(brief, [])
    assert claims[0]["article"] == 0
    checked = writer.fact_check(sources, claims)
    assert checked[0]["status"] == "unverified"


def test_article_is_built_only_from_verified_claims_and_cites_sources():
    _, claims, plan, articles, _ = _website()
    assert [a["slug"] for a in plan["articles"]] == ["menanam-cabai-di-pot", "kompos-dari-sampah-dapur"]
    first = articles[0]
    assert first["written"] and first["mock"]
    assert {s["source_key"] for s in first["sections"]} == {"S1", "S2"}
    assert all(s["url"].startswith("https://") for s in first["sources"])
    assert len(first["description"]) <= 155


def test_article_without_verified_facts_is_not_written():
    brief = {**WEBSITE, "articles": [{"title": "Kosong", "facts": [{"claim": "Tanpa sumber sama sekali."}]}]}
    sources, claims = writer.research(brief, [])
    claims = writer.fact_check(sources, claims)
    plan = writer.plan_site(brief)
    art = writer.write_article(brief, brief["articles"][0], plan["articles"][0], claims, sources)
    assert art["written"] is False
    assert "tidak mengarang" in art["reason"]


def test_build_site_produces_expected_pages_and_seo_files():
    _, _, _, _, files = _website()
    for path in [
        "index.html",
        "artikel/menanam-cabai-di-pot/index.html",
        "tentang/index.html",
        "404.html",
        "assets/style.css",
        "favicon.svg",
        "robots.txt",
        "sitemap.xml",
        "feed.xml",
    ]:
        assert path in files, path
    sitemap = files["sitemap.xml"].decode()
    assert "https://kebun.example.org/artikel/menanam-cabai-di-pot/" in sitemap
    assert "<lastmod>2026-12-01</lastmod>" in sitemap
    assert "Sitemap: https://kebun.example.org/sitemap.xml" in files["robots.txt"].decode()
    page = files["artikel/menanam-cabai-di-pot/index.html"].decode()
    assert 'href="#sumber-S1"' in page and 'id="sumber-S1"' in page
    assert "<script src=" not in page


def test_build_is_deterministic():
    *_, a = _website()
    *_, b = _website()
    assert bundle.tree_hash(a) == bundle.tree_hash(b)
    assert bundle.make_zip(a) == bundle.make_zip(b)


def test_site_html_escapes_brief_input():
    brief = {**WEBSITE, "name": "Kebun <script>alert(1)</script>"}
    files = builder.build_site(brief, [])
    html = files["index.html"].decode()
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_audit_of_generated_website_passes():
    _, claims, _, articles, files = _website()
    result = audit.evaluate(audit.audit_site(files, base_url=WEBSITE["base_url"]), claims, articles)
    assert not result["hard_fails"], result["hard_fails"]
    assert result["passed"], result
    assert result["scores"]["technical"] == 100.0


def test_audit_hard_fails_broken_link_external_script_and_secret():
    _, claims, _, articles, files = _website()
    bad = dict(files)
    bad["index.html"] = files["index.html"].replace(
        b"</main>",
        b'<a href="tidak-ada.html">x</a><script src="https://cdn.example.com/x.js"></script>'
        b"<p>sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA</p></main>",
    )
    result = audit.evaluate(audit.audit_site(bad, base_url=WEBSITE["base_url"]), claims, articles)
    joined = " ".join(result["hard_fails"])
    assert not result["passed"]
    assert "tidak-ada.html" in joined
    assert "cdn.example.com" in joined
    assert any("rahasia" in h.lower() or "secret" in h.lower() for h in result["hard_fails"])


def test_audit_hard_fails_unverified_important_claim():
    brief = {**WEBSITE}
    brief["articles"] = [
        *WEBSITE["articles"],
        {"title": "Mitos", "facts": [{"claim": "Klaim penting tanpa sumber."}]},
    ]
    sources, claims = writer.research(brief, [])
    claims = writer.fact_check(sources, claims)
    plan = writer.plan_site(brief)
    articles = [
        writer.write_article(brief, brief["articles"][p["index"]], p, claims, sources)
        for p in plan["articles"]
    ]
    files = builder.build_site(brief, articles)
    result = audit.evaluate(audit.audit_site(files, base_url=brief["base_url"]), claims, articles)
    assert not result["passed"]
    assert any("Klaim penting" in h for h in result["hard_fails"])


def test_promo_posts_respect_platform_limits_and_keep_url_placeholder():
    _, _, _, articles, _ = _website()
    meta = promo.build_metadata(WEBSITE, articles, platforms=["website", *promo.SOCIAL])
    assert promo.validate_metadata(meta) == []
    assert "{url}" in meta["x"]["caption"]
    assert promo.x_length(meta["x"]["caption"]) <= 280
    assert "{url}" not in meta["instagram_post"]["caption"]
    rendered = promo.render_caption(meta["linkedin"]["caption"], "https://kebun.netlify.app")
    assert "https://kebun.netlify.app" in rendered
    long_meta = dict(meta)
    long_meta["x"] = {**meta["x"], "caption": "a" * 300}
    assert promo.validate_metadata(long_meta)


def test_startup_docs_validation_and_landing_page():
    sources, claims = writer.research(STARTUP, [])
    claims = writer.fact_check(sources, claims)
    validation = startup.validate_idea(STARTUP, claims)
    assert validation["score"] == 100
    assert "heuristik" in validation["method"]
    weak = startup.validate_idea({**STARTUP, "revenue_model": "", "differentiation": ""}, [])
    assert weak["score"] < 70 and weak["verdict"] == "perlu validasi tambahan"
    spec = startup.prd(STARTUP)
    assert [s["id"] for s in spec["stories"]] == ["US-1", "US-2"]
    for doc in (
        startup.market_research(STARTUP, claims, sources),
        startup.validation_doc(STARTUP, validation),
        startup.business_plan(STARTUP, claims, sources),
        startup.prd_doc(STARTUP, spec),
        startup.pitch(STARTUP, claims, sources, validation),
    ):
        assert "MOCK" in doc and STARTUP["name"] in doc
    facts = startup.verified_facts(claims, sources)
    files = builder.build_site(STARTUP, [], facts=facts)
    assert "tentang/index.html" not in files
    landing = files["index.html"].decode()
    assert "Ambil nomor antrean" in landing and "mailto:halo@antriku.example" in landing
    result = audit.evaluate(audit.audit_site(files), claims, [], kind="startup")
    assert not result["hard_fails"], result["hard_fails"]


def test_mvp_generator_and_its_own_tests_run_with_node(tmp_path: Path):
    spec = startup.prd(STARTUP)
    files = mvp.build_mvp(STARTUP, spec)
    assert {"index.html", "app/store.js", "app/main.js", "app/features.js", "tests/store.test.mjs"} <= set(
        files
    )
    assert b"ambil-nomor-antrean" in files["app/features.js"]
    with pytest.raises(ValueError):
        mvp.build_mvp(STARTUP, {"stories": []})
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js tidak tersedia")
    for path, data in files.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    run = subprocess.run([node, "--test"], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr


def test_bundle_rejects_unsafe_paths_and_roundtrips():
    files = {"index.html": b"<html></html>", "a/b.txt": b"x"}
    data = bundle.make_zip(files)
    assert bundle.read_zip(data) == files
    for bad in ["../x", "/etc/passwd", "a\\b", "a//b", ""]:
        with pytest.raises(ValueError):
            bundle.safe_path(bad)
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../../evil.txt", b"x")
    with pytest.raises(ValueError):
        bundle.read_zip(evil.getvalue())
