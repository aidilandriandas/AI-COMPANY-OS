# Windows Setup

Panduan menjalankan AI Company OS di Windows 11 64-bit, RAM 16 GB. Untuk Linux lihat [LINUX_SETUP.md](LINUX_SETUP.md).

## 1. Prasyarat

| Software | Versi | Cara instal |
|---|---|---|
| Git | terbaru | https://git-scm.com/download/win |
| Docker Desktop | terbaru (backend WSL2) | https://www.docker.com/products/docker-desktop/ |
| uv (pengelola Python) | terbaru | `powershell -c "irm https://astral.sh/uv/install.ps1 \| iex"` |
| Node.js | 22 LTS | https://nodejs.org |
| Obsidian (opsional) | terbaru | https://obsidian.md — untuk membuka vault Brain |
| **FFmpeg** (Phase 7) | 6+ | `winget install Gyan.FFmpeg` — lalu buka PowerShell baru |
| **eSpeak NG** (Phase 7, suara) | 1.51+ | installer `.msi` dari https://github.com/espeak-ng/espeak-ng/releases (folder bawaan `C:\Program Files\eSpeak NG` terdeteksi otomatis) |

Catatan:
- **Python 3.12** tidak perlu diinstal manual: `uv sync --python 3.12` mengunduhnya otomatis.
- Docker Desktop membutuhkan WSL2. Jika diminta, jalankan `wsl --install` lalu restart.
- Batasi RAM Docker agar PC tetap ringan: Docker Desktop → Settings → Resources (mis. 4 GB).
  PostgreSQL dan Redis di `docker-compose.yml` sudah dibatasi masing-masing 1 GB dan 384 MB.
- FFmpeg & eSpeak NG dibutuhkan untuk produksi video (Phase 7). Cek: `ffmpeg -version`. Tanpa eSpeak NG suara memakai
  MOCK (nada, bukan ucapan) dan QC memberi peringatan. Bila `ffmpeg` tidak di PATH, isi `FFMPEG_PATH` di `.env`.
- **Sudah punya `.env` dari fase sebelumnya?** Ubah `TTS_PROVIDER=mock` menjadi `TTS_PROVIDER=auto` agar suara eSpeak NG dipakai.

## 2. Setup sekali

Buka PowerShell di folder repository:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1
```

Skrip ini: membuat `.env` dari `.env.example` dan mengisi `JWT_SECRET`/`ENCRYPTION_KEY` acak, menginstal
dependency Python dan frontend, menjalankan PostgreSQL + Redis di Docker, menjalankan migrasi database, lalu
menanyakan username, email, dan password **Human Manager** pertama (bila belum ada akun).

Langkah manual yang setara:

```powershell
uv run --no-project --python 3.12 python scripts\tools\ensure_secrets.py
```

```powershell
uv sync --python 3.12
```

```powershell
cd apps\web; npm install; cd ..\..
```

```powershell
docker compose up -d --wait
```

```powershell
uv run alembic upgrade head
```

```powershell
uv run python -m backend.app.cli setup-manager
```

Akun dibuat otomatis: username `admin` dengan **password acak** (bukan password tetap). Password tampil sekali di
terminal dan disimpan di `manager-login.txt` (root repository, izin `600`, tidak di-commit). Ganti password setelah
login pertama (menu **Akun → Ganti password**), lalu hapus file itu.

Membuat akun Manager tambahan / manual:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\create-manager.ps1 -Username budi -Email budi@example.com
```

## 3. Menjalankan aplikasi

Pastikan Docker Desktop menyala. Buka tiga jendela PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\start-backend.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\start-worker.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\start-frontend.ps1
```

- Dashboard: http://127.0.0.1:5173 — login dengan akun Manager.
- API docs (Swagger): http://127.0.0.1:8000/api/docs
- Worker Celery (jendela kedua) menjalankan pekerjaan AI Employee; di Windows memakai `--pool=solo`. Tanpa worker,
  run tetap "Antre". Alternatif tanpa worker terpisah: `ORCHESTRATOR_QUEUE=thread` di `.env`.
- Health check publik: http://127.0.0.1:8000/api/v1/health/ready (detail lengkap ada di dashboard setelah login)

Saat backend pertama kali berjalan, folder `brain\` (vault Brain) dan `storage\` dibuat otomatis.

**Approval & Publishing (Phase 8):** video lulus QC masuk **Approval Center**. Upload otomatis dimatikan secara bawaan
(`PUBLISHING_ENABLED=false`) — Manual Publishing tetap bisa dipakai. Untuk mencoba alur upload tanpa akun sungguhan:
Publishing Center → **Hubungkan akun MOCK (uji)** → Mode **API otomatis**, lalu `PUBLISHING_ENABLED=true` di `.env`
dan restart backend + worker. YouTube sungguhan: ikuti [PUBLISHING.md](PUBLISHING.md) (OAuth Google). Setelah
`git pull`, jalankan ulang setup (atau `uv sync` + `uv run alembic upgrade head`) agar migrasi `0008` dan dependency
`cryptography` terpasang.

**Website & Startup (Phase 9):** menu **Website & Startup** (`/studio`). Buat misi dari template *Website + Growth*
atau *Startup Builder* di Mission Center, approve rencana, lalu buat proyek di Studio. Kode MVP startup di-commit ke
repository git lokal dan dites dengan Node.js (`node --test`; instal Node.js LTS — sudah dibutuhkan untuk dashboard).
Deploy sungguhan ke Netlify: isi `NETLIFY_AUTH_TOKEN` di `.env` lalu restart backend; tanpa token, deploy memakai MOCK
atau manual (unduh ZIP). Lihat [WEBSITE_STARTUP.md](WEBSITE_STARTUP.md). Setelah `git pull`, jalankan
`uv run alembic upgrade head` (migrasi `0009`).

## 4. Membuka Brain di Obsidian

1. Buka Obsidian → **Open folder as vault**.
2. Pilih folder `brain` di dalam repository.
3. Catatan pengantar ada di `00-company/README.md`.

Vault dibuat otomatis saat backend pertama kali berjalan, lengkap dengan riwayat versi Git (karena itu `git` wajib terpasang). Perubahan dari Obsidian terindeks otomatis setiap 30 detik, atau seketika lewat tombol **Sinkronkan** di Brain Explorer. Jangan menulis API key/password di catatan. Panduan lengkap: [BRAIN_DESIGN.md](BRAIN_DESIGN.md#membuka-vault-di-obsidian).

Folder `brain` tidak ikut di-commit ke repository kode.

## 5. Menjalankan tes

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\run-tests.ps1
```

Tes E2E membutuhkan backend berjalan dan kredensial Manager:

```powershell
$env:AICOS_E2E_USER="budi"; $env:AICOS_E2E_PASSWORD="password-anda"
```

Sekali sebelum tes E2E pertama, instal browser Playwright:

```powershell
cd apps\web; npx playwright install chromium; cd ..\..
```

## 6. Menghentikan

- Backend/frontend: `Ctrl+C` di jendelanya.
- Database & Redis: `docker compose stop` (data tetap tersimpan di volume Docker).

## 7. Masalah umum

| Gejala | Penyebab & solusi |
|---|---|
| Dashboard: "Backend tidak dapat dihubungi" | Backend belum jalan. Jalankan `start-backend.ps1`. |
| Database/Redis **MATI** | Docker Desktop belum menyala atau container berhenti: `docker compose up -d --wait`. |
| Port 5432/6379 sudah dipakai | Ada PostgreSQL/Redis lain. Ubah `POSTGRES_PORT`/`REDIS_PORT` dan URL terkait di `.env`. |
| Database **PERINGATAN: pgvector belum aktif** | Jalankan `uv run alembic upgrade head`. |
| Skrip `.ps1` diblokir | Jalankan dengan `powershell -ExecutionPolicy Bypass -File ...` seperti contoh. |
| Lupa password Manager | `uv run python -m backend.app.cli reset-password --username budi` |
| Akun terkunci karena salah password | Tunggu 15 menit atau `uv run python -m backend.app.cli unlock --username budi` |
| Login hilang setiap backend restart | `JWT_SECRET` kosong. Jalankan `uv run --no-project python scripts\tools\ensure_secrets.py`. |
| Produksi video gagal: "FFmpeg/ffprobe tidak ditemukan" | `winget install Gyan.FFmpeg`, buka PowerShell baru, restart worker, lalu **Retry** run di Production Monitor. |
| Suara video berupa nada / label MOCK | eSpeak NG belum terpasang atau `.env` berisi `TTS_PROVIDER=mock`. Pasang eSpeak NG, set `TTS_PROVIDER=auto`, restart backend & worker, lalu Produksi ulang. |
| Aplikasi menolak start: `REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD terkunci` | Nilai keamanan terkunci diubah di `.env`. Kembalikan ke `true` / `ALLOW_UNAPPROVED_PUBLISH=false`. |

> Catatan: skrip PowerShell ditulis untuk Windows tetapi pengujian dilakukan di Linux
> (perintah yang sama di dalamnya: `uv`, `npm`, `docker compose`, `alembic`). Laporkan bila ada langkah yang gagal di Windows.
