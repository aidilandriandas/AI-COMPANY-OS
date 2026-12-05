# Deployment

## Mode A — Local Development (Phase 1, sudah berjalan)

- Windows menjalankan frontend (Vite) dan backend (uvicorn).
- Docker Desktop menjalankan PostgreSQL + pgvector dan Redis (`docker-compose.yml`), hanya di `127.0.0.1`.
- Vault Brain di folder lokal `brain/`, dapat dibuka di Obsidian.
- Provider AI: mock.

Langkah: [WINDOWS_SETUP.md](WINDOWS_SETUP.md).

## Mode B — Hybrid Production (direncanakan)

- Backend, worker, orchestration, PostgreSQL, Redis di server cloud (jaringan privat; database & Redis tidak diekspos ke internet).
- Windows Desktop (Tauri) sebagai Manager Control Center; Web Dashboard sebagai antarmuka tambahan.
- Object storage untuk aset; vault Brain di server dengan Git remote privat/backup.
- HTTPS di depan backend (reverse proxy), autentikasi Manager (Phase 2).

Checklist sebelum production (belum terpenuhi di Phase 1):

- [ ] Autentikasi & RBAC (Phase 2)
- [ ] `APP_ENV=production` dengan `JWT_SECRET`/`ENCRYPTION_KEY` acak ≥ 32 karakter (sudah divalidasi saat start)
- [ ] `APP_DEBUG=false`, `CORS_ORIGINS` hanya domain resmi
- [ ] Dockerfile backend & worker, image dipublikasikan ke registry privat
- [ ] Backup terjadwal database & vault (Phase 10)
- [ ] Monitoring (`/api/v1/health/ready` untuk probe)

Jangan menjadikan PC Windows sebagai server 24/7 untuk produksi.
