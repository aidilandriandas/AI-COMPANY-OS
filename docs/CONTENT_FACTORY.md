# Content Factory & Content & Asset Library (Phase 7)

Tim AI di misi **Content Factory** memproduksi video pendek vertikal (9:16, 30–60 detik) **sendiri**:
riset → cek fakta → naskah → suara → visual → subtitle → render → QC → metadata. Hasilnya bisa ditonton,
diperiksa, dan diunduh di halaman **Content & Asset Library** (`/library`). Tidak ada upload di fase ini —
video berhenti di status **Siap review** dan masuk Approval Center (Phase 8, lihat [PUBLISHING.md](PUBLISHING.md)).

## Cara memakai

1. **Mission Center → Misi baru → template Content Factory**, isi tujuan, lalu approve rencana AI CEO
   (tim produksi direkrut otomatis). Jalankan misi (status *Berjalan*).
2. Buka **Content & Assets** → **+ Buat video**. Isi:
   - **Judul**, **Topik**, **Sudut cerita** (opsional);
   - **Klaim fakta** + **URL sumber** (http/https) + nama sumber. Klaim tanpa sumber tidak dipakai di naskah;
     klaim penting tanpa sumber membuat QC **gagal** (hard-fail);
   - platform tujuan (YouTube Shorts, TikTok, Instagram Reels, Facebook Reels).
3. Klik **Mulai produksi**. Progres 9 tahap terlihat real-time di tab **Progres**, di **AI Office**, dan
   **Production Monitor** (setiap tahap dikerjakan satu AI Employee, misalnya Wira (Voice Artist)).
4. Setelah selesai: tonton video (**Final 1080×1920** atau **Preview ringan**), periksa tab **Naskah**,
   **Fakta & sumber**, **QC**, **Aset & hak**, **Metadata**, **Versi**, lalu **Unduh MP4**.
5. Kurang puas? Tulis catatan lalu **Produksi ulang** → versi baru (v2, v3, …); versi lama tetap tersimpan.

Butuh worker berjalan (`make worker` / `scripts\windows\start-worker.ps1`) atau `ORCHESTRATOR_QUEUE=thread`.

## Di mana file videonya?

```
storage/videos/<slug-misi>/<slug-konten>/v<N>/
├── video.mp4            # final: H.264 + AAC, 1080×1920, 30 fps, subtitle terbakar
├── preview.mp4          # ringan 540×960 untuk pratinjau cepat
├── script.json          # naskah per adegan + klaim yang dipakai
├── metadata.json        # judul/deskripsi/tag per platform + hash
├── audio/voice.wav      # narasi lengkap (dinormalisasi −16 LUFS) + audio/scene-NN.wav per adegan
├── images/scene-NN.png  # kartu visual per adegan + images/thumbnail.png
└── subtitles/subtitles.srt, subtitles.ass
```

Setiap file dicatat di tabel `media_assets` dengan SHA-256, ukuran, lisensi, dan label MOCK bila ada.
Catatan produksi (brief, hasil tiap tahap) juga tertulis di Brain: `01-missions/<misi>/content/<konten>.md`.

## Alat yang dipakai (lokal & gratis)

| Tahap | Alat | Status |
|---|---|---|
| Riset & cek fakta | Brief Manager + catatan Brain tepercaya | Pencarian web **MOCK** (belum ada riset web otomatis) |
| Naskah | Template `mock-template-v1` | **MOCK** (tanpa LLM) — tidak pernah mengarang fakta |
| Suara | `TTS_PROVIDER=auto`: Piper → **eSpeak NG** → MOCK | eSpeak NG diuji; Piper: adapter ada, **belum diuji** (model suara harus diunduh manual) |
| Visual & thumbnail | Pillow (gradien, bentuk, teks, font DejaVu) | Orisinal, lisensi `owned-generated` |
| Subtitle | SRT + ASS dari naskah & durasi audio nyata | |
| Render | **FFmpeg** (`libx264`, `aac`, filter `subtitles`) | Gerak pelan (pan) per adegan |
| QC | ffprobe, loudness, deteksi frame hitam, skor berbobot | |
| Metadata | Template `mock-seo-v1` per platform | **MOCK** |

MOCK selalu diberi label di UI dan di QC.

### Memakai suara Piper (opsional, lebih natural)

1. Pasang Piper (`uv pip install piper-tts` atau executable dari rilis Piper).
2. Unduh model suara Bahasa Indonesia (`id_ID-*.onnx` + `.onnx.json`) dari repository suara Piper.
3. Isi `.env`: `TTS_PIPER_MODEL=C:\path\ke\id_ID-....onnx` (dan `TTS_PIPER_PATH` bila `piper` tidak di PATH).
4. Restart backend & worker. Panel **Alat produksi** di Library akan menampilkan Piper.

## Quality Control

| Kategori | Bobot | Contoh pemeriksaan |
|---|---|---|
| Akurasi fakta | 25 | klaim terverifikasi, sumber, kepercayaan |
| Storytelling | 20 | hook, struktur, durasi, penutup |
| Audio | 15 | suara nyata vs MOCK, tidak senyap, loudness |
| Visual | 15 | resolusi, frame hitam, jumlah adegan |
| Subtitle | 10 | cocok dengan narasi, dalam durasi |
| Hak aset | 10 | semua aset berlisensi yang diizinkan |
| Teknis | 5 | codec, fps, durasi 30–60 dtk, decode tanpa error |

**Lulus = skor ≥ 85 dan tanpa hard-fail.** Hard-fail: fakta penting tidak terverifikasi, tidak ada fakta terverifikasi,
klaim tak terverifikasi dipakai, aset tanpa lisensi yang diizinkan, audio/video rusak atau senyap, subtitle tidak cocok.
Gagal QC → status **QC gagal**, tidak pernah masuk review; perbaiki brief lalu **Produksi ulang**.

## Status konten

`Diproduksi` → `Siap review` (lulus QC) · `QC gagal` · `Gagal` (alat tidak ada / error; perbaiki lalu **Retry** run di
Production Monitor) · `Dibatalkan` (misi diarsipkan/diselesaikan saat produksi berjalan) · `Arsip`.

## Keamanan

- Video diputar lewat **URL bertanda tangan** berumur pendek (`MEDIA_URL_TTL_SECONDS`); token login tidak pernah ada di URL.
- Brief berisi rahasia ditolak; URL sumber hanya http/https; hanya akun manusia yang bisa membuat, memproduksi ulang,
  atau mengarsipkan konten.
- `storage/` tidak di-commit ke Git.
- Tidak ada upload otomatis: `REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=true` dan `ALLOW_UNAPPROVED_PUBLISH=false` tetap terkunci.
