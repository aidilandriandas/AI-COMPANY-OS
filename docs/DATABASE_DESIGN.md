# Database Design

PostgreSQL 16 + pgvector. Migrasi dengan Alembic (`backend/migrations`). Model SQLAlchemy di `backend/app/models`.

## Migrasi

| Revisi | Isi |
|---|---|
| `0001_enable_pgvector` | Ekstensi `vector` |
| `0002_identity_audit` | Tabel identity, RBAC, sesi, audit log; trigger append-only; seed role & permission |
| `0003_brain_index` | Indeks Brain: `memory_notes`, `memory_links`, `memory_embeddings`, `context_snapshots` |

```bash
uv run alembic upgrade head
```

```bash
uv run alembic current
```

## Tabel identity & audit (Phase 2)

```
users ──< user_roles >── roles ──< role_permissions >── permissions
  │
  └──< sessions

activity_logs  (append-only, aktor bisa user/agent/system/anonymous)
```

### users
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | uuid PK | |
| username | varchar(64) UNIQUE | |
| email | varchar(255) UNIQUE | disimpan huruf kecil |
| full_name | varchar(128) | |
| password_hash | text | Argon2id |
| account_type | varchar(16) | CHECK `= 'human'` — AI Employee tidak punya akun login |
| is_active | bool | |
| failed_login_count | int | CHECK `>= 0` |
| locked_until | timestamptz | penguncian sementara setelah N kali salah password |
| last_login_at, password_changed_at | timestamptz | |
| created_at, updated_at | timestamptz | |

### roles / permissions / user_roles / role_permissions
- `roles(id, name UNIQUE, description, is_system, created_at, updated_at)`
- `permissions(id, code UNIQUE, description, is_sensitive, created_at, updated_at)`
- `user_roles(user_id FK→users ON DELETE CASCADE, role_id FK→roles ON DELETE RESTRICT, created_at)`, PK gabungan, index `role_id`
- `role_permissions(role_id FK CASCADE, permission_id FK CASCADE)`, PK gabungan, index `permission_id`

Seed: role `manager` (semua 14 permission), `operator` (5), `viewer` (1). Katalog sumber:
`backend/app/security/permissions.py`; migrasi menyimpan salinan snapshot agar tidak berubah diam-diam.

### sessions
| Kolom | Keterangan |
|---|---|
| id uuid PK | juga klaim `sid` di JWT |
| user_id FK→users CASCADE | |
| refresh_token_hash varchar(64) UNIQUE | SHA-256; token asli tidak pernah disimpan |
| previous_token_hash varchar(64), index | mendeteksi pemakaian ulang token lama |
| user_agent, ip_address (inet) | |
| created_at, last_used_at, expires_at | |
| revoked_at, revoked_reason | `logout`, `password_changed`, `user_deactivated`, `refresh_token_reuse`, ... |

Index `(user_id, revoked_at)`.

### activity_logs (audit)
| Kolom | Keterangan |
|---|---|
| id uuid PK, created_at | index `created_at` |
| actor_type | CHECK `user / agent / system / anonymous` |
| actor_id uuid, actor_label | index `(actor_type, actor_id)` |
| action varchar(64) | mis. `auth.login`, `user.update`, `access.denied`; index |
| resource_type, resource_id | index gabungan |
| outcome | CHECK `success / failure / denied` |
| ip_address inet, user_agent, request_id | |
| details jsonb | disensor dari kunci sensitif (password, token, secret, key, ...) |

Trigger `activity_logs_no_update_delete` dan `activity_logs_no_truncate` menolak `UPDATE`, `DELETE`, dan
`TRUNCATE`. Catatan: pemilik database tetap dapat menonaktifkan trigger; untuk production, aplikasi sebaiknya
memakai role database terpisah yang bukan pemilik tabel (Phase 10).

## Tabel Brain (Phase 3, migrasi `0003_brain_index`)

Indeks dari vault Markdown — dapat dihapus dan dibangun ulang dengan sinkronisasi kapan pun.

### memory_notes

| Kolom | Tipe | Keterangan |
|---|---|---|
| `path` | varchar(255) unik | Path relatif di vault |
| `note_id`, `title`, `note_type`, `mission`, `agent`, `status`, `source`, `trust` | | Dari frontmatter / folder |
| `locked`, `pinned` | boolean | |
| `tags` | varchar[] | Index GIN |
| `frontmatter` | JSONB | Kosong untuk catatan berisi rahasia |
| `frontmatter_error` | varchar | YAML rusak (file dari Obsidian) |
| `body` | text | Kosong untuk catatan berisi rahasia |
| `search_vector` | tsvector | Index GIN; konfigurasi `simple` |
| `content_hash`, `size_bytes`, `file_mtime` | | Deteksi perubahan saat sinkronisasi |
| `secret_findings` | JSONB | Jenis + nomor baris saja, tanpa nilai |
| `note_created`, `note_updated`, `indexed_at` | | |

### memory_links

`source_note_id` → `memory_notes` (CASCADE), `target_raw`, `target_path` (null = belum terhubung; index untuk
backlink), `heading`, `alias`, `origin` (`body` / `frontmatter`).

### memory_embeddings

`note_id` → `memory_notes` (CASCADE), `chunk_index`, `chunk_text`, `content_hash`, `embedding_model`, `dimensions`,
`embedding` (pgvector tanpa dimensi tetap). Unik per (`note_id`, `embedding_model`, `chunk_index`). Vector hanya
dibandingkan dengan vector bermodel **dan** berdimensi sama. Index ANN (HNSW) per model ditambahkan saat vault
besar (Phase 10); untuk ribuan catatan pemindaian berurutan masih cepat.

### context_snapshots

Konteks persis yang disusun Context Builder: `purpose`, `agent`, `mission`, `task_path`, `provider`, `model`,
`token_budget`, `token_estimate`, `sections` (JSONB), `content`, `created_by` → `users` (SET NULL).

Ditunda: `memory_proposals` (usulan disimpan sebagai file di `_inbox/`, sesuai prinsip vault sebagai sumber
kebenaran; tabel dibuat bersama Memory Inbox UI) dan `memory_access_logs` (penulisan sudah tercatat di
`activity_logs`; log baca dibuat bersama Agent Mind View).

## Tabel Mission & Policy (Phase 4, migrasi `0004_mission_core`)

| Tabel | Isi | Catatan |
|---|---|---|
| `mission_templates` | `key` unik, nama, deskripsi, `goal_template`, `default_kpis` & `departments` (JSONB), `is_builtin`, `version` | Template bawaan disinkronkan dari kode saat start |
| `missions` | `slug` unik (CHECK format), nama, tujuan, `status` (CHECK 7 status), `template_id`, `kill_switch` + alasan + waktu, anggaran harian/bulanan/total (CHECK ≥ 0), `brain_path`, `created_by`, waktu mulai/jeda/selesai/arsip | Index `status`. Tidak pernah dihapus (arsip) |
| `mission_kpis` | `mission_id` (CASCADE), nama, `target_value` (CHECK ≥ 0), satuan, `period` (CHECK), `current_value` (NULL = belum diukur), urutan | |
| `autonomy_policies` | `mission_id` (NULL = global), `risk_level` R0–R5, `mode` auto/approval/blocked, catatan, `updated_by` | `UNIQUE NULLS NOT DISTINCT (mission_id, risk_level)`; **CHECK `locked_levels_never_auto`**: R3/R5 tidak pernah `auto`. Tanpa baris = nilai bawaan kode |
| `action_requests` | misi, level, `action_type`, ringkasan, `payload` (disensor), peminta (user/agent/system), `status` (allowed/pending/blocked/approved/rejected/cancelled), alasan policy, keputusan (oleh, waktu, catatan) | Index status, misi, waktu |
| `system_settings` | `key` (PK), `value` JSONB, `updated_by` | Override `.env` dari dashboard + status Kill Switch global |

Seed: permission `missions:read` untuk manager, operator, viewer.

## Tabel Company & Tasks (Phase 5, migrasi `0005_employees`)

| Tabel | Isi | Catatan |
|---|---|---|
| `departments` | `mission_id` (NULL = Executive, CASCADE), `key`, nama, urutan | `UNIQUE NULLS NOT DISTINCT (mission_id, key)` |
| `agent_templates` | `key` unik, jabatan, departemen, deskripsi, `system_prompt`, `skills`/`tools` JSONB, `max_risk_level` (CHECK), `is_builtin`, `version` | Bawaan disinkronkan dari kode saat start |
| `ai_employees` | `code` unik (CHECK format), nama, jabatan, `mission_id`, `department_id`/`template_id` (SET NULL), `executive_role` (ceo/operations/brain_keeper), prompt, skills, tools, `max_risk_level`, `provider`/`model`, `status` (CHECK 6 status), `status_message`, `brain_path`, `disabled_at` | CHECK eksekutif tanpa misi; unique parsial satu orang per `executive_role`; index misi & status |
| `mission_plans` | `mission_id` (CASCADE), `version` (unik per misi), `status` proposed/approved/rejected/superseded, ringkasan, `plan` JSONB, penulis, provider/model, `context_snapshot_id`, `edited_by`, `decided_by`/`decided_at`/catatan | |
| `tasks` | misi, judul, deskripsi, `status` (CHECK 7 status), prioritas 1–5, `risk_level`, `assignee_id` (SET NULL), tahap, pembuat, `brain_path`, `due_at`, `completed_at` | Index misi, assignee, status |
| `mission_templates.workflow` | JSONB tahap workflow | Kolom baru |

## Tabel Orkestrasi (Phase 6, migrasi `0006_orchestration`)

| Tabel | Isi | Catatan |
|---|---|---|
| `task_runs` | `task_id`, `mission_id`, `employee_id`, `status` (CHECK: queued, running, pausing, paused, waiting_approval, succeeded, failed, cancelled), `steps` JSONB, `step_index`, `attempt`/`max_attempts` (CHECK 1–10), `auto_continue`, `provider`/`model`, `handoff_note`, `last_error`, `action_request_id`, `heartbeat_at`, waktu mulai/selesai, `requested_by` | Unique index parsial: satu run aktif per tugas. Index task, misi, status |
| `office_events` | `type`, `mission_id`, `employee_id`, `task_id`, `run_id`, `message`, `data` JSONB | Riwayat event real-time (Activity Feed); index waktu & misi |
| `employee_messages` | `employee_id`, `task_id`, `kind` instruction/reply, `status` queued/consumed/escalated/blocked/sent, isi, pengirim, `action_request_id` | Talk to Employee |
| `missions.workflow` / `workflow_version` | JSONB tahap workflow misi (diisi saat rencana di-approve) + versi untuk deteksi konflik edit | Kolom baru; data lama di-backfill dari rencana yang sudah di-approve |
| `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations` | State graph LangGraph per run (`thread_id` = ID run) | Dibuat `PostgresSaver.setup()`; **tidak** dikelola Alembic |

## Tabel Content Factory (Phase 7, migrasi `0007_content_factory`)

| Tabel | Isi | Catatan |
|---|---|---|
| `artifacts` | Satu konten (video) per misi: `mission_id`, `kind`, `title`, `slug`, `topic`, `brief` JSONB, `platforms`, `status` (CHECK: producing, qc_failed, ready_for_review, failed, cancelled, archived), `current_version`, `brain_path`, `archived_at` | Unique (`mission_id`, `slug`) |
| `artifact_versions` | Setiap produksi = versi baru: `version`, `status` (+ `superseded`), `stage`, `storage_dir`, `revision_note`, `script` & `voice` & `platform_metadata` JSONB, `metadata_hash`, `video_sha256`, durasi/lebar/tinggi/ukuran, `qc_score`/`qc_passed`, `last_error`, `completed_at` | Unique (`artifact_id`, `version`) |
| `media_assets` | File per versi: `kind` (video, preview, voice, voice_scene, visual, thumbnail, subtitle_srt, subtitle_ass, script, metadata), `path` relatif `storage/videos`, `sha256`, `size_bytes`, `mime`, `origin`, `license`, `provider`, `is_mock`, `producer_employee_id`, `meta` | Unique (`version_id`, `path`). Hash dipakai untuk approval terikat file di Phase 8 |
| `research_sources` | Sumber riset per versi: `key`, `title`, `url`, `kind` (brief/brain), `trust`, `note_path` | |
| `fact_claims` | Klaim per versi: `text`, `source_key`, `important`, `status` (verified/unverified/rejected), `confidence`, `method`, `reason`, `used_in_script` | Hanya `verified` boleh masuk naskah |
| `quality_checks` | Hasil QC: `total`, `passed`, `hard_fail`, `scores`, `hard_fails`, `findings`, `measurements` (ffprobe, loudness, black frame) | |
| `tasks.artifact_version_id` | FK ke `artifact_versions` (`ON DELETE SET NULL`, index) | Mengikat 9 tugas tahap produksi ke versinya; urutan tahap & auto-continue dihitung per versi |

File media **tidak** disimpan di database — hanya metadata + hash; isi ada di `storage/videos/<misi>/<konten>/v<N>/`.

## Tabel Approval & Publishing (Phase 8, migrasi `0008_approval_publishing`)

| Tabel | Isi | Catatan |
|---|---|---|
| `approvals` | Review/approval per versi: `status` (pending_review, approved, revision_requested, rejected, expired, invalidated, superseded), `video_sha256`, `metadata_hash`, `platform_hashes` JSONB, `approved_platforms`, `schedule_mode`/`schedule_at`, `checklist`, `note`, `marks`, `decided_by`, `expires_at`, `invalid_reason` | Unique parsial: satu review terbuka (pending/approved) per versi |
| `metadata_revisions` | Riwayat metadata per versi: `revision`, `platform_metadata`, `metadata_hash`, `edited_by_label`, `by_manager`, `note` | Unique (`version_id`, `revision`) |
| `publish_jobs` | Satu job per approval+platform: `mode` (api/manual), `adapter`, `status`, `scheduled_at`, `attempts`/`max_attempts`, `idempotency_key` (unique), `video_sha256`, `metadata_hash`, `external_id`/`external_url`, `is_mock`, `last_error` | |
| `publishing_channels` | PK `platform`: `mode`, `adapter`, `daily_limit`, `window_start`/`window_end`/`default_time`, `visibility`, akun, `credentials_encrypted` (Fernet), `token_expires_at` | Token tidak pernah keluar dari backend |
| `notifications` | `kind`, `level`, `title`, `message`, `link`, `mission_id`, `read_at` | |
| `oauth_states` | `state_hash` (PK), `platform`, `user_id`, `verifier_encrypted` (PKCE), `expires_at` | Sekali pakai, 10 menit |

Status `artifacts`/`artifact_versions` ditambah `approved`, `published`, `rejected` (downgrade memetakan kembali ke
`ready_for_review`).

## Website & Startup (Phase 9, migrasi `0009_website_startup`)

| Tabel / kolom | Isi | Catatan |
|---|---|---|
| `artifacts.kind` | + `website`, `startup` | CHECK diperluas |
| `media_assets.kind` | + `page`, `site_bundle`, `og_image`, `document`, `code_bundle`, `report` | |
| `artifact_versions.video_sha256` | SHA-256 **file utama**: MP4 (video) atau `site.zip` (website/startup) | Nama kolom historis, lihat ADR 54 |
| `hosted_sites` | `artifact_id`, `provider` (mock/netlify/manual), `external_site_id`, `site_name`, `url`, `last_deploy_id`, `last_deployed_at` | Satu situs per artefak + provider; deploy berikutnya memakai situs yang sama |
| `publishing_channels.adapter` | + `netlify` | Token Netlify tidak disimpan di database (hanya `.env`) |

## Phase 10 (migrasi `0010_phase10`)

| Tabel / kolom | Isi | Catatan |
|---|---|---|
| `cost_records` | `kind`, `provider`, `model`, `purpose`, misi/karyawan/run/versi, token, unit, `cost` (USD), `is_mock` | Buku besar biaya; setiap panggilan provider dicatat, termasuk yang ditolak tapi ditagih |
| `ai_employees.budget_daily` / `budget_monthly` | Batas biaya per karyawan | Batas misi di kolom misi; batas global di `system_settings` |
| `analytics_snapshots`, `analytics_reports` | Metrik harian & laporan (dengan path catatan Brain) | Metrik dari data nyata, tanpa angka karangan |
| `meetings`, `meeting_participants`, `meeting_turns` | Agenda, status, ronde, notulen, keputusan, token & biaya | `previous_status` peserta dipulihkan setelah rapat |
| `standup_reports` | Satu laporan per hari per karyawan | Unique `(day, employee_id)`, upsert |
| `office_layouts` | Susunan ruang/meja/avatar per lantai + `version` | Tanpa koordinat bebas |
| `backup_records` | File, ukuran, SHA-256, isi (db/vault), status, pemicu, `detail` (rotasi) | File di `BACKUP_PATH` |

## Konvensi

- UUID primary key, `created_at`/`updated_at` timestamptz, foreign key + index eksplisit, constraint `CHECK`.
- Penamaan constraint konsisten (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`).
- Database hanya menyimpan metadata; media di `storage/` / object storage, memori di vault `brain/`.
- Semua perubahan skema lewat migrasi Alembic.

## Rencana tabel berikutnya

Semua tabel domain dari [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 8 yang dibutuhkan fitur Phase 1–10 sudah dibuat.
Tabel baru berikutnya ditambahkan lewat migrasi Alembic bersama fitur yang memakainya.
