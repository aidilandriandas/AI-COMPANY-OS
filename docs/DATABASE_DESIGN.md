# Database Design

PostgreSQL 16 + pgvector. Migrasi dengan Alembic (`backend/migrations`). Model SQLAlchemy di `backend/app/models`.

## Migrasi

| Revisi | Isi |
|---|---|
| `0001_enable_pgvector` | Ekstensi `vector` |
| `0002_identity_audit` | Tabel identity, RBAC, sesi, audit log; trigger append-only; seed role & permission |

```bash
uv run alembic upgrade head
```

```bash
uv run alembic current
```

## Tabel (Phase 2)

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

## Konvensi

- UUID primary key, `created_at`/`updated_at` timestamptz, foreign key + index eksplisit, constraint `CHECK`.
- Penamaan constraint konsisten (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`).
- Database hanya menyimpan metadata; media di `storage/` / object storage, memori di vault `brain/`.
- Semua perubahan skema lewat migrasi Alembic.

## Rencana tabel berikutnya

Tabel domain lain (missions, ai_employees, brain, artifacts, approvals, publishing, dll.) dibuat pada fase
yang membangun fiturnya — lihat [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 8.
