# Linux Setup

Panduan menjalankan AI Company OS di Linux desktop/laptop (Ubuntu 22.04+/Debian 12+, Fedora 39+, Arch, atau
distribusi lain dengan systemd). Diuji di **Ubuntu 24.04**.

## 1. Prasyarat

| Software | Versi | Keterangan |
|---|---|---|
| Git, make, curl | apa saja | biasanya sudah terpasang |
| Docker Engine + plugin Compose | terbaru | untuk PostgreSQL + Redis |
| uv | terbaru | pengelola Python; mengunduh Python 3.12 otomatis |
| Node.js | 22 LTS (minimal 20) | untuk dashboard |
| Obsidian (opsional) | terbaru | membuka vault Brain (AppImage / Flatpak / .deb) |
| **FFmpeg** + **eSpeak NG** | dari distro | Phase 7: render video & suara narasi lokal gratis |

### Ubuntu / Debian

```bash
sudo apt update && sudo apt install -y git make curl ca-certificates ffmpeg espeak-ng
```

Docker Engine (repository resmi Docker):

```bash
curl -fsSL https://get.docker.com | sudo sh
```

Izinkan user Anda memakai Docker tanpa `sudo` (lalu **logout & login ulang**):

```bash
sudo usermod -aG docker $USER
```

Node.js 22 (NodeSource):

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs
```

### Fedora

```bash
sudo dnf install -y git make curl ffmpeg-free espeak-ng nodejs22 docker-ce docker-ce-cli containerd.io docker-compose-plugin
```

(Tambahkan repository Docker untuk Fedora terlebih dahulu sesuai https://docs.docker.com/engine/install/fedora/.)

```bash
sudo systemctl enable --now docker && sudo usermod -aG docker $USER
```

### Arch

```bash
sudo pacman -S --needed git make curl ffmpeg espeak-ng nodejs npm docker docker-compose
```

```bash
sudo systemctl enable --now docker && sudo usermod -aG docker $USER
```

### uv (semua distro)

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Buka terminal baru setelah instalasi agar `uv` ada di `PATH`. Cek semuanya:

```bash
docker compose version && uv --version && node -v && ffmpeg -version | head -1 && espeak-ng --version
```

**Sudah punya `.env` dari fase sebelumnya?** Ubah `TTS_PROVIDER=mock` menjadi `TTS_PROVIDER=auto` agar suara eSpeak NG dipakai.

## 2. Setup sekali

Dari folder repository:

```bash
make setup
```

(`make setup` = `scripts/linux/setup.sh`.) Skrip ini:

1. Memeriksa prasyarat dan akses Docker.
2. Membuat `.env` dari `.env.example` dan mengisi `JWT_SECRET` / `ENCRYPTION_KEY` acak (file diberi izin `600`).
3. Menginstal dependency Python (`uv sync`) dan frontend (`npm ci`).
4. Menjalankan PostgreSQL + pgvector dan Redis di Docker (hanya di `127.0.0.1`).
5. Menjalankan migrasi database.
6. Bila belum ada akun, membuat akun **Human Manager** pertama secara otomatis.

Akun dibuat otomatis: username `admin` dengan **password acak** (bukan password tetap). Password tampil sekali di
terminal dan disimpan di `manager-login.txt` (root repository, izin `600`, tidak di-commit). Ganti password setelah
login pertama (menu **Akun → Ganti password**), lalu hapus file itu.
Ingin mengisi sendiri username/password? Jalankan `make manager` sebelum setup (atau saat belum ada akun).

Membuat akun Manager secara manual:

```bash
scripts/linux/create-manager.sh --username budi --email budi@example.com --full-name "Budi"
```

## 3. Menjalankan aplikasi

Semua sekaligus (infrastruktur + backend + worker Celery + frontend, `Ctrl+C` untuk berhenti):

```bash
make dev
```

Atau terpisah di tiga terminal:

```bash
make backend
```

```bash
make worker
```

```bash
make frontend
```

- Dashboard: http://127.0.0.1:5173 — login dengan akun Manager.
- API docs: http://127.0.0.1:8000/api/docs
- Worker menjalankan pekerjaan AI Employee. Tanpa worker, run tetap "Antre" (Production Monitor menampilkan
  "tidak ada worker"). Alternatif tanpa worker terpisah: `ORCHESTRATOR_QUEUE=thread` di `.env`.

Daftar semua perintah:

```bash
make help
```

**Approval & Publishing (Phase 8):** video lulus QC masuk **Approval Center**. Upload otomatis dimatikan secara bawaan
(`PUBLISHING_ENABLED=false`) — Manual Publishing tetap bisa dipakai. Untuk mencoba alur upload tanpa akun sungguhan:
Publishing Center → **Hubungkan akun MOCK (uji)** → Mode **API otomatis**, lalu `PUBLISHING_ENABLED=true` di `.env`
dan restart backend + worker. YouTube sungguhan: ikuti [PUBLISHING.md](PUBLISHING.md) (OAuth Google). Setelah
`git pull`, jalankan `uv sync` dan `uv run alembic upgrade head` (migrasi `0008`, dependency `cryptography`).

**Website & Startup (Phase 9):** menu **Website & Startup** (`/studio`). Buat misi dari template *Website + Growth*
atau *Startup Builder* di Mission Center, approve rencana, lalu buat proyek di Studio. Kode MVP startup di-commit ke
repository git lokal dan dites dengan Node.js (`node --test`; instal Node.js LTS — sudah dibutuhkan untuk dashboard).
Deploy sungguhan ke Netlify: isi `NETLIFY_AUTH_TOKEN` di `.env` lalu restart backend; tanpa token, deploy memakai MOCK
atau manual (unduh ZIP). Lihat [WEBSITE_STARTUP.md](WEBSITE_STARTUP.md). Setelah `git pull`, jalankan
`uv run alembic upgrade head` (migrasi `0009`).


### Membuka dashboard dari komputer lain (LAN)

Bawaan dashboard hanya bisa dibuka di server itu sendiri (`127.0.0.1`). Untuk membukanya dari komputer lain di jaringan
lokal, isi `WEB_HOST=0.0.0.0` di `.env`, jalankan ulang `make dev`, lalu buka `http://<IP-server>:5173` (alamatnya
ditampilkan saat `make dev` mulai). Bila memakai firewall: `sudo ufw allow 5173/tcp`. API (port 8000) tetap hanya
lokal dan diakses lewat proxy dashboard. Gunakan hanya di jaringan tepercaya: koneksi HTTP tidak terenkripsi.

## 4. Membuka Brain di Obsidian

Obsidian → **Open folder as vault** → pilih folder `brain` di dalam repository.

Vault dibuat otomatis saat backend pertama kali berjalan, lengkap dengan riwayat versi Git (karena itu `git` wajib terpasang). Perubahan dari Obsidian terindeks otomatis setiap 30 detik, atau seketika lewat tombol **Sinkronkan** di Brain Explorer. Jangan menulis API key/password di catatan. Panduan lengkap: [BRAIN_DESIGN.md](BRAIN_DESIGN.md#membuka-vault-di-obsidian).

## 5. Tes

```bash
make test-backend
```

```bash
make test-frontend
```

Semua tes termasuk E2E (backend harus berjalan; browser Playwright diinstal sekali dengan `cd apps/web && npx playwright install --with-deps chromium`):

```bash
AICOS_E2E_USER=budi AICOS_E2E_PASSWORD='password-anda' make test
```

## 6. Menghentikan

```bash
make stop
```

Data database tetap tersimpan di volume Docker `ai-company-os_postgres_data`.

## 7. Masalah umum

| Gejala | Solusi |
|---|---|
| `permission denied ... docker.sock` | User belum di grup `docker`: `sudo usermod -aG docker $USER`, lalu logout/login (atau `newgrp docker`). |
| `Cannot connect to the Docker daemon` | `sudo systemctl start docker` |
| Port 5432/6379 sudah dipakai (PostgreSQL/Redis bawaan distro) | Hentikan service itu (`sudo systemctl stop postgresql redis-server`) atau ubah `POSTGRES_PORT`/`REDIS_PORT` serta URL terkait di `.env`. |
| `uv: command not found` setelah instal | Buka terminal baru atau jalankan `source ~/.local/bin/env`. |
| Lupa password Manager | `uv run python -m backend.app.cli reset-password --username budi` |
| Akun terkunci karena salah password | Tunggu 15 menit atau `uv run python -m backend.app.cli unlock --username budi` |
| Login hilang setelah backend restart | `JWT_SECRET` kosong di `.env`. Jalankan `python3 scripts/tools/ensure_secrets.py`. |
| Produksi video gagal: "FFmpeg/ffprobe tidak ditemukan" | `sudo apt install ffmpeg` (Fedora: `ffmpeg-free`), restart worker (`make worker`), lalu **Retry** run di Production Monitor. |
| Suara video berupa nada / label MOCK | `sudo apt install espeak-ng` dan pastikan `.env` berisi `TTS_PROVIDER=auto`; restart backend & worker, lalu Produksi ulang. |
| Playwright gagal: library browser tidak ada | `cd apps/web && npx playwright install --with-deps chromium` |

## 8. Aplikasi desktop Linux

Aplikasi desktop (Tauri 2) dijadwalkan di Phase 10 dan akan menghasilkan paket **.deb** dan **AppImage** untuk Linux,
selain installer Windows. Sampai itu, gunakan dashboard web di browser.
