# Security

## Prinsip

1. **Review & approval Manager wajib sebelum setiap upload** — terkunci di konfigurasi
   (`REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=true`, `ALLOW_UNAPPROVED_PUBLISH=false`). Nilai lain → aplikasi menolak start.
2. `PUBLISHING_ENABLED=false` dan `KILL_SWITCH=false` secara default.
3. Rahasia hanya di backend (`.env`, nanti: penyimpanan terenkripsi). Tidak pernah di frontend, `VITE_*`, log, atau Brain.
4. Mock provider berlabel jelas `MOCK`; adapter yang belum dibuat tidak pernah dilaporkan sebagai terhubung.
5. Database dan Redis hanya di-bind ke `127.0.0.1` dan tidak boleh diekspos ke internet.

## Sudah diterapkan (Phase 1–2)

| Kontrol | Implementasi |
|---|---|
| Nilai keamanan terkunci | `backend/app/core/config.py` (`UnsafeConfigurationError`) |
| Rahasia kuat di staging/production | Validasi panjang minimal 32 karakter |
| Rahasia tidak bocor | `SecretStr` di settings; sensor di logger (nilai dikenal + pola `sk-…`, `Bearer …`, `api_key=…`, password di URL database/Redis) |
| CORS terbatas | Daftar origin eksplisit (`CORS_ORIGINS`) |
| Port lokal saja | `docker-compose.yml` bind `127.0.0.1` |
| Pesan error aman | Error tak tertangani → `500` generik + `request_id`, detail hanya di log |
| `.gitignore` | `.env`, `storage/`, `brain/`, `logs/` tidak di-commit |
| `.env` | Rahasia acak dibuat skrip setup; di Linux/macOS izin file `600` |
| Password | Argon2id; kebijakan min. 12 karakter, 3 jenis karakter, tidak memuat username/email; tidak pernah dicatat |
| Login | Pesan error sama untuk user tak dikenal & password salah (+ waktu respons disamakan); kunci 15 menit setelah 5 kali gagal |
| Token | Access JWT HS256 15 menit (algoritma dikunci, `none` ditolak, issuer & `typ` diperiksa); refresh token opaque di cookie `HttpOnly`+`SameSite=Strict`, disimpan sebagai SHA-256 |
| Sesi | Divalidasi di database setiap request; logout, ganti password, dan menonaktifkan user mencabut sesi seketika |
| Pencurian refresh token | Rotasi setiap refresh; pemakaian ulang token lama mencabut **semua** sesi user + audit `auth.refresh_reuse_detected` |
| Access token di frontend | Hanya di memori (tidak di localStorage) |
| RBAC | Role `manager` / `operator` / `viewer`; `approval:decide`, `settings:manage`, `users:manage` hanya Manager (dicek saat startup dan di tes) |
| Akun manusia saja | `account_type = 'human'` (constraint DB). AI Employee tidak dapat login atau menyetujui apa pun |
| Manager terakhir | Tidak bisa dinonaktifkan / diturunkan role-nya; user tidak bisa menonaktifkan dirinya sendiri |
| Audit log | Login (sukses/gagal/terkunci), logout, refresh reuse, ganti/reset password, user create/update, sesi dicabut, akses ditolak (403). Ditulis dalam transaksi terpisah sehingga event gagal tetap tercatat. Tabel append-only (trigger menolak UPDATE/DELETE/TRUNCATE) |
| Endpoint | Semua endpoint data membutuhkan login; publik hanya `/health/live`, `/health/ready` (tanpa detail), `/system/info`, login & refresh |
| Production | Menolak start tanpa `JWT_SECRET`/`ENCRYPTION_KEY` kuat atau dengan `AUTH_COOKIE_SECURE=false` |

## Belum diterapkan (fase berikutnya)

- Pembatasan laju (rate limit) per IP di level reverse proxy, 2FA untuk Manager — dipertimbangkan sebelum production.
- Role database terpisah (bukan pemilik tabel) agar trigger audit tidak bisa dimatikan aplikasi — Phase 10.
- Enkripsi OAuth token & kredensial provider — Phase 8/9.
- Secret scanner Brain & label `trust` — Phase 3.
- Policy Engine (R0–R5), Kill Switch aktif, approval terikat hash — Phase 4 & 8.
- Backup database & vault — Phase 10.

## Melaporkan masalah

Jangan menempelkan isi `.env` atau API key ke issue/chat. Sertakan `request_id` dari respons atau log.
