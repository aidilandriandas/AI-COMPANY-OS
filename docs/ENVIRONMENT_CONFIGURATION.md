# Environment Configuration

Konfigurasi dibaca backend dari `.env` di root repository (salin dari `.env.example`). Variabel environment
sistem menimpa nilai di `.env`. Frontend **tidak** membaca `.env` ini; satu-satunya variabel frontend yang
dikenal adalah `VITE_API_BASE_URL` (opsional, bukan rahasia).

## Aturan

- Jangan commit `.env` (sudah di `.gitignore`).
- Jangan menaruh rahasia di variabel `VITE_*` — semuanya ikut ke bundle browser. Tes otomatis memeriksanya.
- Rahasia (`JWT_SECRET`, `ENCRYPTION_KEY`, `AI_API_KEY`) disimpan sebagai `SecretStr`, tidak tampil di
  `repr`, respons API, maupun log.

## Nilai terkunci

| Variabel | Wajib | Jika dilanggar |
|---|---|---|
| `REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD` | `true` | Aplikasi menolak start |
| `ALLOW_UNAPPROVED_PUBLISH` | `false` | Aplikasi menolak start |
| `AUTONOMY_DEFAULT_MODE` | `supervised` | Validasi gagal |
| `JWT_SECRET`, `ENCRYPTION_KEY` (staging/production) | ≥ 32 karakter acak | Aplikasi menolak start |
| `AUTH_COOKIE_SECURE` (staging/production) | `true` | Aplikasi menolak start |
| `BRAIN_REQUIRE_REVIEW_FOR_POLICY_NOTES` | `true` | Aplikasi menolak start |

Rahasia acak dibuat otomatis oleh skrip setup. Untuk membuatnya manual (Windows & Linux):

```bash
uv run --no-project python scripts/tools/ensure_secrets.py
```

Skrip hanya mengisi `JWT_SECRET`/`ENCRYPTION_KEY` yang kosong dan tidak pernah mencetak nilainya. Jika `JWT_SECRET`
kosong di development, backend memakai rahasia sementara (dengan peringatan di log) sehingga sesi hilang saat restart.

## Daftar variabel

| Kelompok | Variabel | Default | Keterangan |
|---|---|---|---|
| App | `APP_ENV` | `development` | `development`, `test`, `staging`, `production` |
| | `APP_TIMEZONE` / `APP_LANGUAGE` | `Asia/Makassar` / `id` | |
| | `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | |
| | `CORS_ORIGINS` | dev server + Tauri | Dipisah koma |
| Infra | `DATABASE_URL` | PostgreSQL lokal Docker | Driver `postgresql+psycopg://` |
| | `REDIS_URL` | `redis://127.0.0.1:6379/0` | |
| | `POSTGRES_*`, `REDIS_PORT` | lihat `.env.example` | Dipakai `docker-compose.yml` |
| | `HEALTH_CHECK_TIMEOUT_SECONDS` | `3` | |
| | `WEB_HOST` | `127.0.0.1` | Alamat dashboard dev (Vite). `0.0.0.0` = bisa dibuka dari komputer lain di LAN (`http://<IP-server>:5173`); API tetap hanya lokal, diakses lewat proxy Vite. Hanya untuk LAN tepercaya (HTTP tanpa enkripsi) |
| Auth | `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | 1–120 |
| | `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | 1–30 |
| | `LOGIN_MAX_FAILED_ATTEMPTS` / `LOGIN_LOCKOUT_MINUTES` | `5` / `15` | |
| | `PASSWORD_MIN_LENGTH` | `12` | 8–128 |
| | `AUTH_COOKIE_SECURE` | `false` | `true` wajib untuk HTTPS (staging/production) |
| Provider | `AI_PROVIDER`, `EMBEDDING_PROVIDER`, `SEARCH_PROVIDER`, `IMAGE_PROVIDER`, `VIDEO_PROVIDER` | `mock` | LLM: `mock` / `mock-alt` (MOCK), `anthropic`, `gemini`, `ollama`. Provider per karyawan diatur di halaman AI Employees. Embedding/search/image/video: hanya mock |
| | `AI_MODEL`, `AI_API_KEY` | kosong | `AI_API_KEY` dipakai sebagai key Anthropic bila `AI_PROVIDER=anthropic` dan `ANTHROPIC_API_KEY` kosong |
| | `ANTHROPIC_API_KEY` | kosong | Key Claude. **Rahasia, hanya `.env` backend** (disensor di log, tidak pernah ke frontend/`VITE_`) |
| | `ANTHROPIC_BASE_URL` | kosong | Opsional (proxy/gateway); kosong = API Anthropic |
| | `ANTHROPIC_EFFORT` | `medium` | `low`…`max`; kosong = default model |
| | `GEMINI_API_KEY` | kosong | Key Gemini (Google AI Studio). **Rahasia, hanya di backend**; bisa juga diisi dari Settings › Provider AI (disimpan terenkripsi, mengalahkan `.env`); `AI_API_KEY` dipakai bila `AI_PROVIDER=gemini` dan ini kosong |
| | `GEMINI_BASE_URL` | kosong | Opsional (proxy/gateway); kosong = Gemini Developer API |
| | `GEMINI_PRICES` | kosong | JSON `{"<model>": [input, output]}` dalam USD per 1 juta token, **diisi sendiri dari halaman harga resmi Google**. Model tanpa harga ditolak (biaya tidak pernah 0 diam-diam). Token "thinking" dihitung sebagai output |
| | `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Server Ollama lokal |
| | `LLM_TIMEOUT_SECONDS` / `LLM_MAX_OUTPUT_TOKENS` | `120` / `16000` | Per panggilan (5–900 dtk / 256–64000 token) |
| | `EMBEDDING_MODEL` | kosong | Untuk mock: kosong = `mock-hash-v1`. Mengganti nilai memicu re-index embedding bertahap |
| Brain | `BRAIN_VAULT_PATH` | `./brain` | Relatif terhadap root repository |
| | `BRAIN_GIT_VERSIONING` | `true` | Riwayat versi vault dengan Git (butuh `git` terpasang) |
| | `BRAIN_SYNC_WATCHER` / `BRAIN_SYNC_INTERVAL_SECONDS` | `true` / `30` | Pindai perubahan dari Obsidian berkala (5–3600 detik) |
| | `BRAIN_CONTEXT_MAX_TOKENS` | `8000` | Budget default Context Builder |
| | `BRAIN_MAX_NOTE_KB` | `1024` | Ukuran maksimum satu catatan |
| | `BRAIN_OBSIDIAN_VAULT_NAME` | kosong | Nama vault di Obsidian untuk tombol Open in Obsidian (kosong = nama folder) |
| | `BRAIN_REQUIRE_REVIEW_FOR_POLICY_NOTES` | `true` | Terkunci |
| Storage | `STORAGE_PATH` | `./storage` | |
| | `STORAGE_MAX_GB` | kosong | Kuota storage aplikasi; kosong = tanpa kuota |
| | `STORAGE_WARNING_FREE_GB` | `20` | Peringatan bila ruang disk kosong di bawah nilai ini |
| | `FFMPEG_PATH` | kosong | Kosong = cari `ffmpeg`/`ffprobe` di PATH. Isi path lengkap `ffmpeg(.exe)` bila tidak di PATH |
| | `STORAGE_PROVIDER` | `local` | |
| | `STORAGE_MAX_TEMP_GB`, `STORAGE_MAX_MISSION_GB` | kosong | Kuota temp dan per misi (versi baru ditolak `409` bila penuh) |
| | `STORAGE_TEMP_RETENTION_HOURS` | `24` | Umur file temp sebelum dibersihkan otomatis |
| | `STORAGE_RETENTION_DAYS` | `30` | Versi gagal/ditolak lebih tua dari ini jadi kandidat retensi (hapus tetap butuh konfirmasi) |
| Desktop (Phase 10) | `SERVE_FRONTEND` / `FRONTEND_DIST_PATH` | `true` / `apps/web/dist` | Backend menyajikan dashboard hasil build (satu origin, dipakai aplikasi desktop) |
| Backup (Phase 10) | `BACKUP_PATH` | `./backups` | Lokasi arsip backup |
| | `BACKUP_INTERVAL_HOURS` / `BACKUP_KEEP` | `24` / `7` | `0` = backup terjadwal mati; simpan N terbaru |
| | `BACKUP_PG_DOCKER_CONTAINER` | `aicos-postgres` | Dipakai bila `pg_dump` tidak ada di PATH |
| | `HOUSEKEEPING_INTERVAL_SECONDS` | `300` | Interval pemeriksaan job terjadwal |
| Content Factory | `TTS_PROVIDER` | `auto` | `auto` = Piper (bila `TTS_PIPER_MODEL` diisi) → eSpeak NG → MOCK; atau `piper` / `espeak` / `mock` (paksa). MOCK = nada, bukan suara, selalu berlabel |
| | `TTS_VOICE` | `id` | Suara eSpeak NG (`id` = Bahasa Indonesia) |
| | `TTS_WORDS_PER_MINUTE` | `150` | Kecepatan bicara eSpeak (80–260) |
| | `TTS_PIPER_MODEL`, `TTS_PIPER_PATH` | kosong | Path model suara Piper (`.onnx`) dan executable `piper` (opsional) |
| | `RENDER_PRESET` | `veryfast` | Preset x264 (`ultrafast` … `slow`): lebih lambat = file lebih kecil |
| | `MEDIA_URL_TTL_SECONDS` | `900` | Umur URL media bertanda tangan (60–86400) |
| Policy | `AUTO_UPLOAD_AFTER_APPROVAL` | `true` | Upload otomatis setelah approval |
| | `APPROVAL_EXPIRY_DAYS` | `7` | 1–30. Bisa di-override dari Settings (lihat di bawah) |
| | `PUBLISHING_ENABLED` | `false` | `false` menahan semua upload API (job `Ditahan`); Manual Publishing tetap bisa |
| Publishing (Phase 8) | `PUBLISH_TICK_SECONDS` | `15` | Interval penjadwal (approval kedaluwarsa, job jatuh tempo, upload macet) |
| | `PUBLISH_MAX_ATTEMPTS` / `PUBLISH_RETRY_BACKOFF_SECONDS` | `3` / `60` | Retry error sementara (backoff eksponensial) |
| | `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` | kosong | OAuth client Google (Web application). **Rahasia, hanya `.env` backend.** Lihat [PUBLISHING.md](PUBLISHING.md) |
| | `OAUTH_REDIRECT_BASE_URL` | `http://127.0.0.1:8000` | Basis redirect URI: `<nilai>/api/v1/publishing/oauth/youtube_shorts/callback` |
| | `FRONTEND_BASE_URL` | `http://127.0.0.1:5173` | Tujuan kembali setelah OAuth |
| Website & Startup (Phase 9) | `NETLIFY_AUTH_TOKEN` | kosong | Personal Access Token Netlify untuk deploy situs lewat API resmi. **Rahasia, hanya `.env` backend** (disensor di log, tidak pernah ke frontend). Kosong = deploy MOCK / manual. Lihat [WEBSITE_STARTUP.md](WEBSITE_STARTUP.md) |
| | `NETLIFY_API_BASE` | `https://api.netlify.com/api/v1` | Basis API Netlify |
| | `NETLIFY_DEPLOY_TIMEOUT_SECONDS` | `180` | Batas tunggu deploy sampai status `ready` |
| | `KILL_SWITCH` | `false` | `true` = Kill Switch global ON yang **tidak bisa dimatikan dari dashboard**. Manager juga bisa menyalakan Kill Switch dari Settings tanpa restart |
| AI Office | `OFFICE_*` | lihat `.env.example` | Phase 10: `OFFICE_DAILY_STANDUP` (standup otomatis harian), `OFFICE_MEETING_MAX_ROUNDS` |
| Workers | `MAX_CONCURRENT_WORKERS` / `MAX_CONCURRENT_RENDER_JOBS` | `2` / `1` | `MAX_CONCURRENT_WORKERS` = concurrency worker Celery |
| Orkestrasi | `ORCHESTRATOR_QUEUE` | `celery` | `celery` = worker terpisah (`make worker` / `start-worker.ps1`); `thread` = di dalam proses API, tanpa worker |
| | `ORCHESTRATOR_RETRY_BACKOFF_SECONDS` | `5` | Dasar backoff eksponensial retry (0–600) |
| | `ORCHESTRATOR_STALE_RUN_SECONDS` | `180` | Run tanpa heartbeat selama ini dianggap macet dan dipulihkan (30–86400) |
| | `DAILY_VIDEO_TARGET` | `5` | |
| Budget | `DAILY_BUDGET_LIMIT`, `MONTHLY_BUDGET_LIMIT` | kosong | Batas global (USD); juga bisa per misi/karyawan di halaman Finance |
| Logging | `LOG_LEVEL` / `LOG_DIR` | `INFO` / `./logs` | |

## Variabel khusus skrip & tes

| Variabel | Dipakai oleh |
|---|---|
| `AICOS_PASSWORD` | CLI `create-manager` / `reset-password` non-interaktif |
| `AICOS_E2E_USER`, `AICOS_E2E_PASSWORD` | Tes E2E Playwright |
| `PW_CHROMIUM_PATH` | Opsional: path Chromium untuk Playwright |
| `AICOS_BACKEND_URL` | Opsional: target proxy Vite (default `http://127.0.0.1:8000`) |

## Override dari dashboard (Phase 4)

`APPROVAL_EXPIRY_DAYS`, `DAILY_VIDEO_TARGET`, `MAX_CONCURRENT_WORKERS`, `MAX_CONCURRENT_RENDER_JOBS`,
`DAILY_BUDGET_LIMIT`, `MONTHLY_BUDGET_LIMIT` dapat diubah Manager di **Settings** tanpa restart. Nilai disimpan di
tabel `system_settings` dan mengalahkan `.env`; *Kembali ke .env* menghapus override. Variabel lain (termasuk
semua rahasia dan nilai terkunci) hanya dari `.env`.
