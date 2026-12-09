# ruff: noqa: E501 — file template teks/HTML/CSS; memecah kalimat prosa mengurangi keterbacaan.
"""Dokumen Startup Builder: riset pasar, validasi ide, business plan (Lean Canvas), PRD, pitch (MOCK template).

Semua angka & fakta pasar berasal dari klaim terverifikasi brief Manager (dengan sumber). Skor validasi adalah
**heuristik dari kelengkapan & bukti brief**, bukan hasil riset pasar sungguhan — ditulis jelas di dokumen.
"""

from __future__ import annotations

from typing import Any

DOC_WRITER = "mock-startup-docs-v1"
MAX_FEATURES = 8

_MOCK_NOTE = (
    "> Disusun oleh penulis **MOCK** (template, tanpa LLM) dari brief Manager dan klaim yang lolos cek fakta. "
    "Periksa sebelum dipakai untuk keputusan."
)


def _facts(claims: list[dict[str, Any]], sources: list[dict[str, Any]]) -> list[dict[str, str]]:
    by_key = {s["key"]: s for s in sources}
    out = []
    for c in claims:
        if c.get("status") != "verified":
            continue
        src = by_key.get(c.get("source_key", ""), {})
        out.append(
            {"key": c["key"], "text": c["text"], "source": src.get("title", ""), "url": src.get("url", "")}
        )
    return out


def verified_facts(claims: list[dict[str, Any]], sources: list[dict[str, Any]]) -> list[dict[str, str]]:
    return _facts(claims, sources)


def market_research(
    brief: dict[str, Any], claims: list[dict[str, Any]], sources: list[dict[str, Any]]
) -> str:
    facts = _facts(claims, sources)
    unverified = [c for c in claims if c.get("status") != "verified"]
    fact_lines = (
        "\n".join(f"- {f['text']} — [{f['source']}]({f['url']})" for f in facts)
        or "- (belum ada fakta terverifikasi)"
    )
    gaps = "\n".join(f"- {c['text']} — {c.get('reason', '')}" for c in unverified) or "- Tidak ada."
    return f"""# Riset pasar — {brief["name"]}

{_MOCK_NOTE}

## Masalah
{brief["problem"]}

## Target pengguna
{brief["audience"]}

## Fakta pasar terverifikasi
{fact_lines}

## Klaim yang belum bisa dipakai (tanpa sumber yang dapat ditelusuri)
{gaps}

## Pertanyaan riset berikutnya
- Seberapa sering {brief["audience"].lower()} mengalami masalah ini, dan berapa yang sudah mereka bayar untuk solusinya?
- Siapa alternatif/kompetitor yang dipakai sekarang?
- Kanal mana yang paling murah untuk menjangkau mereka?
"""


VALIDATION_CRITERIA = [
    ("problem", "Masalah dirumuskan jelas", 20),
    ("audience", "Target pengguna spesifik", 15),
    ("evidence", "Bukti pasar bersumber (≥ 2 fakta)", 25),
    ("solution_fit", "Fitur menjawab masalah", 15),
    ("differentiation", "Pembeda dari alternatif", 10),
    ("monetization", "Model pendapatan", 15),
]


def validate_idea(brief: dict[str, Any], claims: list[dict[str, Any]]) -> dict[str, Any]:
    verified = [c for c in claims if c.get("status") == "verified"]
    feats = brief.get("features") or []
    checks = {
        "problem": len(brief.get("problem", "").split()) >= 8,
        "audience": len(brief.get("audience", "").split()) >= 2,
        "evidence": len(verified) >= 2,
        "solution_fit": len(feats) >= 2 and bool(brief.get("solution")),
        "differentiation": bool(brief.get("differentiation")),
        "monetization": bool(brief.get("revenue_model")),
    }
    items = []
    score = 0
    for key, label, weight in VALIDATION_CRITERIA:
        ok = checks[key]
        score += weight if ok else 0
        items.append({"key": key, "label": label, "weight": weight, "passed": ok})
    verdict = "lanjut ke MVP" if score >= 70 else "perlu validasi tambahan"
    return {
        "score": score,
        "verdict": verdict,
        "items": items,
        "verified_facts": len(verified),
        "method": "heuristik kelengkapan & bukti brief (bukan riset pasar sungguhan)",
    }


def validation_doc(brief: dict[str, Any], result: dict[str, Any]) -> str:
    rows = "\n".join(
        f"| {i['label']} | {i['weight']} | {'✅' if i['passed'] else '❌'} |" for i in result["items"]
    )
    return f"""# Validasi ide — {brief["name"]}

{_MOCK_NOTE}

Skor: **{result["score"]}/100** → **{result["verdict"]}**.
Metode: {result["method"]}.

| Kriteria | Bobot | Hasil |
|---|---|---|
{rows}
"""


def business_plan(brief: dict[str, Any], claims: list[dict[str, Any]], sources: list[dict[str, Any]]) -> str:
    facts = _facts(claims, sources)
    feats = "\n".join(f"- {f['title']}" for f in brief.get("features", [])[:MAX_FEATURES])
    evidence = "\n".join(f"- {f['text']} ([sumber]({f['url']}))" for f in facts[:4]) or "- (belum ada)"
    return f"""# Business plan (Lean Canvas) — {brief["name"]}

{_MOCK_NOTE}

| Blok | Isi |
|---|---|
| Masalah | {brief["problem"]} |
| Segmen pelanggan | {brief["audience"]} |
| Proposisi nilai unik | {brief.get("tagline", "")} |
| Solusi | {brief.get("solution", "")} |
| Pembeda | {brief.get("differentiation") or "Belum diisi"} |
| Model pendapatan | {brief.get("revenue_model") or "Belum diisi"} |
| Kanal | Landing page + promosi media sosial (setelah approval Manager) |
| Metrik kunci | Pendaftar per minggu, konversi kunjungan → kontak, retensi pengguna MVP |
| Struktur biaya | Hosting statis (gratis/rendah), waktu tim, biaya provider AI (dicatat mulai Phase 10) |

## Fitur MVP
{feats}

## Bukti pasar
{evidence}
"""


def prd(brief: dict[str, Any]) -> dict[str, Any]:
    stories = []
    for i, f in enumerate(brief.get("features", [])[:MAX_FEATURES], start=1):
        stories.append(
            {
                "id": f"US-{i}",
                "feature": f["title"],
                "story": f"Sebagai {brief['audience'].lower()}, saya ingin {f['title'].lower()} agar {f['description'].rstrip('.').lower()}.",
                "acceptance": [
                    f"Pengguna dapat membuka layar '{f['title']}' dari navigasi.",
                    "Pengguna dapat menambah, melihat, dan menghapus entri; data tetap ada setelah halaman dimuat ulang.",
                    "Input kosong ditolak dengan pesan yang jelas.",
                ],
            }
        )
    return {"stories": stories}


def prd_doc(brief: dict[str, Any], spec: dict[str, Any]) -> str:
    lines = []
    for s in spec["stories"]:
        acc = "\n".join(f"  - [ ] {a}" for a in s["acceptance"])
        lines.append(f"### {s['id']} — {s['feature']}\n{s['story']}\n\nKriteria penerimaan:\n{acc}")
    body = "\n\n".join(lines)
    return f"""# PRD — {brief["name"]}

{_MOCK_NOTE}

## Tujuan
{brief.get("solution", "")}

## Ruang lingkup MVP
Prototipe web statis (tanpa server, data di penyimpanan lokal browser) untuk menguji alur inti bersama calon pengguna.

## Di luar ruang lingkup
Akun pengguna, pembayaran, server/database, dan integrasi pihak ketiga — butuh keputusan & approval Manager.

## User stories
{body}

## Metrik keberhasilan
- ≥ 5 calon pengguna mencoba prototipe dan memberi masukan.
- Waktu menyelesaikan alur inti < 2 menit.
"""


def pitch(
    brief: dict[str, Any],
    claims: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    validation: dict[str, Any],
) -> str:
    facts = _facts(claims, sources)
    fact = (
        f"{facts[0]['text']} ([sumber]({facts[0]['url']}))"
        if facts
        else "(belum ada fakta pasar terverifikasi)"
    )
    feats = ", ".join(f["title"] for f in brief.get("features", [])[:4])
    return f"""# Pitch — {brief["name"]}

{_MOCK_NOTE}

1. **{brief["name"]}** — {brief.get("tagline", "")}
2. **Masalah** — {brief["problem"]}
3. **Bukti** — {fact}
4. **Solusi** — {brief.get("solution", "")}
5. **Produk (MVP)** — {feats}
6. **Model bisnis** — {brief.get("revenue_model") or "Belum ditentukan"}
7. **Validasi** — skor {validation["score"]}/100 ({validation["verdict"]}; {validation["method"]})
8. **Ajakan** — coba prototipe & hubungi {brief.get("contact_email", "tim")}.
"""
