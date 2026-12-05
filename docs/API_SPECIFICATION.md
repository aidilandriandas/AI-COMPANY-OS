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
| 409 | Konflik (username/email dipakai, Manager terakhir, dsb.) |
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

Metrik yang fiturnya belum dibangun bernilai `value: null` + `available_in_phase` (bukan nol). Objek `safety`
berisi `manager_review_required` (selalu `true`, `manager_review_locked: true`), `allow_unapproved_publish`
(selalu `false`), `publishing_enabled`, `auto_upload_after_approval`, `approval_expiry_days`, `kill_switch`,
`autonomy_mode`.

## CLI administrasi

```bash
uv run python -m backend.app.cli --help
```

`create-manager`, `setup-manager` (interaktif, untuk akun pertama), `reset-password`, `unlock`, `list-users`.
Password dibaca tanpa ditampilkan (atau dari variabel `AICOS_PASSWORD` untuk otomatisasi).
