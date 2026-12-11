# AI Company OS

**Sistem operasi perusahaan berbasis AI.** Satu tim karyawan AI (AI Employees) bekerja mengerjakan **Misi**:
produksi video pendek, membangun website & startup, promosi, dan lain-lain. Anda sebagai **Human Manager**
memegang kendali penuh. Setiap upload, posting, dan deploy publik **wajib direview dan disetujui Manager**.
Aturan ini terkunci dan tidak bisa dimatikan dari aplikasi.

> **Status:** versi **1.0.0**. Phase 10 (fase terakhir) selesai. Berjalan di **Linux dan Windows**, dari browser
> atau sebagai aplikasi desktop (Tauri). Riwayat per fase: [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md).

| AI Office v3 — Meeting Room | Brain Graph View |
|---|---|
| ![Rapat](docs/images/phase10-office-meeting.png) | ![Graph](docs/images/phase10-brain-graph.png) |
| **Finance & Budget** | **Analytics Center** |
| ![Finance](docs/images/phase10-finance.png) | ![Analytics](docs/images/phase10-analytics.png) |

---

## Daftar isi

1. [Apa yang bisa dilakukan](#apa-yang-bisa-dilakukan)
2. [Prinsip keamanan](#prinsip-keamanan)
3. [Teknologi](#teknologi)
4. [Kebutuhan sistem](#kebutuhan-sistem)
5. [Instalasi di Linux](#instalasi-di-linux)
6. [Instalasi di Windows](#instalasi-di-windows)
7. [Penggunaan pertama](#penggunaan-pertama)
8. [Provider AI (MOCK, Claude, Gemini, Ollama)](#provider-ai)
9. [Konfigurasi `.env`](#konfigurasi-env)
10. [Aplikasi desktop](#aplikasi-desktop)
11. [Brain & Obsidian](#brain--obsidian)
12. [Menjalankan tes](#menjalankan-tes)
13. [Backup & restore](#backup--restore)
14. [Struktur folder](#struktur-folder)
15. [Keterbatasan yang diketahui](#keterbatasan-yang-diketahui)
16. [Pemecahan masalah](#pemecahan-masalah)
17. [Dokumentasi lengkap](#dokumentasi-lengkap)

---

## Apa yang bisa dilakukan

### Manajemen perusahaan & misi
- **Executive Dashboard**: angka nyata dari database, seperti misi aktif, biaya, konten, dan approval yang menunggu.
- **Mission Center**: membuat misi dari template, dengan KPI, anggaran, dan status. **Mission Switcher** dipakai
  untuk berpindah misi.
- **Mission Builder (AI CEO)**: AI menyusun rencana tim dan tugas, lalu Manager menyetujui sebelum dijalankan.
- **Employee Center**: karyawan AI dengan peran, provider, dan model masing-masing. Ada **Agent Template Library**
  yang bisa diekspor dan diimpor dalam format YAML/JSON.

### Runtime agent
- Agent dijalankan dengan **LangGraph** dan checkpoint, antrean **Celery**, retry otomatis, pause/resume, dan
  handoff antarkaryawan.
- **Policy Engine** membagi risiko ke level R0–R5:

  | Level | Contoh | Mode bawaan |
  |---|---|---|
  | R0 Read | riset, membaca | otomatis |
  | R1 Internal Write | naskah, kode, render | otomatis |
  | R2 Spend | memanggil API berbayar | otomatis (dibatasi Budget) |
  | **R3 Publish** | upload, posting, deploy | **wajib approval — terkunci** |
  | R4 External Communication | email, DM, balas komentar | butuh approval |
  | **R5 Critical** | pembayaran, akun, domain, hapus data | **wajib approval — terkunci** |

- **Kill Switch** global dan per misi menghentikan semua pekerjaan seketika.

### AI Office (kantor virtual)
- Kantor real-time lewat WebSocket. Avatar karyawan bergerak sesuai status kerjanya.
- **Talk to Employee**: Anda bisa mengobrol langsung dengan karyawan AI.
- **Meeting Room**: rapat AI dengan notulen yang disimpan ke Brain. Keputusan berisiko masuk Approval Center.
- **Daily Standup**: disusun dari data nyata, bukan dikarang LLM.
- **Office Editor** untuk menata ruangan, dan **Replay** untuk memutar ulang aktivitas hingga 7 hari ke belakang.
- **Production Monitor** dan **Workflow Studio** untuk memantau alur kerja.

### Content Factory (video pendek)
- Tim AI memproduksi video vertikal 9:16 (1080×1920): cek fakta, naskah, suara lokal (eSpeak NG/Piper),
  visual orisinal, subtitle, render FFmpeg, QC berbobot, dan metadata per platform.
- Hasil bisa ditonton dan diunduh di **Content & Asset Library**.

### Approval & Publishing
- **Approval Center**: Review Package berisi video, tanda waktu, checklist wajib, dan metadata yang bisa diedit.
  Pilihan keputusannya Setujui, Revisi, atau Tolak.
- Approval terikat **hash SHA-256** video dan metadata. Jika file berubah setelah disetujui, approval batal.
  Approval juga punya masa kedaluwarsa.
- **Publishing Center** mengatur jadwal, batas harian, dan jendela waktu, dengan pilihan:
  - **OAuth YouTube resmi**
  - **Manual Publishing Mode** (Anda upload sendiri)
  - adapter **MOCK** untuk uji

### Website & Startup Studio
- Tim AI membangun situs statis lengkap dengan SEO (sitemap, RSS, Open Graph). Artikel hanya ditulis dari fakta
  yang punya sumber.
- Dokumen startup: riset pasar, validasi, business plan, PRD, dan pitch.
- Kode MVP disimpan di repository git dan diuji dengan `node --test`.
- Deploy lewat **Netlify API resmi**, manual, atau MOCK. Selalu setelah approval yang terikat hash bundle situs.

### Brain (otak perusahaan)
- Vault Markdown yang **kompatibel dengan Obsidian**, dengan riwayat versi Git.
- Pencarian keyword dan semantik, **Context Builder** untuk agent, dan secret scanner yang menolak catatan berisi
  rahasia.
- **Brain Explorer**: Graph View, Ask the Brain, Agent Mind View, Memory Inbox, Pin/Lock/Arsip, Timeline, dan
  Export ZIP.
- **Brain Keeper** membuat laporan kesehatan vault (misalnya tautan putus) setiap hari atau saat dijalankan manual.

### Keuangan, analitik, dan operasional
- **Finance & Budget**: setiap panggilan berbayar dicatat. Batas biaya global, per misi, dan per karyawan dicek
  *sebelum* pekerjaan dimulai.
- **Analytics Center**: metrik dari data nyata. Laporan mingguan masuk ke Brain (`05-learnings`).
- **Monitoring & Backup**: penggunaan storage, kuota, pembersihan file sementara, retensi (dengan konfirmasi
  Manager), dan backup terjadwal database + vault.
- **Integrations & Tools**: status koneksi tiap layanan apa adanya.

### Pengguna & keamanan akun
- Login Manager dengan JWT dan sesi, refresh token di cookie `httpOnly`, dan penguncian akun setelah gagal login
  berulang.
- Peran: **manager** (akses penuh), **operator**, dan **viewer** (hanya melihat dashboard).
- **Audit log append-only**: semua aksi penting tercatat dan tidak bisa diubah.

---

## Prinsip keamanan

- **API key hanya di backend**: di `.env`, atau diisi dari Settings dan disimpan terenkripsi. Key tidak pernah ada di
  frontend, aplikasi desktop, atau variabel `VITE_`, dan tidak pernah dikirim balik ke dashboard.
  Rahasia disensor di log dan tidak pernah dikirim ke browser.
- **Tidak ada upload tanpa persetujuan.** Ketiga pengaturan berikut terkunci:
  - `REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=true`
  - `ALLOW_UNAPPROVED_PUBLISH=false`
  - `BRAIN_REQUIRE_REVIEW_FOR_POLICY_NOTES=true`

  Level R3/R5 dijaga tiga lapis: API, service, dan constraint database.
- **Hanya API/OAuth resmi.** Tidak ada otomasi browser atau scraping akun.
- **Mode MOCK selalu diberi label "MOCK"**, sehingga hasil tiruan tidak pernah tampil seolah-olah hasil nyata.
- **Biaya tidak pernah tercatat 0 diam-diam.** Model berbayar yang belum punya harga ditolak.
- **Tidak ada password bawaan yang sama untuk semua orang.** Setup membuat akun `admin` dengan password acak yang unik
  untuk instalasi Anda.

Rincian: [docs/SECURITY.md](docs/SECURITY.md) · [docs/POLICY_AND_AUTONOMY.md](docs/POLICY_AND_AUTONOMY.md).

---

## Teknologi

| Bagian | Teknologi |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic Settings |
| Database | PostgreSQL 16 + pgvector (lewat Docker) |
| Antrean & cache | Redis 7, Celery |
| Agent | LangGraph |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, Zustand |
| Desktop | Tauri 2 |
| Media | FFmpeg, eSpeak NG / Piper (TTS lokal), Pillow |
| Paket Python | `uv` |
| Tes | pytest, ruff, Vitest, Playwright |

---

## Kebutuhan sistem

| Komponen | Keterangan |
|---|---|
| **Docker** | Docker Desktop (Windows) atau Docker Engine + Compose (Linux), untuk PostgreSQL & Redis |
| **uv** | Pengelola paket Python. Pasang dulu (lihat panduan setup); Python 3.12 lalu diunduh otomatis oleh `uv` |
| **Node.js 20+** | Untuk dashboard |
| **git** | Wajib (riwayat versi Brain, repository MVP) |
| **FFmpeg + eSpeak NG** | Wajib untuk produksi video. Tanpa keduanya, fitur video tidak berjalan |

---

## Instalasi di Linux

Panduan lengkap: [docs/LINUX_SETUP.md](docs/LINUX_SETUP.md).

1. Pasang alat media (Ubuntu/Debian):

   ```bash
   sudo apt install ffmpeg espeak-ng
   ```

2. Setup sekali. Perintah ini memasang dependency, membuat `.env` dengan rahasia acak, menyalakan PostgreSQL/Redis,
   menjalankan migrasi, lalu **membuat akun Manager otomatis**:

   ```bash
   make setup
   ```

3. Jalankan semuanya (database, backend, worker, frontend). Tekan Ctrl+C untuk berhenti:

   ```bash
   make dev
   ```

Perintah `make` lain:

| Perintah | Fungsi |
|---|---|
| `make help` | Daftar semua perintah |
| `make infra` / `make stop` | Nyalakan / hentikan PostgreSQL + Redis |
| `make backend` · `make worker` · `make frontend` | Jalankan satu bagian saja |
| `make migrate` | Jalankan migrasi database |
| `make manager` | Buat akun Manager pertama sendiri (isi username & password manual) |
| `make users` | Lihat daftar user |
| `make test` | Semua tes (lint, backend, frontend, build, E2E) |
| `make build` | Build frontend produksi |

---

## Instalasi di Windows

Panduan lengkap: [docs/WINDOWS_SETUP.md](docs/WINDOWS_SETUP.md).

1. Pasang **Docker Desktop**, **Git**, **Node.js 20+**, dan **uv**.
2. Pasang FFmpeg:

   ```powershell
   winget install Gyan.FFmpeg
   ```

   Lalu pasang **eSpeak NG** dari installer `.msi` di halaman GitHub espeak-ng.
3. Di PowerShell, dari folder repository, jalankan setup sekali:

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1
   ```

4. Jalankan tiap perintah berikut di **jendela PowerShell terpisah**:

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\windows\start-backend.ps1
   ```

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\windows\start-worker.ps1
   ```

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\windows\start-frontend.ps1
   ```

   Worker wajib berjalan, karena worker yang menjalankan pekerjaan karyawan AI.

---

## Penggunaan pertama

1. Buka **http://127.0.0.1:5173** dan login dengan username `admin` serta password yang tampil di akhir setup
   (juga tersimpan di file `manager-login.txt`). Setelah masuk, ganti password di menu **Akun → Ganti password**,
   lalu hapus file `manager-login.txt`.
   Dokumentasi API interaktif ada di **http://127.0.0.1:8000/api/docs**.
2. **Mission Center** → buat misi dari template (misalnya konten video atau website), lalu isi KPI dan anggaran.
3. **Mission Builder** → AI CEO menyusun rencana. Periksa, lalu setujui.
4. **AI Office** / **Production Monitor** → pantau tim bekerja. Anda bisa mengobrol dengan karyawan lewat
   *Talk to Employee*.
5. **Approval Center** → tonton hasilnya, centang checklist, lalu pilih Setujui, Revisi, atau Tolak.
6. **Publishing Center** → jadwalkan upload. Hubungkan YouTube lewat OAuth resmi, atau pakai Manual Publishing Mode.
7. **Finance** dan **Analytics** → pantau biaya dan hasil.

Awalnya semua karyawan memakai provider **MOCK**: gratis dan tanpa koneksi ke layanan nyata. Hasilnya berupa
template dan diberi label MOCK. Untuk hasil AI sungguhan, lihat bagian berikut.

---

## Provider AI

Provider dipilih **per karyawan** di halaman **AI Employees**. Status tiap provider terlihat di halaman
**Integrations**.

| Provider | Biaya | Yang perlu diisi di `.env` backend |
|---|---|---|
| `mock` / `mock-alt` | Gratis, hasil tiruan berlabel **MOCK** | — |
| `anthropic` (Claude) | Berbayar per token, tercatat di Finance | `ANTHROPIC_API_KEY` |
| `gemini` (Google) | Berbayar per token, tercatat di Finance | `GEMINI_API_KEY` dan `GEMINI_PRICES` |
| `ollama` (lokal) | Gratis, jalan di komputer Anda | `OLLAMA_BASE_URL` (server Ollama harus berjalan) |

**Cara termudah — dari dashboard (Settings › Provider AI):**

![Settings › Provider AI](docs/images/settings-ai-providers.png)

1. Login sebagai Manager, buka **Settings**, lalu kartu **Provider AI — API key & model**.
2. Tempel API key (Gemini / Claude), atau isi URL server Ollama.
3. Klik **Test & deteksi model**. Aplikasi meminta daftar model ke provider (gratis, tanpa token) dan menampilkan model
   yang bisa dipakai. Kalau key salah, pesan errornya langsung muncul.
4. Klik **Simpan key**. Key disimpan **terenkripsi** di backend dan tidak pernah dikirim balik ke dashboard (hanya 4
   karakter terakhir yang tampil).
5. Untuk Gemini: isi harga per 1 juta token untuk model yang akan dipakai (klik *isi harga* di samping model).
6. Di **AI Employees**, pilih provider dan model. Model yang terdeteksi muncul sebagai pilihan.

Nilai dari Settings mengalahkan `.env`. Kalau key di Settings dihapus, nilai di `.env` berlaku lagi.

**Alternatif — lewat `.env` (contoh Gemini):**

1. Buat API key di Google AI Studio.
2. Isi `.env` backend. Ambil harga dari halaman harga resmi Google, dalam USD per 1 juta token, format
   `[input, output]`:

   ```
   GEMINI_API_KEY=<key Anda>
   GEMINI_PRICES={"<nama-model>": [<harga input>, <harga output>]}
   ```

3. Restart backend dan worker.
4. Di **AI Employees**, ubah provider karyawan menjadi `gemini` dan isi nama model yang sama dengan di
   `GEMINI_PRICES`.

Model yang belum punya harga akan ditolak, supaya biaya tidak tercatat 0 tanpa Anda sadari. Untuk Gemini dan
Ollama, nama model wajib diisi.

Status `CONFIGURED` hanya berarti key sudah ada. Aplikasi **tidak** menguji key secara otomatis, supaya tidak ada
biaya tersembunyi.

---

## Konfigurasi `.env`

Saat setup, `.env` dibuat dari `.env.example`. **Jangan pernah commit `.env` ke Git.** Variabel penting:

| Variabel | Fungsi |
|---|---|
| `DATABASE_URL`, `REDIS_URL` | Koneksi database & Redis |
| `JWT_SECRET`, `ENCRYPTION_KEY` | Diisi otomatis dengan nilai acak oleh setup. Wajib untuk staging/production |
| `AUTH_COOKIE_SECURE` | Wajib `true` bila memakai HTTPS |
| `AI_PROVIDER`, `ANTHROPIC_*`, `GEMINI_*`, `OLLAMA_BASE_URL` | Provider AI (lihat bagian sebelumnya) |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_OUTPUT_TOKENS` | Batas per panggilan AI |
| `TTS_PROVIDER`, `TTS_PIPER_MODEL` | Suara lokal (eSpeak NG / Piper) |
| `BRAIN_VAULT_PATH` | Lokasi vault Brain (bawaan `./brain`) |
| `PUBLISHING_ENABLED` | Mengaktifkan penjadwal publishing |
| `SERVE_FRONTEND` | Backend ikut menyajikan dashboard (dipakai aplikasi desktop) |
| `WEB_HOST` | `0.0.0.0` agar dashboard bisa dibuka dari komputer lain di jaringan lokal (bawaan hanya komputer ini) |

Daftar lengkap beserta nilai bawaan dan batasnya: [docs/ENVIRONMENT_CONFIGURATION.md](docs/ENVIRONMENT_CONFIGURATION.md).

---

## Aplikasi desktop

Aplikasi desktop (Tauri 2) adalah jendela native yang membuka dashboard dari backend Anda. Backend, PostgreSQL,
dan Redis **tidak** dibundel. Ketiganya tetap dipasang lewat skrip setup dan berjalan terpisah, di komputer yang
sama atau di server.

- Linux: paket `.deb` sudah dibangun, dipasang, dan dijalankan dalam pengujian.
- Windows: installer NSIS/MSI dibangun lewat GitHub Actions.

Tidak ada API key di aplikasi desktop. Cara build dan detailnya: [apps/desktop/README.md](apps/desktop/README.md).

---

## Brain & Obsidian

Brain disimpan di folder `brain/`. Folder ini bisa dibuka langsung di **Obsidian** lewat *Open folder as vault*.
Sinkronisasinya dua arah:
- Perubahan dari Obsidian dibaca dan diindeks ulang oleh aplikasi.
- Perubahan dari aplikasi tercatat di riwayat Git vault.

Catatan kebijakan (policy/playbook) yang ditulis AI selalu menunggu review Manager.

Panduan: [docs/BRAIN_DESIGN.md](docs/BRAIN_DESIGN.md#membuka-vault-di-obsidian).

---

## Menjalankan tes

Linux:

```bash
make test
```

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\run-tests.ps1
```

Saat ini ada 277 tes backend, 86 tes frontend (Vitest), dan 11 tes E2E (Playwright).
- Tes backend memakai database terpisah (`ai_company_os_test`), jadi data Anda tidak tersentuh.
- Tes E2E butuh backend dan worker yang berjalan, plus akun Manager di variabel `AICOS_E2E_USER` /
  `AICOS_E2E_PASSWORD`.

Rincian: [docs/TESTING.md](docs/TESTING.md).

---

## Backup & restore

- Buat backup dari halaman **Monitoring & Backup**, atau biarkan backup terjadwal berjalan.
- Isi backup: dump PostgreSQL dan salinan vault Brain dalam satu `.tar.gz`, dengan manifest SHA-256.
- Arsip disimpan di folder `backups/`. Hanya beberapa backup terbaru yang disimpan.

Langkah restore: [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md).

---

## Struktur folder

| Folder | Isi |
|---|---|
| `apps/web` | Dashboard React + TypeScript + Vite + Tailwind + Zustand |
| `apps/desktop` | Aplikasi desktop Tauri 2 |
| `backend` | FastAPI: API, konfigurasi, auth & RBAC, audit log, service, migrasi Alembic, CLI, tes |
| `ai_engine` | Orchestrator LangGraph, logika Content Factory dan Website/Startup |
| `workers` | Worker Celery |
| `brain_engine` | Vault Brain: catatan, wikilink, secret scanner, versi Git, chunking |
| `integrations` | Adapter provider (LLM: MOCK, Anthropic, Gemini, Ollama), alat media, hosting & publishing |
| `assets` | Font DejaVu (lisensi bebas) untuk visual & subtitle |
| `scripts/linux`, `scripts/windows`, `Makefile` | Skrip setup, menjalankan, dan tes |
| `infrastructure` | Docker, monitoring, deployment |
| `docs` | Dokumentasi |
| `storage` | File media lokal (tidak di-commit) |
| `brain` | Vault Brain lokal (tidak di-commit, dibuat otomatis) |
| `backups` | Arsip backup (tidak di-commit) |

---

## Keterbatasan yang diketahui

- Panggilan Claude dan Gemini **belum diuji dengan key asli**. Yang sudah diuji hanya respons tiruan.
- Provider embedding, pencarian web, gambar, dan video baru tersedia dalam mode MOCK. Naskah dan metadata yang
  memakai provider MOCK masih berupa template.
- Installer Windows belum dijalankan di Windows sungguhan, dan installer belum ditandatangani (code signing).
- Belum ada integrasi API resmi untuk X, LinkedIn, dan Meta. Belum ada analitik trafik eksternal.
- Backup belum dienkripsi.
- Penjadwal dirancang untuk satu instance backend. Multi-instance butuh kunci terdistribusi.

---

## Pemecahan masalah

| Masalah | Solusi |
|---|---|
| Lupa password `admin` / file `manager-login.txt` hilang | `uv run python -m backend.app.cli reset-password --username admin` |
| Lupa password Manager lain | `uv run python -m backend.app.cli reset-password --username manager` |
| Backend gagal konek database | Pastikan Docker menyala, lalu jalankan `make infra` (Linux) atau `docker compose up -d` |
| Tugas karyawan tidak jalan | Pastikan **worker** berjalan (`make worker` / `start-worker.ps1`), dan cek Kill Switch tidak aktif |
| Video gagal dirender | Pastikan `ffmpeg` dan `espeak-ng` terpasang dan ada di PATH |
| Provider berstatus `NOT_CONFIGURED` | Isi key di `.env` backend, lalu restart backend dan worker |
| "Model tanpa harga ditolak" | Tambahkan model itu ke `GEMINI_PRICES` (untuk Gemini) |
| Dashboard tidak bisa dibuka dari komputer lain (`ERR_CONNECTION_REFUSED`) | Bawaan hanya bisa dibuka dari server itu sendiri. Isi `WEB_HOST=0.0.0.0` di `.env`, jalankan ulang `make dev`, buka `http://<IP-server>:5173`, dan izinkan port 5173 di firewall (`sudo ufw allow 5173/tcp` bila memakai ufw) |
| Vite: `react-markdown` tidak ditemukan | Dependency frontend belum diperbarui setelah `git pull`. `make dev` sekarang menjalankan `npm ci` otomatis; manual: `cd apps/web && npm ci` |
| Semua sesi logout setelah restart | Isi `JWT_SECRET` di `.env` (setup mengisinya otomatis) |

---

## Dokumentasi lengkap

| Dokumen | Isi |
|---|---|
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Arsitektur dan daftar keputusan desain (ADR) |
| [LINUX_SETUP](docs/LINUX_SETUP.md) · [WINDOWS_SETUP](docs/WINDOWS_SETUP.md) | Instalasi per sistem operasi |
| [ENVIRONMENT_CONFIGURATION](docs/ENVIRONMENT_CONFIGURATION.md) | Semua variabel `.env` |
| [API_SPECIFICATION](docs/API_SPECIFICATION.md) | Daftar endpoint API |
| [DATABASE_DESIGN](docs/DATABASE_DESIGN.md) | Skema database |
| [BRAIN_DESIGN](docs/BRAIN_DESIGN.md) | Brain & Obsidian |
| [POLICY_AND_AUTONOMY](docs/POLICY_AND_AUTONOMY.md) | Policy Engine, level risiko, Kill Switch |
| [AI_OFFICE](docs/AI_OFFICE.md) | Kantor virtual |
| [MISSION_TEMPLATES](docs/MISSION_TEMPLATES.md) | Template misi |
| [CONTENT_FACTORY](docs/CONTENT_FACTORY.md) | Produksi video |
| [PUBLISHING](docs/PUBLISHING.md) | Approval & publishing |
| [WEBSITE_STARTUP](docs/WEBSITE_STARTUP.md) | Website & Startup Studio |
| [SECURITY](docs/SECURITY.md) | Keamanan |
| [TESTING](docs/TESTING.md) | Pengujian |
| [DEPLOYMENT](docs/DEPLOYMENT.md) | Deploy ke server |
| [BACKUP_RESTORE](docs/BACKUP_RESTORE.md) | Backup & restore |
| [DEVELOPMENT_ROADMAP](docs/DEVELOPMENT_ROADMAP.md) | Riwayat dan rencana pengembangan |

### Galeri

| Approval Center | Publishing Center |
|---|---|
| ![Approval](docs/images/phase8-approval.png) | ![Publishing](docs/images/phase8-publishing.png) |
| **Website & Startup Studio** | **Content & Asset Library** |
| ![Studio](docs/images/phase9-website-preview.png) | ![Library](docs/images/phase7-library.png) |
| **AI Office v2 (real-time)** | **Mission Builder** |
| ![AI Office](docs/images/phase6-office.png) | ![Mission Builder](docs/images/phase5-mission-builder.png) |
| **Monitoring & Backup** | **Integrations & Tools** |
| ![Monitoring](docs/images/phase10-monitoring.png) | ![Integrations](docs/images/phase10-integrations.png) |
| **Settings — Policy Engine** | **Brain Explorer** |
| ![Settings](docs/images/phase4-settings.png) | ![Brain](docs/images/phase3-brain-note.png) |
