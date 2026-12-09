# Approval Center & Publishing (Phase 8)

Video yang lulus QC **tidak pernah** diunggah sebelum Human Manager menontonnya dan menyetujuinya. Aturan
`REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=true` dan `ALLOW_UNAPPROVED_PUBLISH=false` terkunci: aplikasi menolak start
bila diubah.

| Approval Center | Publishing Center |
|---|---|
| ![Approval Center](images/phase8-approval.png) | ![Publishing Center](images/phase8-publishing.png) |
| **Rencana upload per platform** | **Notifikasi** |
| ![Rencana upload](images/phase8-review-plan.png) | ![Notifikasi](images/phase8-notifications.png) |

## Alur

```
QC lulus + metadata ─▶ Review Package (MENUNGGU REVIEW) ─▶ notifikasi
        │
Approval Center: tonton video · tanda waktu · naskah & subtitle · fakta & sumber · QC · aset & hak
                 · metadata per platform (bisa diedit Manager → revisi baru) · rencana upload · biaya · perubahan & riwayat
        │
        ├─ Setujui  : checklist wajib lengkap + pilih platform + sekarang/jadwal
        │             → approval terikat ID versi + SHA-256 video + hash metadata per platform, berlaku APPROVAL_EXPIRY_DAYS
        │             → job publikasi per platform (API otomatis atau Manual) + catatan Brain
        ├─ Minta revisi: catatan + tanda waktu → versi baru diproduksi otomatis → masuk antrean review lagi
        └─ Tolak    : alasan wajib → disimpan ke Brain 05-learnings/content-rejections/<tanggal>-<konten>-v<N>.md
        │
Penjadwal (tiap PUBLISH_TICK_SECONDS) ─▶ job jatuh tempo ─▶ antrean worker ─▶ VALIDASI ULANG ─▶ adapter platform
```

**Batch review**: antrean ditinjau satu per satu (tombol ← / →, "x dari N"). Tidak ada tombol "Setujui semua".

## Validasi ulang tepat sebelum upload

Setiap job diperiksa lagi di worker, sesaat sebelum adapter dipanggil:

1. Approval masih `approved` dan belum kedaluwarsa (kedaluwarsa → job dibatalkan, review kembali ke antrean).
2. Platform termasuk yang disetujui.
3. SHA-256 file video di disk **sama** dengan saat disetujui, dan hash metadata platform tidak berubah
   (berubah → approval `invalidated`, job dibatalkan, review baru dibuat untuk file yang sekarang).
4. Kill Switch (global & misi) mati dan Policy Engine mengizinkan R3 setelah approval.
5. `PUBLISHING_ENABLED=true` (false → job `blocked`, bisa di-Retry setelah diaktifkan).
6. Akun platform masih terhubung; jendela waktu & batas harian dihormati (di luar jendela → dijadwal ulang).

Idempotensi: setiap job punya `idempotency_key` = SHA-256(approval + platform + hash video). Klaim job memakai
kunci baris (`SKIP LOCKED`), sehingga satu video tidak pernah diunggah dua kali walau worker berjalan ganda.
Upload yang macet > 30 menit ditandai `failed` (tidak diulang otomatis — Manager memeriksa platform dulu lalu Retry).

## Platform

| Platform | Upload otomatis | Keterangan |
|---|---|---|
| YouTube Shorts | **YouTube Data API v3** (OAuth resmi, resumable upload) | Butuh `YOUTUBE_CLIENT_ID`/`YOUTUBE_CLIENT_SECRET` |
| TikTok | — (Manual) | Content Posting API butuh aplikasi developer yang diaudit TikTok |
| Instagram Reels | — (Manual) | Graph API butuh akun Business/Creator + App yang ditinjau + video di URL publik |
| Facebook Reels | — (Manual) | Reels API butuh Page + App yang ditinjau |

Semua platform punya adapter **MOCK** ("Hubungkan akun MOCK (uji)") untuk menguji alur end-to-end tanpa upload sungguhan.
Hasilnya selalu berlabel **MOCK** dan berupa bukti JSON di `storage/published-mock/<platform>/<kunci>.json`.
**Tidak ada otomasi browser** — hanya API resmi.

### Manual Publishing Mode

Job manual berstatus **Siap upload manual**. Tombol **Paket manual** berisi: unduh video persis yang disetujui
(diverifikasi hash), thumbnail, judul/caption/hashtag dengan tombol Salin, tautan ke halaman upload resmi, waktu
yang disarankan, dan masa berlaku approval. Setelah tayang, tempel URL postingan → **Tandai terpublikasi**.

## Menghubungkan YouTube (OAuth)

1. Buka <https://console.cloud.google.com/> → buat project.
2. **APIs & Services → Library** → aktifkan **YouTube Data API v3**.
3. **OAuth consent screen** → External → isi nama aplikasi & email dukungan → tambahkan scope
   `youtube.upload` dan `youtube.readonly` → tambahkan akun Google Anda sebagai **Test user**.
4. **Credentials → Create credentials → OAuth client ID → Web application**.
   Authorized redirect URI: `http://127.0.0.1:8000/api/v1/publishing/oauth/youtube_shorts/callback`
   (ganti host bila `OAUTH_REDIRECT_BASE_URL` berbeda).
5. Isi di `.env` backend (jangan pernah di variabel `VITE_` dan jangan di-commit):
   ```
   YOUTUBE_CLIENT_ID=...
   YOUTUBE_CLIENT_SECRET=...
   ```
   lalu restart backend dan worker.
6. Publishing Center → YouTube Shorts → **Hubungkan YouTube (OAuth)** → login & izinkan di halaman Google →
   kembali ke Publishing Center → ubah Mode ke **API otomatis**.
7. Aktifkan upload: `PUBLISHING_ENABLED=true` di `.env`, restart.

Catatan Google: project yang belum diaudit hanya dapat mengunggah video **privat**, dan kuota harian API terbatas
(upload ≈ 1.600 unit dari 10.000). Kuota habis dianggap error sementara (dicoba lagi dengan backoff).

Keamanan OAuth: alur authorization code + **PKCE** dengan `state` sekali pakai (10 menit, disimpan sebagai hash).
Access/refresh token dienkripsi (Fernet, kunci turunan HKDF dari `ENCRYPTION_KEY`) dan **tidak pernah** dikirim ke
browser. Memutus akun mencabut token di Google.

## Jadwal

Per platform: mode (Manual/API), batas upload per hari, jendela waktu (mis. 08:00–21:00, zona `APP_TIMEZONE`),
jam default, visibilitas. "Slot terdekat" memilih waktu paling awal di dalam jendela yang belum melewati batas harian;
"Jadwalkan pada" memakai waktu yang dipilih Manager (tetap dibatasi jendela & kuota).

## Status

| Review | Arti |
|---|---|
| Menunggu review | Paket siap ditonton |
| Disetujui | Terikat hash; job dibuat |
| Diminta revisi / Ditolak | Keputusan Manager |
| Kedaluwarsa | Lewat `APPROVAL_EXPIRY_DAYS` sebelum semua job tayang |
| Tidak valid | File/metadata berubah setelah disetujui |
| Digantikan versi baru | Ada versi lebih baru, atau misi/konten diarsipkan |

| Job | Arti |
|---|---|
| Terjadwal → Antre → Mengunggah → Terpublikasi | Alur API |
| Siap upload manual → Terpublikasi | Alur manual |
| Ditahan | `PUBLISHING_ENABLED=false`, Kill Switch, atau akun terputus — bisa di-Retry |
| Gagal | Percobaan habis (`PUBLISH_MAX_ATTEMPTS`) atau error permanen — bisa di-Retry |
| Dibatalkan | Oleh Manager, revisi, kedaluwarsa, atau arsip |

## Batasan yang diketahui

- Adapter YouTube diuji terhadap protokol API (simulasi HTTP), **belum** dengan akun Google sungguhan.
- TikTok/Instagram/Facebook memakai Manual Publishing (plus MOCK untuk uji) sampai akses API resmi tersedia.
- Satu akun per platform. Biaya per konten = 0 (provider lokal/MOCK); pencatatan biaya nyata di Phase 10.
- Penjadwal berjalan di dalam proses API (satu instance).
