# Development Roadmap

Setiap fase baru dimulai **setelah disetujui Manager**. Rincian setiap fase: [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 14.

| Fase | Isi | Status |
|---|---|---|
| 1 | Project Foundation: monorepo, FastAPI, React, PostgreSQL+pgvector, Redis, Docker Compose, env, logging, health check, vault Brain kosong, dashboard awal, tes, dokumentasi | ✅ Selesai |
| 2 | Database & Authentication: model, migrasi, login Manager, JWT/session, RBAC, audit log + dukungan Linux | ✅ Selesai |
| 3 | Brain Core: baca/tulis vault, frontmatter, wikilink, indeks full-text + embedding (mock), Git versioning, secret scanner, Context Builder, Brain Explorer v1 | ✅ Selesai |
| 4 | Manager Dashboard & Mission Core: navigasi, Mission Switcher, Mission Center, Settings, Policy Engine dasar, Kill Switch | ✅ Selesai |
| 5 | AI Employee & Template System, Mission Builder, AI Office v1 | ✅ Selesai |
| 6 | AI Orchestration (LangGraph, checkpoint, handoff, queue, retry), event real-time, AI Office v2 | ✅ Selesai |
| 7 | Mission Content Factory: research, creative, voice, visual, subtitle, FFmpeg, QC + **Content & Asset Library** | ✅ Selesai |
| 8 | Approval & Publishing: Review Package, approval terikat hash, auto upload setelah approval, OAuth, Manual Publishing Mode | ✅ Selesai |
| 9 | Mission Startup Builder & Website + Growth: situs statis + SEO, artikel bersumber, dokumen startup, MVP di git + test, deploy (approval R3), promosi terjadwal | ✅ Selesai |
| 10 | Analytics, Brain Explorer lanjutan, AI Office v3, budget, provider AI nyata, Tauri + installer, monitoring, backup | ✅ Selesai (menunggu persetujuan) |

## Hasil Phase 1

- Backend: `/api/v1/health`, `/health/live`, `/health/ready`, `/system/info`, `/dashboard/summary`.
- Frontend: Executive Dashboard dengan status 6 komponen, 4 metrik (ditandai fase ketersediaannya), panel keamanan, konfigurasi operasional.
- Infrastruktur: Docker Compose PostgreSQL 16 + pgvector 0.8, Redis 7.
- Brain: vault dibuat otomatis + health check.
- Tes: 33 tes backend (termasuk 4 integrasi), 6 tes frontend, 1 tes E2E.

## Hasil Phase 2

- Database: tabel `users`, `roles`, `permissions`, `user_roles`, `role_permissions`, `sessions`, `activity_logs` (migrasi `0002`), seed 3 role & 14 permission, audit log append-only.
- Auth: login (Argon2id, lockout), JWT access 15 menit + refresh token berotasi di cookie httpOnly, deteksi pencurian refresh token, logout & pencabutan sesi seketika, ganti password.
- RBAC: Manager / Operator / Viewer; semua endpoint data dilindungi; hanya Manager memiliki `approval:decide`.
- Audit log: semua event auth, manajemen user, dan akses ditolak; halaman Audit Log dengan filter & paginasi.
- Frontend: halaman Login, Users & Access, Audit Log, Akun Saya (password & sesi); menu sesuai permission.
- CLI: `create-manager`, `setup-manager`, `reset-password`, `unlock`, `list-users`.
- Linux: `scripts/linux/*.sh`, `Makefile`, `docs/LINUX_SETUP.md`; skrip Windows dipindah ke `scripts/windows/`.
- Tes: 66 tes backend, 12 tes frontend, 2 tes E2E.

Catatan cakupan: Phase 2 hanya membuat tabel identity & audit. Tabel domain lain (misi, AI Employee, Brain, dll.)
dibuat pada fase yang membangun fiturnya, agar skema tidak dibuat sebelum kebutuhannya jelas.

## Hasil Phase 3

- Vault: baca/tulis aman (validasi path, frontmatter dinormalisasi, tulis atomik), wikilink & backlink gaya Obsidian.
- Indeks PostgreSQL: metadata, tautan, full-text (`tsvector`), embedding pgvector (provider `mock`, label jelas).
- Pencarian keyword / semantik / gabungan dengan skor dan sorotan.
- Versi Git vault (repository terpisah): riwayat, diff, restore; sinkronisasi dua arah dengan Obsidian + penanganan konflik.
- Secret scanner, aturan memori untuk agent (aturan/policy/playbook/locked → usulan `_inbox`), `trust: unverified`, audit dengan diff.
- Context Builder model-agnostic dengan token budget + `context_snapshots`.
- Re-index otomatis saat model/dimensi embedding berganti.
- Brain Explorer v1: pohon file + filter, viewer, editor dengan diff wajib, riwayat & restore, pencarian, Brain Health, pratinjau Context Builder, Open in Obsidian.
- Tes: 128 tes backend, 21 tes frontend, 3 tes E2E.

Ditunda ke Phase 10 sesuai roadmap: Graph View, Ask the Brain, Agent Mind View, Memory Inbox UI, Timeline, Pin/Lock/Archive dari UI, Export ZIP, Brain Keeper.

## Hasil Phase 4

- Database (migrasi `0004`): `mission_templates`, `missions`, `mission_kpis`, `autonomy_policies` (CHECK: R3/R5 tidak pernah `auto`), `action_requests`, `system_settings`; permission baru `missions:read` (Manager, Operator, Viewer).
- Mission Core: buat/ubah misi dari 4 template bawaan, KPI, anggaran, lifecycle draft → running ⇄ paused → completed → archived, catatan Brain `01-missions/<slug>/mission.md` otomatis, tolak rahasia.
- Policy Engine R0–R5: matriks global + override per misi, batas minimum terkunci R3/R5 berlapis tiga, simulasi, `request_action` untuk agent (Phase 5+), keputusan Manager (R3 hanya lewat Approval Center Phase 8), agent tidak bisa approve/mengubah policy.
- Kill Switch global (dashboard atau `.env`, yang dari `.env` tidak bisa dimatikan dari UI) dan per misi: R2–R5 diblokir seketika + permintaan menunggu dibatalkan; sistem hanya boleh menyalakan.
- Settings runtime (override `.env` dari dashboard dengan permission per kunci) + tampilan aturan terkunci, lingkungan, provider (MOCK).
- Frontend: Mission Switcher di header (disimpan di localStorage), banner Kill Switch, Executive Dashboard nyata (misi aktif/berjalan, menunggu keputusan, misi per status, KPI, daftar misi, antrean keputusan), Mission Center, Settings.
- Tes: 146 tes backend, 28 tes frontend, 4 tes E2E.

Ditunda: penegakan budget otomatis (Phase 10), Mission Builder AI CEO & ekspor/impor template (Phase 5), notifikasi (Phase 6/8), kredensial provider terenkripsi dari dashboard (bersama integrasi provider nyata).

## Hasil Phase 5

- Database (migrasi `0005`): `departments`, `agent_templates`, `ai_employees`, `mission_plans`, `tasks`, kolom `mission_templates.workflow`.
- Agent Template Library: 35 template bawaan (data di `ai_engine/agent_templates/builtin.py`), katalog tool (`ai_engine/tools/catalog.py`), buat/duplikat/ubah/hapus template kustom (bawaan dilindungi), ekspor/impor YAML & JSON untuk template agent **dan** template misi.
- Executive Layer otomatis: AI CEO, AI Operations Manager, AI Brain Keeper (tidak bisa dinonaktifkan).
- AI Employees: rekrut dari template, ubah profil (prompt, skill, tools, risiko maks., provider/model — saat ini hanya `mock`), aktif/nonaktif (tugas terbuka dilepas), memori Brain `02-agents/<kode>.md` ditulis atas nama Manager.
- Mission Builder: AI CEO (**planner MOCK**, tanpa LLM) membaca Brain (context snapshot tercatat) + template + Policy Engine → rencana berisi departemen, employee, workflow, tools, estimasi biaya (0, MOCK), risiko, tindakan yang butuh approval, tugas awal. Manager mengedit → approve (rekrut + tugas + `plan.md` di Brain + misi Berjalan) atau tolak (kembali Draft). Agent tidak pernah bisa approve.
- Tasks: buat/tugaskan/batalkan; risiko tugas tidak boleh melebihi batas employee; employee lain misi ditolak. Eksekusi di Phase 6.
- AI Office v1 + List View + panel detail, Employee Center, metrik dashboard `AI Employees` nyata, antrean keputusan menghitung Mission Plan yang menunggu.
- Tes: 162 tes backend, 34 tes frontend, 5 tes E2E.

Ditunda: runtime agent & status "Bekerja" nyata, WebSocket (Phase 6), planner berbasis LLM & estimasi biaya riil (Phase 10).

## Hasil Phase 6

- Database (migrasi `0006`): `task_runs`, `office_events`, `employee_messages`, kolom `missions.workflow` + `workflow_version`.
  Tabel checkpoint LangGraph dibuat otomatis oleh `PostgresSaver.setup()` (di luar Alembic).
- Runtime agent **nyata** dengan **LangGraph** + checkpoint PostgreSQL: langkah context → work → review → handoff
  (Workflow Studio bisa menambah langkah), hasil ditulis ke catatan tugas di Brain, handoff note diteruskan ke tahap berikutnya.
  Resume dari checkpoint: langkah yang sudah selesai tidak diulang.
- Antrean: **Celery** (worker `aicos-runs`, `acks_late`) atau mode `thread` tanpa worker. Retry backoff eksponensial →
  `failed` → Manager Retry dari checkpoint. Pause / Resume / Cancel, pemulihan run macet (heartbeat), Kill Switch & misi dijeda menghentikan run.
- Policy Engine dicek sebelum setiap langkah; tahap R3+ menunggu approval Manager lalu lanjut otomatis setelah di-approve.
- Ganti provider/model di tengah tugas langsung berlaku di langkah berikutnya, tercatat di Decision Log (`04-decisions/`).
  Provider uji: `mock` dan `mock-alt` — keduanya berlabel **MOCK**.
- Event real-time: tabel `office_events` + Redis pub/sub + **WebSocket** `/api/v1/realtime/ws` (auth lewat pesan pertama, bukan URL).
- **AI Office v2**: speech bubble, animasi mengetik, ikon menunggu/error, progres langkah, animasi handoff dokumen,
  Activity Feed, Low Power & batas FPS, polling sebagai fallback. **Talk to Employee** (instruksi berisiko → approval).
- **Production Monitor** (antrean, status worker jujur, run, detail langkah, kontrol) & **Workflow Studio** (tahap R3+ terkunci).
- Tes: 179 tes backend, 40 tes frontend, 6 tes E2E.

Ditunda: Meeting Room & Daily Standup, Office Editor, Replay (Phase 10); provider LLM nyata (Phase 9/10);
upload sungguhan setelah approval publish (Phase 8).

## Permintaan Manager untuk Phase 7 (dicatat di Phase 5)

> "Jangan lupa tempat hasil videonya supaya bisa saya lihat. Trus bikin script sendiri, edit sendiri, suara sendiri dll."

Rencana Phase 7 (Content Factory) memenuhi ini:

1. **Tempat hasil video** — halaman **Content & Asset Library** dengan pemutar video di aplikasi (9:16),
   daftar per misi, status QC, unduh. File disimpan lokal di `storage/videos/<misi>/` (plus `audio/`, `images/`,
   `subtitles/`) dan dicatat di database; Review Package Phase 8 memakai file yang sama.
2. **Naskah sendiri** — AI Scriptwriter + Hook Specialist menulis naskah dari riset & fakta (Brain), dicek Fact Checker.
3. **Suara sendiri** — Voice Artist memakai TTS. Default: provider lokal/gratis yang berjalan di komputer
   sendiri (mis. Piper/eSpeak bila terpasang) atau MOCK berlabel jelas; provider berbayar opsional lewat Policy (R2).
4. **Edit sendiri** — Video Editor merender dengan **FFmpeg** di worker: visual + voice over + subtitle terbakar,
   MP4 H.264/AAC 1080×1920 30 fps 30–60 detik, lalu Technical QA (ffprobe) & QC skor ≥ 85.
5. Tidak ada upload tanpa review & approval Manager (tetap terkunci).

## Hasil Phase 7

Rincian: [CONTENT_FACTORY.md](CONTENT_FACTORY.md).

- Database (migrasi `0007`): `artifacts`, `artifact_versions`, `media_assets`, `research_sources`, `fact_claims`,
  `quality_checks`, kolom `tasks.artifact_version_id`.
- Pipeline produksi 9 tahap, masing-masing dikerjakan AI Employee tim produksi lewat orkestrator Phase 6
  (langkah baru `produce`, jenis `tool`): riset → cek fakta → naskah → voice over → visual → subtitle →
  render FFmpeg → QC → metadata.
- **Naskah sendiri**: penulis template (MOCK, tanpa LLM) yang **hanya** memakai klaim terverifikasi (punya URL sumber
  http/https atau catatan Brain tepercaya); durasi dijaga 30–60 detik; hook & penutup menyebut jumlah fakta yang benar-benar tampil.
- **Suara sendiri**: TTS lokal gratis — `TTS_PROVIDER=auto` memilih Piper (bila model diisi) → eSpeak NG → MOCK (nada, berlabel jelas).
- **Edit sendiri**: Pillow membuat kartu adegan & thumbnail orisinal; FFmpeg merender MP4 H.264/AAC 1080×1920 30 fps
  + subtitle terbakar + preview ringan 540×960; loudness dinormalisasi −16 LUFS.
- QC berbobot (fakta 25, storytelling 20, audio 15, visual 15, subtitle 10, hak aset 10, teknis 5), lulus ≥ 85 tanpa hard-fail;
  hard-fail → `qc_failed`, tidak pernah masuk review. Metadata per platform (YouTube Shorts, TikTok, Reels IG/FB) + hash.
- **Content & Asset Library** (`/library`): galeri, pemutar video (final/preview), unduh, tab Progres/Naskah/Fakta & sumber/QC/
  Aset & hak/Metadata/Versi, produksi ulang (versi baru), arsip. File di `storage/videos/<misi>/<konten>/v<N>/`.
- File media dialirkan lewat URL bertanda tangan HMAC berumur pendek (token sesi tidak pernah masuk URL), mendukung Range.
- Misi diarsipkan/diselesaikan → produksi yang belum selesai otomatis dibatalkan (tidak menggantung).
- Tes: 193 tes backend, 45 tes frontend, 7 tes E2E (termasuk produksi video nyata end-to-end).

Ditunda: penulis naskah & SEO berbasis LLM, riset web nyata (Phase 9/10); Review Package, approval, upload (Phase 8 ✅);
musik latar berlisensi & footage/ilustrasi; model suara Piper (adapter ada, belum diuji karena unduhan model diblokir di lingkungan uji).

## Hasil Phase 8

Rincian: [PUBLISHING.md](PUBLISHING.md).

- Database (migrasi `0008`): `approvals`, `metadata_revisions`, `publish_jobs`, `publishing_channels`, `notifications`,
  `oauth_states`; status konten baru `approved`, `published`, `rejected`.
- **Approval Center** (`/approvals`): antrean review satu per satu (tanpa "setujui semua"), Review Package lengkap —
  pemutar + tanda waktu, naskah & subtitle SRT, fakta & sumber, QC, aset & hak, metadata per platform (Manager bisa
  mengedit → revisi metadata baru), rencana upload, biaya, perbandingan dengan versi sebelumnya & riwayat.
- Keputusan hanya akun manusia ber-`approval:decide`: **Setujui** (checklist wajib dari Settings, pilih platform,
  sekarang/jadwal) → approval terikat ID versi + SHA-256 video + hash metadata per platform, kedaluwarsa
  `APPROVAL_EXPIRY_DAYS`; **Minta revisi** (catatan + tanda waktu → versi baru otomatis); **Tolak** (alasan → Brain
  `05-learnings/content-rejections/`).
- **Publishing Center** (`/publishing`): status `PUBLISHING_ENABLED`/Kill Switch, antrean job (batal/retry/paket manual/
  tandai terpublikasi), akun & jadwal per platform (mode, batas harian, jendela waktu, jam default, visibilitas),
  editor checklist.
- Adapter: **YouTube Data API v3** (OAuth + PKCE, resumable upload, refresh token, thumbnail), **MOCK** (berlabel, bukti
  JSON) untuk semua platform; TikTok/Instagram/Facebook = **Manual Publishing Mode**. Tanpa otomasi browser.
- Penjadwal + worker: validasi ulang tepat sebelum upload (approval, kedaluwarsa, hash, platform, Kill Switch,
  `PUBLISHING_ENABLED`, akun, jendela), idempotensi, retry dengan backoff, pemulihan upload macet.
- Token OAuth terenkripsi (Fernet/HKDF dari `ENCRYPTION_KEY`), tidak pernah dikirim ke browser.
- Notifikasi (lonceng + notifikasi browser opsional) dan audit untuk setiap keputusan/upload.
- Konten "Siap review" dari Phase 7 otomatis dimasukkan ke Approval Center (backfill).
- Perbaikan Phase 6: klaim run worker memakai `FOR NO KEY UPDATE` — sebelumnya run yang baru diantrekan bisa
  tertinggal `queued` bila worker mengambilnya sebelum event handoff selesai ditulis (terlihat saat E2E paralel).
- Tes: 215 tes backend, 55 tes frontend, 8 tes E2E (termasuk produksi → approval → upload MOCK + paket manual).

Ditunda: integrasi resmi TikTok/Instagram/Facebook (butuh audit/review aplikasi di platform masing-masing); uji
YouTube dengan akun Google sungguhan (butuh kredensial OAuth Manager); multi-akun per platform; biaya nyata (Phase 10).

## Hasil Phase 9

Rincian: [WEBSITE_STARTUP.md](WEBSITE_STARTUP.md).

- Database (migrasi `0009`): jenis artefak `website`/`startup`, jenis aset `page`, `site_bundle`, `og_image`,
  `document`, `code_bundle`, `report`; tabel `hosted_sites` (provider mock/netlify/manual, URL, deploy terakhir);
  kanal publishing `netlify`.
- **Website + Growth** (7 tahap, template misi v3 + Fact Checker): riset → cek fakta → rencana situs & SEO → tulis artikel
  (hanya fakta bersumber) → build situs statis (HTML semantik, CSS, tanpa JS pihak ketiga, sitemap/robots/RSS/JSON-LD,
  gambar OG Pillow) → QA (fakta 25, konten 20, SEO 20, teknis 20, aksesibilitas 15; hard-fail) → posting promosi.
- **Startup Builder** (9 tahap): riset pasar → cek fakta → validasi (heuristik berlabel) → business plan → PRD →
  kode MVP (vanilla JS) di **repository git lokal** + **test otomatis `node --test`** → landing page → test → pitch.
- **Website & Startup Studio** (`/studio`): alat yang jujur (MOCK, git, Node, Netlify), form brief, pratinjau situs di
  iframe ter-sandbox lewat URL bertanda tangan HMAC + CSP `sandbox`, tab halaman/dokumen/kode MVP/fakta/QA/promosi/aset/
  deploy & trafik/versi, produksi ulang (versi baru), arsip, unduh ZIP situs & kode MVP.
- **Approval R3**: paket review situs di Approval Center (pratinjau, halaman, dokumen, MVP, teks promosi yang bisa
  diedit), approval terikat SHA-256 `site.zip` (ZIP deterministik + manifest) + hash teks promosi.
- **Deploy**: adapter MOCK (tanpa URL), **Netlify API resmi** (token hanya di `.env` backend), dan manual (ZIP + URL
  wajib). **Promosi terjadwal**: X/LinkedIn/Facebook Page/Instagram (MOCK/manual); `{url}` diisi URL situs saat posting,
  menunggu deploy selesai, diblokir bila tidak ada URL online.
- Laporan trafik jujur: riwayat deploy/posting nyata; analitik belum terhubung ("TIDAK dikarang").
- Perbaikan keamanan: JSON-LD di-escape (`<`, `>`, `&`) agar teks brief tidak bisa menutup `<script>`.
- Tes: 237 tes backend, 60 tes frontend, 10 tes E2E (termasuk website → approval → deploy manual → promosi MOCK, dan
  startup → dokumen → MVP git + node test).

Ditunda: penulis/riset berbasis LLM dan pencarian web nyata; API resmi X/LinkedIn/Meta (butuh aplikasi developer +
review platform); uji Netlify dengan akun sungguhan; analitik trafik & Search Console (Phase 10); checklist situs yang
bisa diedit dari Settings.

## Hasil Phase 10 (fase terakhir, versi 1.0.0)

- Database (migrasi `0010_phase10`): `cost_records`, batas biaya karyawan, `analytics_snapshots`/`analytics_reports`,
  `meetings`/`meeting_participants`/`meeting_turns`, `standup_reports`, `office_layouts`, `backup_records`.
- **Finance & Budget** (`/finance`): buku besar setiap panggilan provider (MOCK ditandai), batas global/misi/karyawan
  harian & bulanan yang **ditegakkan** sebelum pekerjaan berbiaya, notifikasi saat batas tercapai, grafik harian.
- **Analytics Center** (`/analytics`): metrik dari data nyata (tugas, run gagal, QC, approval, publikasi, biaya),
  rekomendasi `rules-v1`, laporan disimpan ke Brain `05-learnings` (`unverified`); analitik platform eksternal
  ditandai belum terhubung (tidak dikarang).
- **Brain Explorer lanjutan**: Graph View, Ask the Brain (jawaban dari kutipan + sumber), Agent Mind View, Memory Inbox,
  Pin/Lock/Arsip, Timeline, Export ZIP, **Brain Keeper** harian.
- **AI Office v3**: Meeting Room (dijalankan worker, Kill Switch & budget per giliran, notulen ke Brain, usulan berisiko →
  Approval Center), Daily Standup dari data runtime, Office Editor (ruang, meja, avatar orisinal), Replay/Time-lapse.
- **Monitoring & Backup** (`/monitoring`): storage per kategori/misi, kuota (versi baru ditolak bila penuh), bersihkan
  temp, retensi versi gagal/ditolak dengan konfirmasi, **backup database + vault** terjadwal/manual dengan rotasi &
  unduhan, housekeeping (snapshot analitik, Brain Keeper, standup, laporan mingguan, backup). Restore teruji
  (`docs/BACKUP_RESTORE.md`).
- **Integrations & Tools** (`/integrations`): status koneksi apa adanya + registry tools per karyawan.
- **Provider AI nyata**: Claude lewat SDK resmi Anthropic, Gemini lewat SDK resmi Google
  (`google-genai`, harga dari `GEMINI_PRICES`), dan model lokal Ollama, dipilih per karyawan; key hanya di
  `.env` backend; biaya dari usage × harga; error permanen vs sementara (retry).
- **Desktop (Tauri 2)**: backend menyajikan dashboard (satu origin), jendela desktop + splash; `.deb` dibangun, dipasang,
  dan dijalankan di Linux; NSIS/MSI lewat GitHub Actions.
- Perbaikan: status karyawan `meeting` diterima API; tes Brain yang bergantung urutan; commit Git vault menunggu
  `index.lock` milik proses lain (API & worker) alih-alih gagal.
- Tes: 277 tes backend, 86 tes frontend (Vitest), 11 tes E2E Playwright (termasuk Phase 10: rapat via worker, standup,
  replay, Finance, Analytics, backup nyata, Integrations). Rincian: [TESTING.md](TESTING.md).

Belum dilakukan / di luar cakupan: installer Windows belum dijalankan di Windows sungguhan; code signing; panggilan
Anthropic sungguhan belum diuji dengan key nyata (hanya transport tiruan); embedding/search/image/video nyata; API resmi
X/LinkedIn/Meta; analitik trafik eksternal; backup terenkripsi; multi-instance (penjadwal & kunci terdistribusi).
