# AI Company OS

Platform perusahaan AI multi-misi: AI Employees yang bekerja sesuai **Misi** (konten auto upload,
startup, website + promosi, dll.), memiliki **Brain** (otak permanen kompatibel Obsidian), **AI Office**
(kantor virtual), dan **Human Manager** yang memegang kendali penuh. Setiap upload **wajib direview dan
di-approve Manager** — aturan ini terkunci.

> **Status: Phase 10 (fase terakhir) selesai — versi 1.0.0** (menunggu persetujuan Manager).
> Yang sudah berjalan: backend FastAPI, dashboard React, PostgreSQL 16 + pgvector, Redis 7, health check,
> logging dengan penyensoran rahasia, login Manager, JWT + sesi, RBAC, audit log append-only, dan
> **Brain**: vault Markdown kompatibel Obsidian dengan riwayat versi Git, indeks & pencarian (keyword + semantik),
> secret scanner, sinkronisasi dua arah dengan Obsidian, Context Builder, dan **Brain Explorer**;
> **Mission Center** (misi, KPI, anggaran, status, template), **Mission Switcher**, Executive Dashboard dengan
> angka nyata, **Policy Engine** R0–R5 (R3/R5 terkunci), **Kill Switch** global & per misi, **Settings**; **Employee Center** + Agent Template Library (ekspor/impor
> YAML/JSON), **Mission Builder** (AI CEO — planner MOCK — menyusun rencana, Manager approve), tugas; **runtime agent nyata**
> (LangGraph + checkpoint, antrean Celery, retry, pause/resume, handoff, approval R3), **WebSocket real-time**,
> **AI Office v2**, **Production Monitor**, **Workflow Studio**, **Talk to Employee**; dan **Content Factory**:
> tim AI memproduksi video pendek 9:16 sendiri — cek fakta, naskah, **suara lokal (eSpeak NG/Piper)**, visual orisinal,
> subtitle, **render FFmpeg** MP4 1080×1920, QC berbobot, metadata per platform — yang bisa ditonton & diunduh di
> **Content & Asset Library** (naskah & metadata masih template MOCK); dan **Approval & Publishing**: Review Package
> di **Approval Center** (tonton, tanda waktu, checklist wajib, edit metadata, Setujui/Revisi/Tolak — approval terikat
> SHA-256 video + hash metadata, kedaluwarsa), **Publishing Center** (jadwal, batas harian, jendela waktu, OAuth YouTube
> resmi, Manual Publishing Mode, adapter MOCK untuk uji), validasi ulang sebelum upload, notifikasi; dan
> **Website & Startup Studio**: tim AI membangun situs statis + SEO (sitemap, RSS, OG), artikel hanya dari fakta bersumber,
> dokumen startup (riset pasar, validasi, business plan, PRD, pitch), **kode MVP di repository git + test `node --test`**,
> landing page, dan posting promosi — pratinjau situs ter-sandbox, approval R3 terikat SHA-256 bundle situs, deploy
> **Netlify API resmi** / manual / MOCK, promosi terjadwal memakai URL situs yang online (penulis masih template MOCK).
> Phase 10 menambahkan **Finance & Budget** (buku besar biaya, batas global/misi/karyawan ditegakkan), **Analytics
> Center** (metrik nyata, laporan ke Brain `05-learnings`), **Brain Explorer lanjutan** (Graph View, Ask the Brain,
> Agent Mind View, Memory Inbox, Pin/Lock/Arsip, Timeline, Export ZIP, **Brain Keeper**), **AI Office v3** (Meeting Room +
> notulen, Daily Standup, Office Editor, Replay), **Monitoring & Backup** (storage, kuota, retensi dengan konfirmasi,
> backup terjadwal database + vault), **Integrations & Tools**, **provider AI nyata** (Claude lewat API resmi Anthropic,
> Gemini lewat SDK resmi Google, model lokal Ollama — key hanya di `.env` backend), dan **aplikasi desktop Tauri** (paket `.deb` teruji; installer
> Windows lewat GitHub Actions). Berjalan di **Windows dan Linux** (lihat
> [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md)).

| AI Office v3 — Meeting Room | Brain Graph View |
|---|---|
| ![Rapat](docs/images/phase10-office-meeting.png) | ![Graph](docs/images/phase10-brain-graph.png) |
| **Finance & Budget** | **Analytics Center** |
| ![Finance](docs/images/phase10-finance.png) | ![Analytics](docs/images/phase10-analytics.png) |
| **Monitoring & Backup** | **Integrations & Tools** |
| ![Monitoring](docs/images/phase10-monitoring.png) | ![Integrations](docs/images/phase10-integrations.png) |

Backup & restore: [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) · Desktop: [apps/desktop/README.md](apps/desktop/README.md).

| Website & Startup Studio | Paket review situs |
|---|---|
| ![Studio](docs/images/phase9-website-preview.png) | ![Approval situs](docs/images/phase9-approval-site.png) |

Website & Startup: [docs/WEBSITE_STARTUP.md](docs/WEBSITE_STARTUP.md).

| Approval Center | Publishing Center |
|---|---|
| ![Approval](docs/images/phase8-approval.png) | ![Publishing](docs/images/phase8-publishing.png) |

Approval & Publishing: [docs/PUBLISHING.md](docs/PUBLISHING.md).

| Content & Asset Library | Pemutar video + progres tim produksi |
|---|---|
| ![Library](docs/images/phase7-library.png) | ![Player](docs/images/phase7-player.png) |
| **QC berbobot** | **Fakta & sumber** |
| ![QC](docs/images/phase7-qc.png) | ![Fakta](docs/images/phase7-facts.png) |

Content Factory: [docs/CONTENT_FACTORY.md](docs/CONTENT_FACTORY.md).

| AI Office v2 (real-time) | Panel + Talk to Employee |
|---|---|
| ![AI Office v2](docs/images/phase6-office.png) | ![Panel](docs/images/phase6-office-panel.png) |
| **Production Monitor** | **Workflow Studio** |
| ![Production](docs/images/phase6-production.png) | ![Workflow](docs/images/phase6-workflow.png) |
| **AI Office v1 (Phase 5)** | **Panel AI Employee (Phase 5)** |
| ![AI Office](docs/images/phase5-office.png) | ![Panel](docs/images/phase5-office-panel.png) |
| **Mission Builder (AI CEO · MOCK)** | **Employee Center** |
| ![Mission Builder](docs/images/phase5-mission-builder.png) | ![Employees](docs/images/phase5-employees.png) |

AI Office: [docs/AI_OFFICE.md](docs/AI_OFFICE.md).

| Executive Dashboard | Mission Center |
|---|---|
| ![Dashboard](docs/images/phase4-dashboard.png) | ![Mission Center](docs/images/phase4-mission-center.png) |
| **Settings — Policy Engine** | **Kill Switch aktif** |
| ![Settings](docs/images/phase4-settings.png) | ![Kill Switch](docs/images/phase4-kill-switch.png) |

Policy & Kill Switch: [docs/POLICY_AND_AUTONOMY.md](docs/POLICY_AND_AUTONOMY.md) · Misi & template:
[docs/MISSION_TEMPLATES.md](docs/MISSION_TEMPLATES.md).

| Brain Explorer — catatan | Editor dengan diff wajib |
|---|---|
| ![Catatan](docs/images/phase3-brain-note.png) | ![Editor](docs/images/phase3-brain-editor.png) |
| **Pencarian** | **Context Builder** |
| ![Cari](docs/images/phase3-brain-search.png) | ![Context](docs/images/phase3-brain-context.png) |

Screenshot Phase 2 (login, users, audit): folder [docs/images](docs/images).

## Mulai cepat — Linux

Panduan lengkap: [docs/LINUX_SETUP.md](docs/LINUX_SETUP.md). Butuh Docker, `git`, `curl`, `make`, Node.js 20+, dan untuk produksi video **FFmpeg + eSpeak NG** (`sudo apt install ffmpeg espeak-ng`).

```bash
make setup
```

```bash
make dev
```

`make setup` memasang dependency, membuat `.env` + rahasia acak, menyalakan PostgreSQL/Redis, menjalankan migrasi,
dan meminta Anda membuat akun Manager. `make dev` menjalankan database, backend, worker Celery, dan frontend sekaligus (Ctrl+C untuk berhenti).
Daftar perintah lain: `make help`.

## Mulai cepat — Windows

Panduan lengkap: [docs/WINDOWS_SETUP.md](docs/WINDOWS_SETUP.md). Untuk produksi video pasang **FFmpeg** (`winget install Gyan.FFmpeg`)
dan **eSpeak NG** (installer `.msi` dari GitHub espeak-ng). Di PowerShell dari folder repository:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\start-backend.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\start-worker.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\start-frontend.ps1
```

Tiap perintah di jendela PowerShell sendiri (worker menjalankan pekerjaan AI Employee). Buka http://127.0.0.1:5173 (dashboard, login dengan akun Manager) dan http://127.0.0.1:8000/api/docs (dokumentasi API).

Brain (vault) ada di folder `brain/` dan dapat dibuka di **Obsidian** (Open folder as vault) — panduan:
[docs/BRAIN_DESIGN.md](docs/BRAIN_DESIGN.md#membuka-vault-di-obsidian).

Tidak ada akun atau password bawaan. Lupa password Manager:

```bash
uv run python -m backend.app.cli reset-password --username manager
```

## Struktur

| Folder | Isi |
|---|---|
| `apps/web` | Dashboard React + TypeScript + Vite + Tailwind + Zustand |
| `apps/desktop` | Aplikasi desktop Tauri 2: splash + jendela ke dashboard backend, ikon, konfigurasi installer |
| `backend` | FastAPI, konfigurasi, logging, health check, auth & RBAC, audit log, migrasi Alembic, CLI, tes |
| `scripts/linux`, `scripts/windows`, `Makefile` | Skrip setup, menjalankan, dan tes per sistem operasi |
| `brain_engine` | Vault Brain: struktur, catatan, wikilink, secret scanner, versi Git, chunking |
| `ai_engine`, `workers` | Orchestrator (LangGraph), logika Content Factory (`ai_engine/content`), worker Celery |
| `integrations` | Adapter provider (LLM: MOCK, Anthropic, Gemini, Ollama; embedding MOCK), alat media: FFmpeg, TTS lokal, visual Pillow (`integrations/media`), hosting & publishing |
| `assets` | Font DejaVu (lisensi bebas) untuk visual & subtitle |
| `infrastructure` | Docker, monitoring, deployment |
| `storage` | File media lokal — video ada di `storage/videos/<misi>/<konten>/v<N>/` (tidak di-commit) |
| `brain` | Vault Brain lokal (tidak di-commit, dibuat otomatis) |
| `backups` | Arsip backup database + vault (tidak di-commit) |
| `docs` | Dokumentasi |

## Dokumentasi

[ARCHITECTURE](docs/ARCHITECTURE.md) · [LINUX_SETUP](docs/LINUX_SETUP.md) · [WINDOWS_SETUP](docs/WINDOWS_SETUP.md) ·
[ENVIRONMENT_CONFIGURATION](docs/ENVIRONMENT_CONFIGURATION.md) · [API_SPECIFICATION](docs/API_SPECIFICATION.md) ·
[DATABASE_DESIGN](docs/DATABASE_DESIGN.md) · [BRAIN_DESIGN](docs/BRAIN_DESIGN.md) ·
[POLICY_AND_AUTONOMY](docs/POLICY_AND_AUTONOMY.md) · [AI_OFFICE](docs/AI_OFFICE.md) ·
[MISSION_TEMPLATES](docs/MISSION_TEMPLATES.md) · [CONTENT_FACTORY](docs/CONTENT_FACTORY.md) · [SECURITY](docs/SECURITY.md) · [TESTING](docs/TESTING.md) ·
[DEPLOYMENT](docs/DEPLOYMENT.md) · [BACKUP_RESTORE](docs/BACKUP_RESTORE.md) · [DEVELOPMENT_ROADMAP](docs/DEVELOPMENT_ROADMAP.md) ·
[MASTER_PROMPT](docs/MASTER_PROMPT.md)
