# Development Roadmap

Setiap fase baru dimulai **setelah disetujui Manager**. Rincian setiap fase: [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 14.

| Fase | Isi | Status |
|---|---|---|
| 1 | Project Foundation: monorepo, FastAPI, React, PostgreSQL+pgvector, Redis, Docker Compose, env, logging, health check, vault Brain kosong, dashboard awal, tes, dokumentasi | ✅ Selesai |
| 2 | Database & Authentication: model, migrasi, login Manager, JWT/session, RBAC, audit log + dukungan Linux | ✅ Selesai |
| 3 | Brain Core: baca/tulis vault, frontmatter, wikilink, indeks full-text + embedding (mock), Git versioning, secret scanner, Context Builder, Brain Explorer v1 | ✅ Selesai (menunggu persetujuan) |
| 4 | Manager Dashboard & Mission Core: navigasi, Mission Switcher, Mission Center, Settings, Policy Engine dasar, Kill Switch | ⏳ |
| 5 | AI Employee & Template System, Mission Builder, AI Office v1 | ⏳ |
| 6 | AI Orchestration (LangGraph, checkpoint, handoff, queue, retry), event real-time, AI Office v2 | ⏳ |
| 7 | Mission Content Factory: research, creative, voice, visual, subtitle, FFmpeg, QC | ⏳ |
| 8 | Approval & Publishing: Review Package, approval terikat hash, auto upload setelah approval, OAuth, Manual Publishing Mode | ⏳ |
| 9 | Mission Startup Builder & Website + Growth | ⏳ |
| 10 | Analytics, Brain Explorer lanjutan, AI Office v3, budget, Tauri + installer Windows & paket Linux (.deb/AppImage), monitoring, backup | ⏳ |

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
