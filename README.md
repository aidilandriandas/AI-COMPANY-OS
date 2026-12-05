# AI Company OS

Platform perusahaan AI multi-misi: AI Employees yang bekerja sesuai **Misi** (konten auto upload,
startup, website + promosi, dll.), memiliki **Brain** (otak permanen kompatibel Obsidian), **AI Office**
(kantor virtual), dan **Human Manager** yang memegang kendali penuh. Setiap upload **wajib direview dan
di-approve Manager** — aturan ini terkunci.

> **Status: Phase 2 — Database & Authentication selesai** (menunggu persetujuan untuk Phase 3).
> Yang sudah berjalan: backend FastAPI, dashboard React, PostgreSQL 16 + pgvector, Redis 7, health check,
> vault Brain kosong, logging dengan penyensoran rahasia, **login Manager, JWT + sesi, RBAC
> (Manager/Operator/Viewer), manajemen user, audit log append-only**, dan automated tests.
> Berjalan di **Windows dan Linux**. Fitur lain dibangun bertahap (lihat
> [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md)).

| Login | Dashboard |
|---|---|
| ![Login](docs/images/phase2-login.png) | ![Dashboard](docs/images/phase2-dashboard.png) |
| **Users & Access** | **Audit Log** |
| ![Users](docs/images/phase2-users.png) | ![Audit](docs/images/phase2-audit.png) |

## Mulai cepat — Linux

Panduan lengkap: [docs/LINUX_SETUP.md](docs/LINUX_SETUP.md). Butuh Docker, `git`, `curl`, `make`, Node.js 20+.

```bash
make setup
```

```bash
make dev
```

`make setup` memasang dependency, membuat `.env` + rahasia acak, menyalakan PostgreSQL/Redis, menjalankan migrasi,
dan meminta Anda membuat akun Manager. `make dev` menjalankan database, backend, dan frontend sekaligus (Ctrl+C untuk berhenti).
Daftar perintah lain: `make help`.

## Mulai cepat — Windows

Panduan lengkap: [docs/WINDOWS_SETUP.md](docs/WINDOWS_SETUP.md). Di PowerShell dari folder repository:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\start-backend.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\start-frontend.ps1
```

Buka http://127.0.0.1:5173 (dashboard, login dengan akun Manager) dan http://127.0.0.1:8000/api/docs (dokumentasi API).

Tidak ada akun atau password bawaan. Lupa password Manager:

```bash
uv run python -m backend.app.cli reset-password --username manager
```

## Struktur

| Folder | Isi |
|---|---|
| `apps/web` | Dashboard React + TypeScript + Vite + Tailwind + Zustand |
| `apps/desktop` | Aplikasi Tauri 2 (Phase 10) |
| `backend` | FastAPI, konfigurasi, logging, health check, auth & RBAC, audit log, migrasi Alembic, CLI, tes |
| `scripts/linux`, `scripts/windows`, `Makefile` | Skrip setup, menjalankan, dan tes per sistem operasi |
| `brain_engine` | Vault Brain (Phase 1: struktur & health; Phase 3: memori penuh) |
| `ai_engine`, `workers`, `media_engine` | Orchestration, worker, media (Phase 5–7) |
| `integrations` | Adapter provider (Phase 1: status provider mock) |
| `infrastructure` | Docker, monitoring, deployment |
| `storage` | File media lokal (tidak di-commit) |
| `brain` | Vault Brain lokal (tidak di-commit, dibuat otomatis) |
| `docs` | Dokumentasi |

## Dokumentasi

[ARCHITECTURE](docs/ARCHITECTURE.md) · [LINUX_SETUP](docs/LINUX_SETUP.md) · [WINDOWS_SETUP](docs/WINDOWS_SETUP.md) ·
[ENVIRONMENT_CONFIGURATION](docs/ENVIRONMENT_CONFIGURATION.md) · [API_SPECIFICATION](docs/API_SPECIFICATION.md) ·
[DATABASE_DESIGN](docs/DATABASE_DESIGN.md) · [BRAIN_DESIGN](docs/BRAIN_DESIGN.md) ·
[POLICY_AND_AUTONOMY](docs/POLICY_AND_AUTONOMY.md) · [AI_OFFICE](docs/AI_OFFICE.md) ·
[MISSION_TEMPLATES](docs/MISSION_TEMPLATES.md) · [SECURITY](docs/SECURITY.md) · [TESTING](docs/TESTING.md) ·
[DEPLOYMENT](docs/DEPLOYMENT.md) · [DEVELOPMENT_ROADMAP](docs/DEVELOPMENT_ROADMAP.md) ·
[MASTER_PROMPT](docs/MASTER_PROMPT.md)
