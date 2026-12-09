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

`waiting_approval` diisi Mission Builder (Phase 5): AI CEO menyusun rencana, Manager menyetujui
(→ `running`) atau menolak (→ `draft`). Misi `running` harus dijeda dulu sebelum diarsipkan. Misi diarsipkan tidak dapat diubah dan tidak
pernah dihapus permanen. Status `running` belum menjalankan agent apa pun sampai orchestration Phase 6.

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
dapat diubah Manager. Departemen/role (`ai_engine/agent_templates/builtin.py` → `MISSION_TEMPLATE_ROLES`) dan
`workflow` (`ai_engine/workflows/builtin.py`) dipakai AI CEO untuk menyusun Mission Plan.

## Menambah template bawaan

1. Tambahkan dict baru di `BUILTIN_TEMPLATES` (`key` unik huruf kecil-tanda hubung).
2. Restart backend — template tersinkron otomatis.
3. Tambahkan tes bila template punya aturan khusus.

## Workflow per template

Setiap tahap: `key`, `name`, `roles` (agent template key), `risk_level`, `note`. Content Factory:
research (R0) → fact-check (R0) → script → voice (R2) → visual (R2) → subtitle → edit (FFmpeg) → QC →
metadata → **review Manager (R3, wajib)** → publish (R3) → analytics (R0). Runtime-nya dibangun di Phase 6.

## Mission Builder (Phase 5)

1. Manager membuat misi (Draft) lalu klik **Minta AI CEO menyusun rencana**.
2. AI CEO (planner **MOCK**, `ai_engine/agents/planner.py`) memakai template (atau kata kunci tujuan untuk
   Blank Mission), konteks Brain, dan matriks policy → rencana v1. Misi menjadi *Menunggu Approval*.
3. Manager boleh mengubah departemen, employee, dan tugas awal; validasi: template harus ada, risiko tugas ≤
   risiko maks. peran, tidak ada rahasia.
4. **Approve** → employee direkrut (memori `02-agents/<kode>.md`), tugas dibuat (`01-missions/<slug>/tasks/`),
   `01-missions/<slug>/plan.md` ditulis, misi *Berjalan*. **Tolak** → kembali Draft. Rencana ulang untuk misi
   yang sudah berjalan hanya menambah employee yang belum ada.

## Ekspor / impor

Di Employee Center → Agent Template Library: tombol YAML/JSON per template, dan kotak Import (file atau tempel).
Format: `aicos.mission-template/v1` dan `aicos.agent-template/v1`. Import selalu membuat template **kustom**
baru (key bentrok → 409; isi key baru), divalidasi (tingkat risiko, periode KPI, ukuran, rahasia).
