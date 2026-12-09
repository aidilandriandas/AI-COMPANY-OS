# ruff: noqa: E501 — file template teks/HTML/CSS; memecah kalimat prosa mengurangi keterbacaan.
"""Generator kode MVP Startup Builder: prototipe web statis (HTML + JS murni, tanpa dependensi, tanpa server).

Setiap fitur dari PRD menjadi satu layar dengan daftar entri (tambah / lihat / hapus) yang disimpan di
`localStorage`. Logika inti ada di `app/store.js` (modul murni, bisa dites dengan Node) dan ada test otomatis
`tests/store.test.mjs` yang dijalankan tahap QA dengan `node --test` bila Node tersedia.
"""

from __future__ import annotations

import html
import json
from typing import Any

MVP_GENERATOR = "aicos-mvp-static-v1"

_STORE_JS = """// Logika data MVP — modul murni (tanpa DOM) agar bisa dites dengan Node.
export function createStore(storage, namespace) {
  const key = (feature) => `${namespace}:${feature}`;
  const read = (feature) => {
    try {
      const raw = storage.getItem(key(feature));
      const items = raw ? JSON.parse(raw) : [];
      return Array.isArray(items) ? items : [];
    } catch {
      return [];
    }
  };
  const write = (feature, items) => storage.setItem(key(feature), JSON.stringify(items));
  return {
    list: read,
    add(feature, text) {
      const value = String(text ?? "").trim();
      if (!value) throw new Error("Isi tidak boleh kosong.");
      if (value.length > 500) throw new Error("Maksimal 500 karakter.");
      const items = read(feature);
      const id = items.reduce((max, it) => Math.max(max, it.id), 0) + 1;
      items.push({ id, text: value });
      write(feature, items);
      return id;
    },
    remove(feature, id) {
      write(feature, read(feature).filter((it) => it.id !== id));
    },
  };
}

export function memoryStorage() {
  const data = new Map();
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
  };
}
"""

_MAIN_JS = """import { createStore } from "./store.js";
import { FEATURES, NAMESPACE } from "./features.js";

const store = createStore(window.localStorage, NAMESPACE);
const nav = document.getElementById("nav");
const view = document.getElementById("view");

function el(tag, attrs = {}, text = "") {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text) node.textContent = text;
  return node;
}

function render(slug) {
  const feature = FEATURES.find((f) => f.slug === slug) || FEATURES[0];
  for (const a of nav.querySelectorAll("a")) {
    if (a.dataset.slug === feature.slug) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  view.replaceChildren();
  view.append(el("h2", {}, feature.title), el("p", { class: "muted" }, feature.description));
  const form = el("form", { "aria-label": `Tambah entri ${feature.title}` });
  const input = el("input", { name: "text", "aria-label": "Isi entri", maxlength: "500" });
  const error = el("p", { class: "error", role: "alert" });
  form.append(input, el("button", { type: "submit" }, "Tambah"), error);
  const list = el("ul", { class: "items" });
  const refresh = () => {
    list.replaceChildren();
    const items = store.list(feature.slug);
    if (!items.length) list.append(el("li", { class: "muted" }, "Belum ada entri."));
    for (const item of items) {
      const li = el("li", {}, item.text);
      const del = el("button", { type: "button", "aria-label": `Hapus ${item.text}` }, "Hapus");
      del.addEventListener("click", () => { store.remove(feature.slug, item.id); refresh(); });
      li.append(" ", del);
      list.append(li);
    }
  };
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    try {
      store.add(feature.slug, input.value);
      input.value = "";
      error.textContent = "";
      refresh();
    } catch (err) {
      error.textContent = err.message;
    }
  });
  view.append(form, list);
  refresh();
}

for (const f of FEATURES) {
  const a = el("a", { href: `#${f.slug}`, "data-slug": f.slug }, f.title);
  nav.append(a);
}
window.addEventListener("hashchange", () => render(location.hash.slice(1)));
render(location.hash.slice(1));
"""

_TEST_JS = """import { test } from "node:test";
import assert from "node:assert/strict";
import { createStore, memoryStorage } from "../app/store.js";
import { FEATURES } from "../app/features.js";

test("setiap fitur bisa tambah, lihat, hapus entri", () => {
  const store = createStore(memoryStorage(), "test");
  for (const f of FEATURES) {
    const id = store.add(f.slug, "  contoh  ");
    assert.deepEqual(store.list(f.slug), [{ id, text: "contoh" }]);
    store.remove(f.slug, id);
    assert.deepEqual(store.list(f.slug), []);
  }
});

test("input kosong dan terlalu panjang ditolak", () => {
  const store = createStore(memoryStorage(), "test");
  assert.throws(() => store.add("x", "   "), /kosong/);
  assert.throws(() => store.add("x", "a".repeat(501)), /500/);
});

test("data rusak di storage tidak membuat aplikasi crash", () => {
  const storage = memoryStorage();
  storage.setItem("test:x", "{bukan json");
  assert.deepEqual(createStore(storage, "test").list("x"), []);
});
"""

_CSS = """*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;color:#1f2937;background:#f8fafc}
header{background:#111827;color:#fff;padding:1rem 1.5rem}header p{margin:.25rem 0 0;color:#cbd5e1}
.badge{display:inline-block;font-size:.75rem;background:#f59e0b;color:#111827;border-radius:4px;padding:0 .4rem}
nav{display:flex;flex-wrap:wrap;gap:.5rem;padding:.75rem 1.5rem;background:#e5e7eb}
nav a{color:#111827;text-decoration:none;padding:.25rem .6rem;border-radius:6px}
nav a[aria-current=page]{background:#111827;color:#fff}
main{max-width:720px;margin:0 auto;padding:1.5rem}form{display:flex;gap:.5rem;flex-wrap:wrap}
input{flex:1;min-width:200px;padding:.5rem;border:1px solid #9ca3af;border-radius:6px}
button{padding:.5rem .9rem;border:0;border-radius:6px;background:#2563eb;color:#fff;cursor:pointer}
.items{padding-left:1.2rem}.items li{margin:.4rem 0}.items button{background:#dc2626;padding:.15rem .5rem}
.muted{color:#6b7280}.error{color:#b91c1c;width:100%;margin:.25rem 0 0;min-height:1.2em}
"""


def _slug(text: str, used: set[str]) -> str:
    from ai_engine.web.writer import slugify

    base = slugify(text, limit=40) or "fitur"
    slug, n = base, 2
    while slug in used:
        slug, n = f"{base}-{n}", n + 1
    used.add(slug)
    return slug


def build_mvp(brief: dict[str, Any], spec: dict[str, Any]) -> dict[str, bytes]:
    """File repo MVP (path → bytes). Fitur diambil dari user stories PRD."""
    used: set[str] = set()
    features = [
        {"slug": _slug(s["feature"], used), "title": s["feature"], "description": s["story"], "id": s["id"]}
        for s in spec["stories"]
    ]
    if not features:
        raise ValueError("PRD tidak punya user story — MVP tidak bisa dibuat.")
    namespace = _slug(brief["name"], set()) or "mvp"
    name = html.escape(brief["name"])
    tagline = html.escape(brief.get("tagline", ""))
    index = f"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} — Prototipe MVP</title>
<link rel="stylesheet" href="app/style.css">
</head>
<body>
<header><h1>{name} <span class="badge">PROTOTIPE</span></h1><p>{tagline}</p></header>
<nav id="nav" aria-label="Fitur"></nav>
<main id="view" tabindex="-1"></main>
<script type="module" src="app/main.js"></script>
</body>
</html>
"""
    features_js = (
        "// Dibuat dari PRD. Jangan edit manual — produksi ulang lewat AI Company OS.\n"
        f"export const NAMESPACE = {json.dumps(namespace)};\n"
        f"export const FEATURES = {json.dumps(features, ensure_ascii=False, indent=2)};\n"
    )
    stories = "\n".join(f"- **{f['id']} {f['title']}** — `#{f['slug']}`" for f in features)
    readme = f"""# {brief["name"]} — Prototipe MVP

{brief.get("tagline", "")}

Dibuat otomatis oleh AI Company OS (`{MVP_GENERATOR}`, generator template **MOCK** — bukan kode yang ditulis LLM).
Prototipe statis: HTML + JavaScript murni, tanpa dependensi, tanpa server; data tersimpan di `localStorage`
browser pengguna (tidak dikirim ke mana pun).

## Menjalankan

```bash
python -m http.server 8080
```

Buka http://localhost:8080 (modul ES butuh server HTTP, bukan `file://`).

## Test

```bash
node --test
```

## Fitur (dari PRD)
{stories}

## Batasan
Tanpa akun, server, atau pembayaran — sengaja, untuk menguji alur inti dengan calon pengguna dulu.
"""
    files = {
        "index.html": index,
        "app/style.css": _CSS,
        "app/store.js": _STORE_JS,
        "app/features.js": features_js,
        "app/main.js": _MAIN_JS,
        "tests/store.test.mjs": _TEST_JS,
        "package.json": json.dumps(
            {"name": namespace, "private": True, "type": "module", "scripts": {"test": "node --test"}},
            indent=2,
        )
        + "\n",
        "README.md": readme,
        ".gitignore": "node_modules/\n",
    }
    return {k: v.encode() for k, v in files.items()}
