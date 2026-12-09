# AI Company OS — Desktop (Tauri 2)

Jendela desktop native untuk AI Company OS. **Bukan** salinan aplikasi: ia membuka dashboard yang disajikan
backend AI Company OS, sehingga desktop dan browser selalu memakai kode, data, dan aturan keamanan yang sama.

## Cara kerja

1. Aplikasi membuka **splash lokal** (`splash/`) yang menunggu backend siap (default `http://127.0.0.1:8000`,
   bisa diganti dan disimpan).
2. Setelah backend menjawab, jendela membuka dashboard dari backend (`SERVE_FRONTEND=true` menyajikan
   `apps/web/dist`). Satu origin → cookie refresh `SameSite=strict`, WebSocket AI Office, dan CORS bekerja
   tanpa pengecualian.
3. Navigasi jendela dibatasi ke origin backend itu; tautan lain (mis. OAuth YouTube, situs yang dideploy)
   dibuka di browser sistem.

Keamanan:

- Tidak ada API key atau rahasia di aplikasi desktop. Semua tetap di `.env` backend.
- Halaman backend (remote) **tidak** mendapat izin IPC Tauri; hanya splash lokal yang boleh memanggil
  perintah `set_backend` (`src-tauri/capabilities/default.json`).
- CSP splash ketat: hanya skrip/gaya lokal, tanpa inline script.

## Yang TIDAK dibundel

Installer hanya berisi jendela desktop. Backend (Python), PostgreSQL, dan Redis tetap dipasang dengan
`scripts/windows/setup.ps1` (atau `scripts/linux/setup.sh`) dan berjalan terpisah — di komputer yang sama
atau di server. Membundel seluruh stack sebagai sidecar belum dilakukan.

## Menjalankan

Siapkan backend yang menyajikan dashboard (sekali build frontend):

Windows (PowerShell):
```powershell
npm --prefix apps/web run build
```
```powershell
.\scripts\windows\start-infra.ps1
```
```powershell
.\scripts\windows\start-backend.ps1
```
```powershell
.\scripts\windows\start-worker.ps1
```

Linux:
```bash
npm --prefix apps/web run build
```
```bash
./scripts/linux/start-infra.sh && ./scripts/linux/start-backend.sh
```

Lalu aplikasi desktop (butuh Rust stable + Node 20+; di Linux juga `libwebkit2gtk-4.1-dev`):

```bash
cd apps/desktop && npm ci && npx tauri dev
```

## Membangun installer

| Platform | Perintah                                   | Hasil                                                 |
|----------|--------------------------------------------|-------------------------------------------------------|
| Windows  | `npx tauri build --bundles nsis,msi`       | `src-tauri/target/release/bundle/{nsis,msi}/`         |
| Linux    | `npx tauri build --bundles deb,appimage`   | `src-tauri/target/release/bundle/{deb,appimage}/`     |

Installer Windows harus dibangun **di Windows** (WebView2 + toolchain MSVC). Workflow
`.github/workflows/desktop.yml` membangun keduanya di GitHub Actions (manual atau saat tag `v*`).

Ikon dibuat dari logo orisinal `icons-src/app-icon.svg` (`npm run icons` setelah mengekspor PNG 1024 px).

## Status verifikasi

Linux: `cargo build`, jendela (splash → dashboard dari backend), dan paket `.deb` (dipasang & dijalankan) sudah
diuji. Installer Windows (NSIS/MSI) **belum dijalankan di mesin Windows sungguhan** — dibangun lewat GitHub Actions
(`.github/workflows/desktop.yml`). Rincian di bagian "Desktop" `docs/TESTING.md`.
