# Backup & Restore

AI Company OS membuat satu arsip berisi **database** dan **vault Brain**. Backup bisa dibuat manual dari
**Monitoring & Backup → Backup sekarang** (butuh `settings:manage`) atau otomatis oleh housekeeping backend.

## Isi arsip

`BACKUP_PATH/aicos-backup-<waktu UTC>-<id>.tar.gz`:

| Isi              | Keterangan                                                                 |
|------------------|----------------------------------------------------------------------------|
| `manifest.json`  | versi aplikasi, waktu, metode dump, ukuran & SHA-256 dump. Tanpa password. |
| `database.dump`  | `pg_dump --format=custom --no-owner` — dipulihkan dengan `pg_restore`.     |
| `brain/`         | seluruh vault Brain, termasuk `.git` (riwayat versi catatan).             |

File produksi di `STORAGE_PATH` (video, situs) **tidak** ikut — ukurannya besar dan dapat dibuat ulang.
Cadangkan folder itu terpisah bila perlu.

## Konfigurasi (`.env` backend)

| Variabel                      | Default          | Arti                                                          |
|-------------------------------|------------------|---------------------------------------------------------------|
| `BACKUP_PATH`                 | `./backups`      | Folder arsip. Sudah di `.gitignore` — jangan di-commit.       |
| `BACKUP_INTERVAL_HOURS`       | `24`             | Backup otomatis tiap N jam. `0` = hanya manual.               |
| `BACKUP_KEEP`                 | `7`              | Jumlah arsip terbaru yang disimpan; yang lebih lama dirotasi. |
| `BACKUP_PG_DOCKER_CONTAINER`  | `aicos-postgres` | Dipakai bila `pg_dump` tidak terpasang di host.               |

`pg_dump` dicari di PATH. Bila tidak ada (umum di Windows dengan PostgreSQL di Docker), backend menjalankan
`docker exec aicos-postgres pg_dump`. Bila keduanya tidak tersedia, backup **gagal dengan pesan jelas**
di halaman Monitoring — tidak pernah ada arsip tanpa database.

Password database dikirim lewat variabel lingkungan `PGPASSWORD`, tidak lewat argumen perintah, dan tidak
ditulis ke manifest maupun log.

> **Arsip berisi seluruh memori & data perusahaan.** Simpan salinannya di tempat aman (disk terenkripsi atau
> penyimpanan privat). Jangan unggah ke repository publik.

## Restore

Langkah di bawah sudah diuji pada arsip asli: `pg_restore` selesai tanpa error, data dan versi migrasi
(`alembic_version`) kembali, dan vault terekstrak lengkap dengan riwayat Git-nya.

1. **Hentikan backend dan worker** agar tidak ada yang menulis selama restore.
2. **Ekstrak arsip** dan cocokkan SHA-256 dump dengan `manifest.json`:

   Linux / macOS:
   ```bash
   mkdir restore && tar -xzf backups/aicos-backup-XXXX.tar.gz -C restore
   ```
   ```bash
   sha256sum restore/database.dump
   ```

   Windows (PowerShell):
   ```powershell
   mkdir restore; tar -xzf backups\aicos-backup-XXXX.tar.gz -C restore
   ```
   ```powershell
   Get-FileHash restore\database.dump -Algorithm SHA256
   ```

3. **Pulihkan database** ke database kosong (contoh memakai kontainer Docker bawaan):

   ```bash
   docker exec aicos-postgres dropdb -U aicos --if-exists ai_company_os
   ```
   ```bash
   docker exec aicos-postgres createdb -U aicos ai_company_os
   ```
   ```bash
   docker exec -i aicos-postgres pg_restore -U aicos -d ai_company_os --no-owner < restore/database.dump
   ```

   Dengan `pg_restore` di host: `pg_restore -h 127.0.0.1 -U aicos -d ai_company_os --no-owner restore/database.dump`
   (password lewat `PGPASSWORD`).

4. **Pulihkan vault Brain**: pindahkan folder vault lama (jangan langsung dihapus), lalu salin `restore/brain`
   ke `BRAIN_VAULT_PATH`.

   ```bash
   mv brain brain.lama && cp -r restore/brain brain
   ```

5. **Jalankan migrasi** (aman bila sudah terbaru) lalu nyalakan backend:

   ```bash
   uv run alembic upgrade head
   ```

6. Buka **Brain Explorer** dan klik sinkronisasi, atau tunggu sinkronisasi otomatis. Indeks catatan dibangun
   ulang dari file vault.

## Pembersihan & retensi storage

Halaman Monitoring juga mengelola storage (MASTER_PROMPT §9):

- **Otomatis**: hanya file di `storage/temp` yang lebih tua dari `STORAGE_TEMP_RETENTION_HOURS`.
- **Retensi**: versi non-final (ditolak / gagal / dibatalkan / digantikan / gagal QC) yang lebih tua dari
  `STORAGE_RETENTION_DAYS` menjadi *kandidat*. File dihapus **hanya** setelah Manager memilih dan
  mengonfirmasi. Baris versi dan riwayatnya tetap ada di database.
- **Tidak pernah dihapus**: artefak final (approved / published), versi yang sedang diproses atau menunggu
  review, dan catatan Brain.
- **Kuota**: `STORAGE_MAX_GB`, `STORAGE_MAX_TEMP_GB`, `STORAGE_MAX_MISSION_GB`. Bila habis, produksi versi
  baru ditolak dengan pesan jelas; pekerjaan yang sedang berjalan tidak dihentikan.
