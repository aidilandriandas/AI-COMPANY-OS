# Testing

## Menjalankan semua tes

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\run-tests.ps1
```

Linux:

```bash
make test
```

Syarat: `docker compose up -d` (tes integrasi), `git` terpasang (tes Brain), dan FFmpeg (tes produksi nyata; di-skip dengan pesan jelas bila tidak ada). E2E butuh backend **dan worker** (`make worker` /
`scripts\windows\start-worker.ps1`, atau `ORCHESTRATOR_QUEUE=thread`) berjalan dan akun Manager di
`AICOS_E2E_USER` / `AICOS_E2E_PASSWORD`; tanpa itu tes E2E di-skip dengan pesan jelas.

Tes backend memakai database **terpisah** `ai_company_os_test` yang dibuat ulang setiap kali pytest berjalan,
sehingga data development tidak tersentuh.

## Jenis tes

| Jenis | Perintah | Lokasi | Isi |
|---|---|---|---|
| Lint Python | `uv run ruff check .` | — | ruff (E, F, I, B, UP) |
| Unit & API backend | `uv run pytest` | `backend/tests/` | Konfigurasi terkunci, health check, timeout, dashboard, CORS, Brain vault, provider mock, sensor rahasia di log, rahasia di frontend |
| Auth | `uv run pytest backend/tests/test_auth.py` | | Argon2, kebijakan password, login sukses/gagal, pesan seragam, lockout, user nonaktif, token palsu/kedaluwarsa/`alg=none`, logout seketika, rotasi refresh, deteksi reuse, hash token, sesi, ganti password |
| RBAC & audit | `uv run pytest backend/tests/test_rbac.py` | | Katalog = database, operator/viewer ditolak, 403 tercatat, kelola user, Manager terakhir dilindungi, filter & paginasi audit, audit append-only (UPDATE/DELETE/TRUNCATE ditolak) |
| Brain unit | `uv run pytest backend/tests/test_brain_core.py` | | Validasi path (traversal, symlink, nama Windows), frontmatter, wikilink & resolusi Obsidian, secret scanner (deteksi + tidak salah tangkap placeholder), embedding mock, chunking, Git vault |
| Brain end-to-end | `uv run pytest backend/tests/test_brain_api.py` | | Tulis → versi Git → indeks → cari → audit; konflik `base_hash`; rahasia ditolak; sinkronisasi Obsidian (tambah/ubah/hapus); edit Obsidian tidak ditimpa; file berisi rahasia dikeluarkan; riwayat, restore, hapus; ganti model & dimensi embedding → re-index; aturan agent (aturan/policy/playbook/locked/_inbox); konten web `unverified`; Context Builder (urutan, budget, data tak terverifikasi, rahasia); indeks dibangun ulang dari vault |
| Misi & Policy | `uv run pytest backend/tests/test_missions_policy.py` | | Template, buat misi + catatan Brain, slug unik, rahasia ditolak, lifecycle & transisi tidak sah, KPI, RBAC operator/viewer; policy bawaan/global/misi, R3/R5 tak bisa `auto` (API, CHECK database, evaluasi saat data dimanipulasi), simulasi tidak mencatat, agent/sistem tidak bisa approve atau mengubah policy, keputusan Manager (R3 hanya lewat Approval Center), misi dijeda hanya R0; Kill Switch global menghentikan R2–R5 + membatalkan antrean, approve ditolak saat aktif, aturan kendali (agent/sistem/`.env`), Kill Switch per misi; settings (izin per kunci, kunci terkunci ditolak, validasi, reset); dashboard dengan angka nyata & per misi |
| Company (Phase 5) | `uv run pytest backend/tests/test_company.py` | | Data template/workflow konsisten (tool & peran dikenal, review R3 sebelum publish), planner MOCK berlabel, Executive Layer saat start, eksekutif tak bisa dinonaktifkan, CRUD/duplikat template + perlindungan bawaan, tool tak dikenal & rahasia ditolak, ekspor/impor YAML/JSON (template agent & misi, data rusak ditolak), viewer hanya baca, generate → edit → approve (rekrut, tugas, catatan Brain, misi berjalan, antrean keputusan), rencana ulang hanya menambah, reject → draft, misi dijeda/arsip ditolak, agent tidak bisa approve/merekrut/menonaktifkan, risiko tugas > batas employee ditolak, employee misi lain ditolak, nonaktif melepas tugas, AI Office per misi & `OFFICE_ENABLED=false` |
| Orkestrasi (Phase 6) | `uv run pytest backend/tests/test_orchestration.py` | | Validasi langkah, chat MOCK, klasifikasi pesan berisiko, resume graph dari checkpoint tanpa mengulang langkah, run end-to-end (catatan Brain, handoff, tugas berikutnya), ganti provider di tengah tugas + Decision Log, retry habis → `failed` → Manager Retry, pause di tengah langkah, misi dijeda menghentikan run, alur approval R3, Talk to Employee, aturan Workflow Studio, WebSocket (4401/4403), event & status antrean, pemulihan run macet, employee nonaktif menjeda run |
| Content Factory (Phase 7) | `uv run pytest backend/tests/test_content.py` | | Cek fakta (hanya klaim bersumber), naskah tidak mengarang fakta, durasi 30–60 dtk, hook menyebut jumlah fakta yang tampil, subtitle sesuai narasi & waktu audio, metadata per platform + hash stabil, bobot & hard-fail QC, tanda tangan media per file + kedaluwarsa, resolusi TTS jujur (MOCK berlabel, eSpeak di folder Windows), judul visual muat/elipsis; **produksi nyata** (FFmpeg) → `ready_for_review`, Range `206`, unduhan, catatan Brain; fakta tanpa sumber → `qc_failed` + produksi ulang v2 + `409`; aturan & izin; FFmpeg hilang → gagal permanen lalu Retry; path traversal; arsip misi membatalkan produksi |
| Approval & Publishing (Phase 8) | `uv run pytest backend/tests/test_publishing.py` | | Enkripsi token, adapter MOCK idempoten & berlabel, protokol YouTube (OAuth PKCE, resumable upload, refresh 401, kuota = sementara) lewat simulasi HTTP, slot jadwal (jendela & batas harian); **produksi nyata → Approval Center → upload MOCK**; RBAC & checklist wajib; file/metadata berubah → approval tidak valid; Kill Switch & `PUBLISHING_ENABLED` menahan upload; kedaluwarsa; revisi (versi baru); tolak → Brain; edit metadata; Manual Publishing; batal/retry/gagal sementara; OAuth connect; validasi kanal; arsip misi membatalkan job; notifikasi; backfill konten Phase 7 |
| Website & Startup (Phase 9) | `uv run pytest backend/tests/test_web_engine.py backend/tests/test_projects.py` | | Fungsi murni: artikel hanya dari fakta bersumber, build situs + SEO (sitemap/robots/RSS/canonical hanya dengan base URL), JSON-LD di-escape, audit & hard-fail, ZIP deterministik + manifest, path aman, metadata promo & batas X 280, validasi/PRD/MVP; **produksi website nyata** → pratinjau bertanda tangan + CSP sandbox + tanda tangan palsu ditolak; deploy MOCK → promosi diblokir; deploy manual (URL wajib) → posting MOCK memakai URL + dilepas tanpa jeda; bundle diubah → review tidak valid; fakta tanpa sumber → QA gagal; validasi & izin; startup → dokumen, MVP di git, `node --test`, revisi v2; protokol Netlify (buat situs, 422 → nama baru, deploy ZIP, polling, situs 404 dibuat ulang) & Netlify lewat approval memakai situs yang sama; daftar platform |
| Phase 10 | `uv run pytest backend/tests/test_finance.py backend/tests/test_analytics.py backend/tests/test_brain_explorer.py backend/tests/test_office_v3.py backend/tests/test_system_ops.py backend/tests/test_providers.py` | | Buku besar biaya & Budget Engine (batas global/misi/karyawan, MOCK gratis); analitik dari data nyata + laporan ke Brain; Graph/Ask/Agent Mind/Inbox/Pin-Lock-Arsip/Timeline/Export/Brain Keeper; rapat (batas, Kill Switch, giliran dilewati saat budget habis, keputusan berisiko → Approval Center, notulen di Brain), standup, layout editor (validasi, konflik versi), replay; storage/kuota/temp, retensi butuh konfirmasi & tidak menyentuh versi final, backup (isi arsip, unduh, rotasi), housekeeping sekali per periode, status integrasi jujur, SPA satu origin; adapter Anthropic, Gemini & Ollama lewat transport tiruan (teks, token, biaya, header key, fallback, effort, pemetaan error permanen/sementara, refusal/jawaban diblokir tetap ditagih, token thinking Gemini dihitung output, model tanpa harga ditolak), runtime: error sementara → retry, refusal → gagal permanen, biaya tercatat |
| Kebersihan repo | `uv run pytest backend/tests/test_repo_hygiene.py` | | Kode sumber tidak ikut ter-ignore oleh `.gitignore` |
| Integrasi | `uv run pytest -m integration` | `backend/tests/test_integration_infra.py` | PostgreSQL nyata (query, transaksi, pgvector), Redis nyata (set/get/TTL), health endpoint end-to-end. **Di-skip dengan pesan jelas** bila Docker tidak berjalan. |
| Typecheck frontend | `npm run typecheck` | `apps/web` | TypeScript strict |
| Unit frontend | `npm test` | `apps/web/src/**/*.test.tsx` | Vitest + Testing Library. Phase 5: AI Office menggambar lantai dari data, klik avatar membuka panel (Escape menutup), List View, Kill Switch kantor wajib alasan + konfirmasi, viewer tanpa tombol kelola, eksekutif tanpa tombol nonaktifkan, Mission Builder MOCK → approve. Mission Center: Mission Switcher memfilter dashboard, buat misi dari template (placeholder wajib diganti), tombol status sesuai backend, R3/R5 tanpa opsi Otomatis, operator hanya melihat, banner Kill Switch, R3 tidak bisa di-approve di antrean. Brain Explorer: operator hanya baca, wikilink & backlink, HTML mentah tidak dirender, edit wajib diff dulu + `base_hash`, rahasia memblokir simpan, konflik → salinan konflik, sorotan pencarian tanpa HTML, catatan berisi rahasia disembunyikan. Phase 9: Studio (alat berlabel MOCK, status Netlify, pratinjau iframe `sandbox` dengan URL bertanda tangan tanpa token, artikel tanpa sumber, promosi `{url}`, laporan trafik jujur, dokumen & MVP startup, form website mengirim fakta bersumber + platform, viewer tanpa tombol kelola), menu Phase 9 aktif. Phase 8: antrean review & navigasi batch, tombol Setujui terkunci sampai checklist lengkap, body approve, tolak wajib alasan, revisi pindah ke review berikutnya, edit metadata, viewer tanpa tombol keputusan, Kill Switch memblokir, Publishing Center (status, job MOCK berlabel, paket manual + tandai terpublikasi, OAuth nonaktif tanpa konfigurasi, hasil OAuth dari URL), lonceng notifikasi. Sebelumnya: redirect ke login, login sukses/gagal, token tidak di localStorage, refresh otomatis saat 401, menu & halaman sesuai permission, logout, backend mati, buat user, audit log |
| E2E | `npm run test:e2e` | `apps/web/e2e/` | Playwright + backend nyata + worker: Phase 10: rapat 2 eksekutif (MOCK) dijalankan worker sampai Selesai + notulen, standup, replay, Finance mencatat biaya, Analytics membuat laporan, Monitoring membuat backup nyata, Integrations menampilkan koneksi & tools; Phase 9: hubungkan X MOCK → misi Website + Growth → Studio → website 2 artikel bersumber → pratinjau situs (iframe sandbox, h1) → tab halaman (sitemap)/QA/promosi/trafik → Approval Center (pratinjau situs, bukan pemutar) → checklist → Setujui → deploy manual (unduh ZIP, URL wajib) → posting X MOCK memakai URL → Studio menampilkan situs online; misi Startup Builder → dokumen → kode MVP (commit git, test `node --test` lulus) → arsip; Phase 8 (butuh `PUBLISHING_ENABLED=true` di `.env` lokal): hubungkan akun MOCK YouTube + mode API → produksi video nyata → Library → Approval Center → tonton, tab SRT/QC/Biaya/Rencana, tanda waktu, edit judul (revisi r2), checklist wajib → Setujui YouTube + TikTok → YouTube terunggah otomatis (MOCK) → paket manual TikTok (unduh, tautan resmi) → tandai terpublikasi → notifikasi → status Library → putus akun & arsip; Phase 7: misi Content Factory → approve → Content & Asset Library → buat video (2 klaim bersumber) → tim AI memproduksi MP4 nyata → status Siap review → pemutar (1080×1920, 30–60 dtk, URL bertanda tangan) → tab Naskah/Fakta/QC/Aset/Metadata/Versi → unduh → arsip; Phase 6: misi Blank → approve → Workflow Studio (tahap Manager terkunci) → Jalankan misi → Production Monitor (Celery online, run selesai) → AI Office v2 real-time (Activity Feed, handoff) → Talk to Employee (instruksi biasa antre, "upload" butuh approval) → arsip; Phase 5: misi Website + Growth → AI CEO (MOCK) menyusun rencana → Manager hapus departemen → approve → tim & tugas → AI Office (lantai, panel avatar, Daftar) → Employee Center & Template Library → arsip; login, dashboard, sesi bertahan setelah reload, audit log, users, logout, password salah; Brain: buat catatan lewat diff, rahasia ditolak, edit, cari, riwayat versi, hapus, tercatat di audit (catatan sementara dihapus lagi); Mission Center: buat misi, jalankan, jeda, Mission Switcher, ubah & reset policy R4, simulasi, Kill Switch nyala/mati, arsipkan misi |

## Desktop (Tauri)

| Pemeriksaan | Linux (Ubuntu 24.04, lingkungan pengembangan) | Windows |
|---|---|---|
| `cargo build` (debug) | ✅ | Belum dijalankan |
| Jendela di Xvfb: splash → cek backend → navigasi ke dashboard (halaman login dari backend, satu origin) | ✅ | Belum dijalankan |
| `npx tauri build --bundles deb` → `AI Company OS_1.0.0_amd64.deb` (±2 MB), dipasang dengan `dpkg -i`, `/usr/bin/aicos-desktop` membuka dashboard | ✅ | — |
| AppImage, NSIS/MSI | Tidak dibangun di sini | Disiapkan lewat `.github/workflows/desktop.yml` (windows-latest), **belum diverifikasi** di mesin Windows sungguhan |

Login lewat jendela desktop memakai alur yang sama dengan browser (cookie `SameSite=strict`, satu origin), yang
sudah diuji E2E di browser; login di dalam jendela Tauri sendiri tidak diotomatisasi.

![Jendela desktop](images/phase10-desktop.png)

## Tes keamanan yang sudah ada

- Endpoint data menolak request tanpa login (401) dan tanpa permission (403, tercatat di audit).
- Hanya Manager yang punya `approval:decide`; operator/viewer tidak bisa membuat user atau membaca audit.
- Password dan token tidak pernah muncul di respons API maupun audit log.
- API key tidak dapat masuk Brain (aplikasi maupun usulan agent) dan tidak muncul di respons/audit; file Obsidian berisi rahasia tidak diindeks, tidak di-commit, dan tidak masuk konteks AI.
- Konten web berisi instruksi palsu tidak dapat mengubah aturan/policy/playbook dan selalu dibungkus sebagai data di konteks.
- Ganti model embedding → re-index berjalan, pencarian keyword tetap berfungsi.
- Perubahan dari Obsidian terdeteksi & terindeks; konflik tidak menimpa diam-diam.
- Kill Switch langsung menghentikan tindakan R2–R5.
- Tindakan R5 (dan R3) selalu membutuhkan approval Manager, bahkan jika policy diubah/dimanipulasi.
- AI CEO / agent mana pun tidak dapat menyetujui atau mengubah policy.
- User tanpa izin tidak dapat mengubah konfigurasi sensitif.

- Aplikasi menolak start bila `REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=false` atau `ALLOW_UNAPPROVED_PUBLISH=true`.
- Production/staging menolak start tanpa `JWT_SECRET`/`ENCRYPTION_KEY` kuat.
- API key tidak muncul di respons API, OpenAPI, `repr` settings, maupun file log (termasuk stack trace).
- Tidak ada variabel `VITE_*` bernama rahasia dan bundle frontend tidak berisi nama rahasia backend.
- CORS hanya mengizinkan origin yang dikonfigurasi.

- Tidak ada upload tanpa approval Manager; approval tidak berlaku untuk file/metadata yang berubah atau setelah kedaluwarsa.
- Token OAuth tidak pernah muncul di respons API; tersimpan terenkripsi.

Tes keamanan lain ditambahkan di fase terkait
(daftar lengkap: [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 15).
