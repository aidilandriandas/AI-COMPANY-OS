# Website & Startup Studio (Phase 9)

Dua misi baru dikerjakan AI Employee lewat runtime Phase 6 dan direview lewat Approval Center Phase 8:

- **Website + Growth** — situs statis orisinal, artikel bersumber, sitemap/robots/RSS, gambar OG, posting promosi.
- **Startup Builder** — riset pasar, validasi ide, business plan, PRD, kode MVP di repository git + test otomatis,
  landing page, pitch.

Deploy situs publik dan posting media sosial adalah tindakan **R3**: tidak pernah terjadi sebelum Manager
menyetujui paket review. Approval terikat ID versi + **SHA-256 bundle situs** (`site.zip`) + hash teks promosi per
platform — mengubah satu byte situs setelah approval membuat approval tidak berlaku.

| Studio: pratinjau situs | Approval Center: paket review situs |
|---|---|
| ![Pratinjau website](images/phase9-website-preview.png) | ![Approval situs](images/phase9-approval-site.png) |
| **Startup: kode MVP + test** | **Publishing Center: kanal per jenis** |
| ![MVP](images/phase9-startup-mvp.png) | ![Kanal](images/phase9-publishing-channels.png) |
| **Form website** | **QA situs** |
| ![Form](images/phase9-create.png) | ![QA](images/phase9-website-qa.png) |

## Alur

```
Mission Center: misi dari template "Website + Growth" / "Startup Builder" → rencana AI CEO → approve (tim direkrut)
        │
Website & Startup Studio (/studio): isi brief (artikel + fakta bersumber / masalah-solusi-fitur + fakta pasar)
        │
Website : riset → cek fakta → rencana situs & SEO → tulis artikel → build situs → QA → posting promosi
Startup : riset pasar → cek fakta → validasi → business plan → PRD → kode MVP (git + node --test) → landing → test → pitch
        │
QA lulus (≥ 85, tanpa hard-fail) ─▶ Review Package di Approval Center (pratinjau situs, halaman, dokumen, MVP,
                                    fakta, QA, aset, teks promosi per platform, rencana deploy & posting)
        │  Setujui (checklist web) — terikat SHA-256 site.zip + hash teks promosi
        ▼
Publishing Center: job "Website (deploy)" ─▶ MOCK | Netlify API resmi | manual (unduh ZIP → deploy sendiri → isi URL)
                   job promosi X / LinkedIn / Facebook Page / Instagram ─▶ MOCK | manual
                   `{url}` di teks promosi diganti URL situs yang sudah online tepat saat posting
```

**Urutan deploy → promosi**: posting yang memuat `{url}` menunggu job deploy selesai (dijadwal ulang tiap 5 menit) dan
langsung dilepas begitu deploy tercatat. Bila tidak ada URL yang online (deploy MOCK tidak menghasilkan URL), posting
**diblokir** — sistem tidak pernah memposting tautan palsu.

## Apa yang benar-benar dibuat

| Keluaran | Isi | Status |
|---|---|---|
| Situs statis | HTML semantik + CSS, tanpa JavaScript pihak ketiga, beranda/artikel/tentang/404, favicon | Nyata |
| SEO | `<title>`, meta description, canonical, Open Graph, JSON-LD (di-escape), `sitemap.xml`, `robots.txt`, RSS | Nyata (URL absolut hanya bila "Alamat situs" diisi) |
| Gambar OG | PNG 1200×630 dibuat Pillow (orisinal, tanpa aset luar) | Nyata |
| Artikel | Disusun **hanya** dari fakta yang punya URL sumber; artikel tanpa fakta bersumber tidak ditulis (alasan ditampilkan) | **MOCK** (template, tanpa LLM) |
| Dokumen startup | Riset pasar, validasi, business plan, PRD (user story + kriteria terima), pitch — Markdown | **MOCK** (template) |
| Skor validasi | Heuristik berbobot dari kelengkapan brief + fakta bersumber, diberi label "heuristik" | Heuristik, bukan riset pasar |
| Kode MVP | Aplikasi web vanilla JS (`app/store.js`, `main.js`, `features.js`) + `tests/store.test.mjs`; di-commit ke repository git lokal (branch `main`) | Nyata (kode template); test dijalankan `node --test` bila Node.js ada |
| Landing page | Situs statis dari brief startup (masalah, solusi, fitur, kontak opsional) | Nyata |
| Teks promosi | Per platform, batas karakter dihormati (X 280, dll.) | **MOCK** (template) |
| Laporan trafik | Riwayat deploy & posting nyata dari database | Analitik **belum terhubung** — angka kunjungan tidak dikarang |

File per versi: `storage/websites|startups/<misi>/<proyek>/v<N>/` — `site/`, `site.zip` (ZIP deterministik: urutan
& timestamp tetap, manifest SHA-256 per file + tree hash), `documents/`, `mvp/` (repository git), `mvp.zip`.
Catatan Brain: `01-missions/<misi>/websites|startups/<proyek>.md`.

## QA situs

Bobot: akurasi fakta 25, konten 20, SEO 20, teknis 20, aksesibilitas 15. Lulus ≥ 85 tanpa hard-fail. Hard-fail:
klaim penting tanpa sumber, tidak ada artikel yang bisa ditulis (website), tautan internal rusak, aset yang dirujuk
hilang, halaman wajib hilang (beranda, 404, robots), rahasia/API key di file, skrip pihak ketiga. Gagal QA → status
"QC gagal", tidak masuk antrean review.

## Deploy

| Mode | Cara kerja | Kebutuhan |
|---|---|---|
| MOCK | Bukti JSON di `storage/published-mock/`, **tidak ada URL** — situs tidak online di mana pun | — |
| Netlify (API resmi) | `POST /sites` (sekali; nama unik), `POST /sites/{id}/deploys` dengan ZIP yang disetujui, polling sampai `ready`; deploy berikutnya memakai situs yang sama | `NETLIFY_AUTH_TOKEN` (Personal Access Token) di `.env` **backend** |
| Manual | Publishing Center → "Paket" → unduh ZIP persis yang disetujui → deploy di hosting pilihan (mis. Netlify Drop) → tempel URL → "Tandai terpublikasi" (URL wajib) | — |

Menghubungkan Netlify: isi `NETLIFY_AUTH_TOKEN`, restart backend, buka Publishing Center → kanal "Website (deploy)" →
**Hubungkan Netlify (API resmi)** — backend memverifikasi token lewat `GET /user`. Token tidak pernah dikirim ke
browser dan tidak pernah disimpan di variabel `VITE_`. Tombol nonaktif bila token kosong.

Media sosial (X, LinkedIn, Facebook Page, Instagram) saat ini **MOCK atau manual**: integrasi API resmi masing-masing
butuh aplikasi developer + review platform. Tidak ada otomasi browser.

## Keamanan pratinjau

- Pratinjau dilayani di `/api/v1/sites/{version_id}/{tanda-tangan}/{path}` — HMAC berumur pendek di path (agar
  tautan relatif situs tetap jalan), token sesi tidak pernah masuk URL.
- Header `Content-Security-Policy: sandbox; default-src 'none'; img-src 'self' data:; style-src 'self'; …` dan
  iframe `sandbox=""` — HTML situs tidak bisa menjalankan skrip atau membaca sesi dashboard.
- Path divalidasi (`safe_path`), file dibaca dari bundle terverifikasi.

## Batasan yang jujur

- Penulis artikel, dokumen startup, generator MVP, dan copywriter promosi masih **MOCK** (template, tanpa LLM).
- Riset web nyata belum ada — fakta berasal dari brief Manager (dengan URL sumber) dan Brain.
- Netlify diuji dengan transport tiruan (protokol API), belum dengan akun sungguhan.
- Analitik trafik (Plausible/GA/Search Console) belum terhubung — dijadwalkan Phase 10.
- Checklist approval untuk situs masih bawaan kode (belum bisa diedit dari Settings seperti checklist video).
