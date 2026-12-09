# Missions & Mission Templates

Spesifikasi: [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 4. **Phase 4** membangun Mission Core (misi, KPI,
anggaran, status, Mission Center, Mission Switcher). Agent Template Library, Mission Builder (AI CEO) dan
ekspor/impor template YAML/JSON dibangun di **Phase 5**.

## Misi

Setiap misi menyimpan: nama, slug, tujuan (bahasa natural), template asal, KPI (nama, target, satuan,
periode harian/mingguan/bulanan/total, nilai saat ini), anggaran harian/bulanan/total (USD, kosong = tanpa
batas), status, Kill Switch misi, dan override policy per misi.

Saat dibuat, Mission Center menulis catatan Brain `01-missions/<slug>/mission.md` (tujuan, KPI, anggaran,
struktur departemen dari template). Bila catatan itu sudah ada (mis. dibuat manual di Obsidian), catatan
**tidak ditimpa**. Teks misi yang tampak berisi rahasia ditolak.

KPI `current_value` kosong = **belum diukur**; dashboard menampilkannya apa adanya (tanpa angka palsu).
Pengukuran otomatis oleh Analytics di Phase 10.

### Status

```
draft ──start──▶ running ──pause──▶ paused ──start──▶ running
  │                 └──complete──▶ completed ──archive──▶ archived
  └──archive──▶ archived            paused ──complete/archive──▶ …
```

`planning` dan `waiting_approval` disiapkan untuk Mission Builder (Phase 5): AI CEO menyusun rencana, Manager
menyetujui. Misi `running` harus dijeda dulu sebelum diarsipkan. Misi diarsipkan tidak dapat diubah dan tidak
pernah dihapus permanen. Di Phase 4, status `running` belum menjalankan agent apa pun (orchestration Phase 6).

## Template bawaan

Didefinisikan sebagai data di `backend/app/services/mission_templates.py` dan disinkronkan ke tabel
`mission_templates` setiap backend start (upsert per `key`; naikkan `version` untuk memperbarui).

| Key | Nama | KPI bawaan |
|---|---|---|
| `content-factory` | Content Factory | Video lolos QC 5/hari, skor QC 85/minggu |
| `startup-builder` | Startup Builder | 1 ide tervalidasi, 1 landing page |
| `website-growth` | Website + Growth | 20 artikel, 100 pengunjung/minggu |
| `blank` | Blank Mission | — |

Template mengisi nilai awal form (nama, tujuan dengan `<placeholder>` yang wajib diganti, KPI); semuanya
dapat diubah Manager. Daftar departemen/role di template baru deskripsi — AI Employee dibuat di Phase 5.

## Menambah template bawaan

1. Tambahkan dict baru di `BUILTIN_TEMPLATES` (`key` unik huruf kecil-tanda hubung).
2. Restart backend — template tersinkron otomatis.
3. Tambahkan tes bila template punya aturan khusus.
