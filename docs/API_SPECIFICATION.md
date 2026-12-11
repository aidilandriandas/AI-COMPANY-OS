# API Specification

Base URL lokal: `http://127.0.0.1:8000`. Dokumentasi interaktif (OpenAPI/Swagger): `/api/docs`,
skema: `/api/openapi.json`. Semua respons JSON; error berbentuk `{"detail": "..."}`. Setiap respons membawa
header `X-Request-ID` (juga tercatat di audit log).

## Autentikasi

- `POST /api/v1/auth/login` mengembalikan **access token** (JWT HS256, berlaku 15 menit) dan menyetel cookie
  **refresh token** `aicos_refresh` (`HttpOnly`, `SameSite=Strict`, `Path=/api/v1/auth`, berlaku 7 hari).
- Kirim access token sebagai `Authorization: Bearer <token>`.
- Setiap request memvalidasi token **dan** sesinya di database; logout/pencabutan sesi berlaku seketika.
- `401` = belum login / sesi berakhir. `403` = login, tetapi tidak punya permission (dicatat di audit log).

| Kode | Arti |
|---|---|
| 401 | Token tidak ada, tidak valid, kedaluwarsa, atau sesi dicabut |
| 403 | Permission kurang |
| 409 | Konflik (username/email dipakai, Manager terakhir, catatan Brain sudah berubah, dsb.) |
| 422 | Data tidak valid (termasuk catatan Brain berisi rahasia atau path tidak sah) |
| 423 | Akun dikunci sementara karena terlalu banyak salah password |

## Publik (tanpa login)

| Method | Path | Keterangan |
|---|---|---|
| GET | `/api/v1/health/live` | `{"status": "ok"}` selama proses hidup |
| GET | `/api/v1/health/ready` | `{"status", "components": {nama: status}}` tanpa detail. `503` bila database/redis mati |
| GET | `/api/v1/system/info` | `app, version, phase, environment, language, timezone` |
| POST | `/api/v1/auth/login` | Body `{"login": "username atau email", "password": "..."}` |
| POST | `/api/v1/auth/refresh` | Memakai cookie refresh; memutar (rotate) refresh token. Token lama yang dipakai ulang → semua sesi user dicabut |

Respons login/refresh:

```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "expires_in": 900,
  "user": {
    "id": "uuid", "username": "budi", "email": "budi@example.com", "full_name": "Budi",
    "is_active": true, "roles": ["manager"], "permissions": ["approval:decide", "..."],
    "last_login_at": "...", "created_at": "...", "session_id": "uuid"
  }
}
```

## Akun sendiri (login)

| Method | Path | Keterangan |
|---|---|---|
| GET | `/api/v1/auth/me` | Profil, role, permission |
| POST | `/api/v1/auth/logout` | Mencabut sesi ini, menghapus cookie. `204` |
| POST | `/api/v1/auth/change-password` | `{"current_password", "new_password"}`. Sesi lain dicabut. `204` |
| GET | `/api/v1/auth/sessions` | Sesi aktif milik saya (`current: true` untuk sesi ini) |
| DELETE | `/api/v1/auth/sessions/{id}` | Mencabut salah satu sesi saya. `204` |

## Dengan permission

| Method | Path | Permission | Keterangan |
|---|---|---|---|
| GET | `/api/v1/health` | `system:read` | Status detail semua komponen (format di bawah) |
| GET | `/api/v1/dashboard/summary` | `dashboard:read` | Metrik, status keamanan, konfigurasi operasional |
| GET | `/api/v1/users` | `users:read` | Daftar user |
| POST | `/api/v1/users` | `users:manage` | `{"username", "email", "full_name", "password", "roles": ["operator"]}` → `201` |
| PATCH | `/api/v1/users/{id}` | `users:manage` | `{"full_name"?, "is_active"?, "roles"?}`. Menonaktifkan user mencabut semua sesinya |
| GET | `/api/v1/roles` | `users:read` | Role + permission |
| GET | `/api/v1/audit-logs` | `audit:read` | Filter: `action` (awalan), `outcome` (`success`/`failure`/`denied`), `actor`, `since`, `until`, `limit` (≤200), `offset` |

## Brain (`/api/v1/brain`, Phase 3)

Baca membutuhkan `brain:read`; tulis, hapus, restore, dan sinkronisasi membutuhkan `brain:read` + `brain:write`.
Path catatan selalu relatif terhadap vault, mis. `03-knowledge/piramida.md`. Error Brain dapat membawa field
tambahan selain `detail` (mis. `current_hash`, `conflict_path`, `findings`, `kinds`, `lines`).

| Method | Path | Keterangan |
|---|---|---|
| GET | `/brain/tree` | Pohon folder & catatan (dari filesystem + metadata indeks) |
| GET | `/brain/notes` | Daftar catatan. Filter: `type`, `mission`, `agent`, `tag`, `limit` |
| GET | `/brain/facets` | Nilai tipe, misi, agent, tag yang ada |
| GET | `/brain/note?path=` | Isi, frontmatter, `content_hash`, tautan keluar, backlink, `obsidian_uri`, `can_edit`. Catatan berisi rahasia: isi dikosongkan, `secret_findings` berisi jenis + baris |
| POST | `/brain/note/preview` | `{"path", "content"}` → isi setelah normalisasi, diff, temuan rahasia, error/peringatan. Tidak menyimpan |
| PUT | `/brain/note` | `{"path", "content", "base_hash", "message"?}`. Buat baru: `base_hash: null`. Ubah: `base_hash` = `content_hash` yang dibaca. `409` bila berbeda (+`conflict_path` usulan), `422` bila berisi rahasia |
| POST | `/brain/note/delete` | `{"path", "base_hash", "confirm": true}` (Forget) |
| GET | `/brain/search?q=&mode=` | `mode`: `hybrid` (default), `keyword`, `semantic`. Filter `type`, `mission`, `tag`, `limit`. Hasil: skor, potongan dengan penanda «…», label embedding mock |
| GET | `/brain/history?path=` | Daftar versi Git catatan |
| GET | `/brain/history/version?path=&commit=` | Isi + diff satu versi |
| POST | `/brain/history/restore` | `{"path", "commit", "base_hash"}` → versi lama disimpan sebagai versi baru |
| POST | `/brain/sync` | Pindai vault sekarang (perubahan dari Obsidian), re-index embedding |
| GET | `/brain/health` | Statistik vault, indeks, embedding, Git, sinkronisasi |
| POST | `/brain/context` | `{"agent"?, "mission"?, "task_path"?, "query"?, "max_tokens"?}` → konteks tersusun, bagian, perkiraan token, catatan yang tidak dimasukkan. Tidak memanggil AI |

## Mission Core, Policy Engine, Kill Switch, Settings (Phase 4)

Kesalahan domain dikembalikan sebagai `{"detail": "..."}` dengan kode 403 (izin), 404, 409 (status/aturan
bertentangan), atau 422 (data tidak valid, termasuk aturan terkunci).

| Method | Path | Permission | Keterangan |
|---|---|---|---|
| GET | `/api/v1/mission-templates` | `missions:read` | Template bawaan (`content-factory`, `startup-builder`, `website-growth`, `blank`) |
| GET | `/api/v1/missions` | `missions:read` | Filter `status`, `include_archived`. Tiap misi: KPI, anggaran, `allowed_actions`, `pending_requests`, `brain_path` |
| POST | `/api/v1/missions` | `missions:manage` | `{"name", "goal", "template_key"?, "slug"?, "kpis": [{"name","target_value","unit","period"}], "budget_daily"?, "budget_monthly"?, "budget_total"?}` → `201` + `brain_note: created/existing`. Rahasia di teks → `422` |
| GET | `/api/v1/missions/{id}` | `missions:read` | Detail misi |
| PUT | `/api/v1/missions/{id}` | `missions:manage` | Ubah nama, tujuan, KPI, anggaran. Misi diarsipkan → `409` |
| POST | `/api/v1/missions/{id}/status` | `missions:manage` | `{"action": "start"|"pause"|"complete"|"archive"}`; transisi tidak sah → `409` |
| POST | `/api/v1/missions/{id}/kill-switch` | `kill_switch:toggle` | `{"active", "reason"}` (alasan wajib saat menyalakan) |
| GET | `/api/v1/kill-switch` | `dashboard:read` | `{"active", "env_forced", "reason", "changed_at", "changed_by", "stopped_levels"}` |
| POST | `/api/v1/kill-switch` | `kill_switch:toggle` | `{"active", "reason"}`. Mematikan saat `KILL_SWITCH=true` di `.env` → `409` |
| GET | `/api/v1/policy?mission_id=` | `settings:read` | Matriks R0–R5: mode bawaan/global/misi/efektif, sumber, terkunci |
| PUT | `/api/v1/policy/{R0..R5}` | `settings:manage` | `{"mode": "auto"|"approval"|"blocked"|null, "mission_id"?, "note"?}`; `null` = hapus override. R3/R5 `auto` → `422` |
| POST | `/api/v1/policy/evaluate` | `settings:read` | `{"risk_level", "mission_id"?}` → `outcome` (`allowed`/`requires_approval`/`blocked`) + alasan. Simulasi, tidak dicatat |
| GET | `/api/v1/action-requests` | `missions:read` | Filter `status`, `mission_id`, `limit` |
| POST | `/api/v1/action-requests/{id}/decision` | `approval:decide` | `{"decision": "approve"|"reject", "note"?}`. R3 approve → `409` (lewat Approval Center, Phase 8); diblokir policy/Kill Switch → `409` |
| GET | `/api/v1/settings` | `settings:read` | `editable` (nilai efektif, sumber `env`/`database`, `can_edit`), `locked`, `environment`, `providers`. Tanpa rahasia |
| PATCH | `/api/v1/settings` | per kunci | `{"values": {"approval_expiry_days": 3}, "reset": ["daily_budget_limit"]}`. Kunci tak dikenal/terkunci → `403` |
| GET | `/api/v1/dashboard/summary?mission_id=` | `dashboard:read` | Lihat di bawah |

### GET /api/v1/health

```json
{
  "status": "ok | degraded | down",
  "app": "AI_COMPANY_OS", "version": "0.2.0", "environment": "development", "phase": 2,
  "checked_at": "2026-12-05T23:04:24+08:00",
  "components": {
    "backend":     {"name": "Backend API", "status": "ok", "message": "...", "latency_ms": null, "details": {}},
    "database":    {"status": "ok", "details": {"server_version": "16.x", "pgvector_installed": true}},
    "redis":       {"status": "ok"},
    "ai_provider": {"status": "mock", "details": {"provider": "mock", "state": "MOCK"}},
    "storage":     {"status": "ok", "details": {"disk_free_gb": 150.0}},
    "brain":       {"status": "ok", "details": {"note_count": 1, "writable": true}}
  }
}
```

Status komponen: `ok`, `mock` (provider tiruan, tanpa biaya), `degraded`, `down`.

### GET /api/v1/dashboard/summary

Tanpa `mission_id` = semua misi; dengan `mission_id` = satu misi (Mission Switcher). Berisi `scope`, `metrics`
(misi aktif, misi berjalan, menunggu keputusan — angka nyata), `mission_status_counts`, `missions`, `kpis`,
`kill_switch`, dan `safety`. Metrik yang fiturnya belum dibangun bernilai `value: null` + `available_in_phase` (bukan nol). Objek `safety`
berisi `manager_review_required` (selalu `true`, `manager_review_locked: true`), `allow_unapproved_publish`
(selalu `false`), `publishing_enabled`, `auto_upload_after_approval`, `approval_expiry_days`, `kill_switch`,
`autonomy_mode`.

## Company: Agent Template, AI Employee, Mission Plan, Task, AI Office (Phase 5)

Baca = `missions:read` (manager, operator, viewer); ubah = `missions:manage` (manager). Semua pemeriksaan
juga di service: aktor `agent`/`system` selalu ditolak (403 + audit).

| Method | Path | Keterangan |
|---|---|---|
| GET | `/api/v1/tools` | Katalog tool (key, risiko, fase aktif) |
| GET/POST | `/api/v1/agent-templates` | Daftar (`used_by`) / buat template kustom. Tool tak dikenal → `422` (`unknown_tools`); rahasia → `422` |
| GET/PUT/DELETE | `/api/v1/agent-templates/{id}` | Template bawaan tidak bisa diubah/dihapus (`409`); hapus hanya bila tidak dipakai |
| POST | `/api/v1/agent-templates/{id}/duplicate` | `{"key"?}` → salinan kustom (`<key>-custom`) |
| GET | `/api/v1/agent-templates/{id}/export?format=yaml\|json` | Unduhan (`Content-Disposition`), format `aicos.agent-template/v1` |
| POST | `/api/v1/agent-templates/import` | `{"content", "key"?}`; key bentrok → `409` |
| GET | `/api/v1/mission-templates/{key}/export?format=` | Format `aicos.mission-template/v1` (termasuk `workflow`) |
| POST | `/api/v1/mission-templates/import` | `{"content", "key"?}` → template misi kustom |
| GET | `/api/v1/employees?mission_id=&include_executive=&include_disabled=` | Employee + `provider_state` (`MOCK`), `open_tasks`, `brain_note_exists` |
| POST | `/api/v1/employees` | `{"mission_id", "template_key", "department_name"?, "name"?}` → rekrut + catatan `02-agents/<kode>.md` |
| GET/PUT | `/api/v1/employees/{id}` | Ubah profil; `provider` selain `mock`/`mock-alt` → `422` (`supported`). Phase 6: ganti provider dicatat di Decision Log |
| POST | `/api/v1/employees/{id}/enabled` | `{"enabled"}`; Executive Layer → `409`; nonaktif melepas tugas terbuka |
| POST | `/api/v1/employees/{id}/brain-note` | Tulis catatan Brain bila belum ada → `created`/`existing` |
| GET/POST | `/api/v1/missions/{id}/plans` | Riwayat / AI CEO (MOCK) menyusun rencana. Misi paused/completed/archived atau diblokir policy → `409` |
| PUT | `/api/v1/plans/{id}` | Edit rencana `proposed`: `{"summary", "departments": [{"name", "employees": [{"template_key"}]}], "initial_tasks": [...]}` |
| POST | `/api/v1/plans/{id}/approve` | `{"note"?}` → `{"plan", "hired", "tasks_created", "mission_status"}` |
| POST | `/api/v1/plans/{id}/reject` | `{"note"?}` → misi kembali `draft` |
| GET/POST | `/api/v1/missions/{id}/tasks` | Daftar / buat tugas. Risiko > batas employee → `422`; employee misi lain → `422` |
| GET | `/api/v1/tasks?assignee_id=` | Tugas per employee |
| POST | `/api/v1/tasks/{id}/assign` | `{"assignee_id" \| null}` (hanya `todo`/`assigned`) |
| POST | `/api/v1/tasks/{id}/cancel` | Batalkan tugas terbuka |
| GET | `/api/v1/office?mission_id=` | Lantai/ruangan/meja + status nyata; `enabled=false` bila `OFFICE_ENABLED=false` |

## Orkestrasi, Event Real-time, Talk to Employee, Workflow Studio (Phase 6)

Baca = `missions:read`; ubah/jalankan = `missions:manage`. Aktor agent/sistem tidak bisa memanggil aksi Manager.

| Method | Path | Keterangan |
|---|---|---|
| POST | `/api/v1/tasks/{id}/run` | `{"auto_continue"?}` → run `queued` (201). Sudah ada run aktif / misi tidak berjalan / Kill Switch / policy blokir → `409` |
| POST | `/api/v1/missions/{id}/run` | Menjalankan tugas yang siap sesuai urutan tahap → `{"started": [...], "skipped": [...]}` |
| GET | `/api/v1/runs?mission_id=&employee_id=&status=&active=&limit=` | Daftar run (status, progres langkah, provider + `provider_mock`) |
| GET | `/api/v1/runs/{id}` | Detail + langkah, output tiap langkah (dari checkpoint), aksi yang tersedia |
| POST | `/api/v1/runs/{id}/pause\|resume\|retry\|cancel` | Kontrol run; transisi tidak sah → `409` |
| GET | `/api/v1/orchestration/status` | Backend antrean, worker Celery online (ping nyata), concurrency, panjang antrean, jumlah per status, run macet |
| POST | `/api/v1/orchestration/recover` | Pulihkan run macet (heartbeat basi) → antre ulang dari checkpoint |
| GET | `/api/v1/events?mission_id=&limit=` | Riwayat event (Activity Feed) |
| GET/POST | `/api/v1/employees/{id}/messages` | Talk to Employee. POST `{"content", "task_id"?}` → pesan + `status` (`queued`, `escalated`, `blocked`) |
| GET/PUT | `/api/v1/missions/{id}/workflow` | Workflow Studio. PUT `{"base_version", "stages": [...]}`; versi lama → `409`; tahap R3+ terkunci, risiko tidak boleh diturunkan, peran harus employee yang direkrut → `422` |

### WebSocket `/api/v1/realtime/ws`

1. Klien membuka koneksi lalu dalam 5 detik mengirim `{"type": "auth", "token": "<access token>"}` (token **tidak** di URL).
2. Server membalas `{"type": "ready"}`; lalu mengirim `{"type": "event", "event": {...}}` untuk setiap event.
3. `{"type": "ping"}` → `{"type": "pong"}`; `{"type": "auth", ...}` lagi untuk memperbarui token sebelum kedaluwarsa.
4. Kode tutup: `4401` token hilang/tidak sah/kedaluwarsa, `4403` tanpa `missions:read`, `1011` Redis tidak tersedia.

Tipe event: `run.queued`, `run.started`, `run.step`, `run.succeeded`, `run.failed`, `run.paused`, `run.retry`,
`run.recovered`, `task.handoff`, `approval.requested`, `approval.granted`, `approval.rejected`, `provider.switched`,
`message.received`, `message.replied`, `employee.disabled`, `workflow.updated`.

## Content Factory & Content & Asset Library (Phase 7)

Baca = `missions:read`; buat/produksi ulang/arsip = `missions:manage` (hanya manusia; aktor agent ditolak).

| Method | Path | Keterangan |
|---|---|---|
| GET | `/api/v1/content/tools` | Status jujur alat produksi: FFmpeg (versi), TTS (provider, label, `mock`), penulis naskah/metadata (MOCK), pencarian (MOCK), preset render, ukuran `storage/videos`, daftar platform |
| GET | `/api/v1/content?mission_id=&status=&include_archived=` | Daftar konten + ringkasan versi terbaru (status, tahap, QC, durasi, thumbnail) |
| POST | `/api/v1/missions/{id}/content` | `{"title", "topic"?, "angle"?, "facts": [{"claim", "source_url"?, "source_title"?, "important"?}], "platforms"?, "start"?}` → `201`. Misi harus `running` & template Content Factory; tim produksi harus lengkap (`422` menyebut peran yang kurang); URL wajib http/https; rahasia di brief ditolak; judul ganda → `409` |
| GET | `/api/v1/content/{id}?version=` | Detail: brief, naskah, voice, metadata per platform, sumber, klaim, QC, aset (+ lisensi & MOCK), progres 9 tahap, daftar versi |
| POST | `/api/v1/content/{id}/reproduce` | `{"note"?}` → versi baru (lama menjadi `superseded` bila belum lulus). Versi terakhir masih diproduksi → `409` |
| POST | `/api/v1/content/{id}/archive` | Arsipkan; tugas terbuka dibatalkan. Masih ada run aktif → `409` |
| GET | `/api/v1/content/assets/{asset_id}/url?download=` | URL media bertanda tangan berumur pendek → `{"url", "expires_at"}` |
| GET | `/api/v1/media/{asset_id}?sig=<exp>.<mac>&download=` | File media (mendukung `Range` → `206`). **Tanpa header Authorization**: akses dibuktikan tanda tangan HMAC-SHA256 untuk `asset_id` + waktu kedaluwarsa (`MEDIA_URL_TTL_SECONDS`, default 900). Tanda tangan salah/kedaluwarsa/aset lain → `403`. `download=1` → `Content-Disposition: attachment` |

Tipe event baru: `content.created`, `content.qc_failed`, `content.ready`.
Mengarsipkan/menyelesaikan misi membatalkan produksi yang belum selesai.

## Approval Center & Publishing (Phase 8)

Baca = `missions:read`; keputusan & edit metadata = `approval:decide` (hanya manusia); kelola job & akun =
`publishing:manage`; checklist = `settings:manage`. Token/kredensial platform tidak pernah ada di respons.

| Method | Path | Keterangan |
|---|---|---|
| GET | `/api/v1/approvals?status=pending_review&mission_id=` | Antrean review (`status=` kosong = semua riwayat) |
| GET / PUT | `/api/v1/approvals/checklist` | Butir checklist wajib (`{"items": [...]}`, 1–10, unik) |
| GET | `/api/v1/approvals/{id}` | Review Package: review, konten lengkap, SRT, rencana per platform, biaya, diff vs versi sebelumnya, revisi metadata, riwayat, job, checklist, integritas, posisi antrean + id berikut/sebelumnya |
| POST | `/api/v1/approvals/{id}/approve` | `{"platforms", "checklist", "schedule_mode": "now"|"schedule", "schedule_at"?, "note"?}`. Checklist tidak lengkap/platform tidak valid → `422`; hash tidak cocok, Kill Switch, review bukan `pending_review` → `409` |
| POST | `/api/v1/approvals/{id}/revision` | `{"note", "marks": [{"at", "note"}]}` → versi baru diproduksi |
| POST | `/api/v1/approvals/{id}/reject` | `{"reason"}` (wajib) → catatan Brain `05-learnings/content-rejections/` |
| POST | `/api/v1/approvals/{id}/metadata` | `{"platform", "title"?, "caption"?, "hashtags"?, "note"?}` → revisi metadata baru (hash baru) |
| GET | `/api/v1/publishing/status` | `PUBLISHING_ENABLED`, aturan terkunci, Kill Switch, jumlah review & job per status, kanal, checklist |
| GET | `/api/v1/publishing/jobs?status=&platform=&mission_id=` | Job + `actions` yang tersedia |
| GET | `/api/v1/publishing/jobs/{id}/package` | Paket Manual Publishing (id aset video/thumbnail, teks, halaman upload, `approval_valid`, `hash_ok`) |
| POST | `/api/v1/publishing/jobs/{id}/cancel` \| `/retry` \| `/mark-published` | `mark-published`: `{"url"?}` (http/https) |
| PUT | `/api/v1/publishing/channels/{platform}` | `{"mode"?, "daily_limit"?, "window_start"?, "window_end"?, "default_time"?, "visibility"?}`; mode `api` butuh akun terhubung |
| POST | `/api/v1/publishing/channels/{platform}/connect` | `{"adapter": "mock"|"youtube"}`; YouTube → `{"authorization_url"}` (OAuth belum dikonfigurasi → `409`) |
| POST | `/api/v1/publishing/channels/{platform}/disconnect` | Mencabut token (YouTube) dan kembali ke Manual |
| GET | `/api/v1/publishing/oauth/{platform}/callback` | Publik (dibuktikan `state` sekali pakai). Redirect `303` ke `FRONTEND_BASE_URL/publishing?oauth=connected|error` |
| GET | `/api/v1/notifications` | `{"items", "unread"}` |
| POST | `/api/v1/notifications/read` | `{"ids": []}` (kosong = semua) |

Tipe notifikasi: `approval.review_requested`, `approval.expired`, `approval.invalidated`, `publish.succeeded`,
`publish.failed`, `publish.blocked`; semua keputusan & upload tercatat di audit log.

## Website & Startup Studio (Phase 9)

Baca = `missions:read`; buat/produksi ulang/arsip = `missions:manage`. Deploy & posting hanya lewat Approval Center +
Publishing (Phase 8). Rincian alur: [WEBSITE_STARTUP.md](WEBSITE_STARTUP.md).

| Method | Path | Keterangan |
|---|---|---|
| GET | `/api/v1/projects/tools` | Status alat: builder, penulis (MOCK), git, Node, Netlify terkonfigurasi (bool, tanpa token), storage |
| GET | `/api/v1/projects?kind=website|startup&mission_id=&include_archived=` | Daftar proyek + `site_url` online terakhir |
| POST | `/api/v1/missions/{id}/projects` | Brief (`kind`, `name`, `tagline`, `base_url`, `articles[{title, facts[]}]` / `problem`, `solution`, `audience`, `features[]`, `facts[]`, `platforms`). Misi harus berjalan dengan template yang cocok → `409`; input tidak valid / rahasia → `422` |
| GET | `/api/v1/projects/{id}?version=` | Detail (konten Phase 7 + `project`: halaman, file situs + hash, artikel, dokumen, validasi, PRD, MVP, situs ter-hosting) |
| POST | `/api/v1/projects/{id}/reproduce` \| `/archive` | Produksi ulang (`{"note"}` → versi baru) / arsip |
| GET | `/api/v1/projects/{id}/preview-url?version=` | URL pratinjau bertanda tangan berumur pendek |
| GET | `/api/v1/sites/{version_id}/{sig}/{path}` | File situs (publik, dibuktikan tanda tangan). Header CSP `sandbox`, `X-Content-Type-Options: nosniff` |
| GET | `/api/v1/projects/{id}/documents/{name}` | Teks dokumen startup (Markdown) |
| GET | `/api/v1/projects/{id}/mvp/{path}` | Kode sumber MVP (teks) |
| GET | `/api/v1/projects/{id}/report` | Riwayat deploy & posting; `analytics_connected=false` + catatan bahwa trafik tidak dikarang |

Perubahan Phase 8 untuk jenis baru: `ReviewPackage.project`, `ReviewBrief.kind`; kanal punya `kind`
(`video`/`deploy`/`social`) dan `netlify_configured`; `POST /publishing/channels/website/connect` menerima
`{"adapter": "netlify"}` (token diverifikasi `GET /user`; belum dikonfigurasi → `409`); paket manual punya `kind`,
`site_url`, `url_missing`; `mark-published` untuk job `website` **wajib** `url`.

## Phase 10: Finance, Analytics, Brain lanjutan, AI Office v3, Monitoring & Integrations

Izin: baca keuangan/analitik/kantor = `missions:read`; ubah batas, rapat, layout = `missions:manage`; monitoring =
`system:read`; cleanup/retensi/backup/housekeeping = `settings:manage`; Brain = `brain:read`/`brain:write`.

| Method | Path | Keterangan |
|---|---|---|
| GET | `/api/v1/finance/report?days=&mission_id=` | Total biaya, per misi/karyawan/provider/output, deret harian; MOCK ditandai |
| GET | `/api/v1/finance/records` \| `/finance/employees` | Buku besar biaya terbaru / ringkasan per karyawan |
| PUT | `/api/v1/finance/limits/global` \| `/limits/missions/{id}` \| `/limits/employees/{id}` | Batas harian/bulanan (USD); `null` = tanpa batas |
| GET | `/api/v1/analytics/overview?days=&mission_id=` | Metrik nyata (tugas, QC, approval, publikasi, biaya) + rekomendasi `rules-v1` |
| GET/POST | `/api/v1/analytics/reports` | Daftar / buat laporan (ditulis ke Brain `05-learnings`, `unverified`) |
| GET | `/api/v1/analytics/snapshots` | Snapshot harian |
| GET | `/api/v1/brain/graph` | Node & edge wikilink (Graph View) |
| POST | `/api/v1/brain/ask` | Ask the Brain: jawaban dari kutipan catatan + sumber (tanpa mengarang) |
| GET | `/api/v1/brain/mind` \| `/mind/{snapshot_id}` | Agent Mind View: context snapshot yang dipakai agent |
| GET | `/api/v1/brain/inbox` · POST `/inbox/resolve` | Memory Inbox (catatan agent yang menunggu review) |
| POST | `/api/v1/brain/note/flags` | Pin / Lock / Arsip |
| GET | `/api/v1/brain/timeline` \| `/export` | Timeline perubahan / Export ZIP vault |
| POST | `/api/v1/brain/keeper/run` | Jalankan Brain Keeper sekarang |
| GET | `/api/v1/office/meetings` \| `/meetings/config` \| `/meetings/{id}` | Rapat, batas, notulen + keputusan |
| POST | `/api/v1/office/meetings` · `/meetings/{id}/cancel` | Mulai (2–8 peserta, ronde ≤ batas; Kill Switch → `409`) / batalkan |
| GET | `/api/v1/office/standup?day=&mission_id=` · POST `/standup/run` | Daily Standup dari data runtime |
| GET/PUT/DELETE | `/api/v1/office/layout/{floor}` | Office Editor (`executive` atau ID misi); `base_version` salah → `409` |
| GET | `/api/v1/office/replay?hours=1..168&mission_id=` | Event untuk Replay/Time-lapse |
| GET | `/api/v1/system/monitor` | Storage per kategori/misi, vault, backup, disk, kuota, peringatan, status housekeeping |
| POST | `/api/v1/system/storage/cleanup-temp` | Hapus file temp lebih tua dari `STORAGE_TEMP_RETENTION_HOURS` |
| GET/POST | `/api/v1/system/storage/retention` | Kandidat retensi / hapus file versi gagal-ditolak (`{"version_ids", "confirm": true}`) |
| GET/POST | `/api/v1/system/backups` · GET `/backups/{id}/download` | Daftar / buat / unduh backup |
| POST | `/api/v1/system/housekeeping/run` | Jalankan job terjadwal yang jatuh tempo sekarang |
| GET | `/api/v1/integrations?mission_id=` | Status koneksi (AI, publishing, hosting, alat lokal) + registry tools & pemegangnya |

Provider AI dari Settings:

| Metode | Path | Keterangan |
|---|---|---|
| GET | `/api/v1/settings/ai-providers` | `settings:read`. Per provider: `has_key`, `key_source` (`settings`/`env`), `key_hint` (4 karakter terakhir), harga Gemini, model terdeteksi. **Key tidak pernah dikirim** |
| PUT | `/api/v1/settings/ai-providers/{anthropic,gemini,ollama}` | `settings:manage`. `{"api_key"}` / `{"clear_key": true}` / `{"gemini_prices": {"model": [in, out]}}` / `{"ollama_base_url"}`. Disimpan terenkripsi, dicatat di audit (tanpa key) |
| POST | `/api/v1/settings/ai-providers/{provider}/test` | `settings:manage`. `{"api_key"?}` (key yang baru diketik, tidak disimpan). Meminta daftar model ke provider (gratis). Hasil `{"ok", "message", "models": [{"id","label","priced"}]}`; model disimpan untuk form karyawan |

Provider karyawan (`PUT /api/v1/employees/{id}`): `mock`, `mock-alt`, `anthropic`, `gemini`, `ollama`; lainnya → `422` dengan
`supported`. Untuk `gemini` dan `ollama` field `model` wajib diisi. `provider_state`: `MOCK` / `LOCAL` / `CONFIGURED` / `NOT_CONFIGURED`. Key tidak pernah dikirim ke klien.

Bila `SERVE_FRONTEND=true` dan `apps/web/dist` ada, `GET /` dan rute SPA lain dilayani backend (satu origin);
`/api*`, `/docs`, `/redoc`, `/openapi.json` tidak pernah tertimpa.

## CLI administrasi

```bash
uv run python -m backend.app.cli --help
```

`create-manager`, `setup-manager` (akun pertama otomatis: `admin` + password acak; `--interactive` untuk isi sendiri), `reset-password`, `unlock`, `list-users`.
Password dibaca tanpa ditampilkan (atau dari variabel `AICOS_PASSWORD` untuk otomatisasi).
