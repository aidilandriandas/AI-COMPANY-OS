# Testing

## Menjalankan semua tes

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\run-tests.ps1
```

Linux:

```bash
make test
```

Syarat: `docker compose up -d` (tes integrasi). E2E butuh backend berjalan dan akun Manager di
`AICOS_E2E_USER` / `AICOS_E2E_PASSWORD`; tanpa itu tes E2E di-skip dengan pesan jelas.

Tes backend memakai database **terpisah** `ai_company_os_test` yang dibuat ulang setiap kali pytest berjalan,
sehingga data development tidak tersentuh.

## Jenis tes

| Jenis | Perintah | Lokasi | Isi |
|---|---|---|---|
| Lint Python | `uv run ruff check .` | — | ruff (E, F, I, B, UP) |
| Unit & API backend | `uv run pytest` | `backend/tests/` | Konfigurasi terkunci, health check, timeout, dashboard, CORS, Brain vault, provider mock, sensor rahasia di log, rahasia di frontend |
| Auth | `uv run pytest backend/tests/test_auth.py` | | Argon2, kebijakan password, login sukses/gagal, pesan seragam, lockout, user nonaktif, token palsu/kedaluwarsa/`alg=none`, logout seketika, rotasi refresh, deteksi reuse, hash token, sesi, ganti password |
| RBAC & audit | `uv run pytest backend/tests/test_rbac.py` | | Katalog = database, operator/viewer ditolak, 403 tercatat, kelola user, Manager terakhir dilindungi, filter & paginasi audit, audit append-only (UPDATE/DELETE/TRUNCATE ditolak) |
| Integrasi | `uv run pytest -m integration` | `backend/tests/test_integration_infra.py` | PostgreSQL nyata (query, transaksi, pgvector), Redis nyata (set/get/TTL), health endpoint end-to-end. **Di-skip dengan pesan jelas** bila Docker tidak berjalan. |
| Typecheck frontend | `npm run typecheck` | `apps/web` | TypeScript strict |
| Unit frontend | `npm test` | `apps/web/src/*.test.tsx` | Vitest + Testing Library: redirect ke login, login sukses/gagal, token tidak di localStorage, refresh otomatis saat 401, menu & halaman sesuai permission, logout, backend mati, buat user, audit log |
| E2E | `npm run test:e2e` | `apps/web/e2e/` | Playwright + backend nyata: login, dashboard, sesi bertahan setelah reload, audit log, users, logout, password salah |

## Tes keamanan yang sudah ada

- Endpoint data menolak request tanpa login (401) dan tanpa permission (403, tercatat di audit).
- Hanya Manager yang punya `approval:decide`; operator/viewer tidak bisa membuat user atau membaca audit.
- Password dan token tidak pernah muncul di respons API maupun audit log.

- Aplikasi menolak start bila `REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=false` atau `ALLOW_UNAPPROVED_PUBLISH=true`.
- Production/staging menolak start tanpa `JWT_SECRET`/`ENCRYPTION_KEY` kuat.
- API key tidak muncul di respons API, OpenAPI, `repr` settings, maupun file log (termasuk stack trace).
- Tidak ada variabel `VITE_*` bernama rahasia dan bundle frontend tidak berisi nama rahasia backend.
- CORS hanya mengizinkan origin yang dikonfigurasi.

Tes keamanan untuk approval, publishing, RBAC, Brain, dan AI Office ditambahkan di fase terkait
(daftar lengkap: [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 15).
