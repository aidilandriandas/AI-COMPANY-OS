# Policy & Autonomy

Spesifikasi: [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 6. **Phase 4** membangun Policy Engine dasar dan
Kill Switch. Approval Center + Review Package + auto upload dibangun di **Phase 8**.

Kode: `backend/app/policy/rules.py` (aturan murni), `backend/app/services/policy.py` (evaluasi, override,
Kill Switch, keputusan), `backend/app/api/mission_routes.py` (API), UI di **Settings** dan **Mission Center**.

## Tingkat risiko & mode

| Level | Contoh | Bawaan | Bisa diubah Manager? |
|---|---|---|---|
| R0 Read | riset, membaca, analisis | Otomatis | Ya |
| R1 Internal Write | naskah, kode, memori, render | Otomatis | Ya |
| R2 Spend | memanggil API berbayar | Otomatis | Ya |
| R3 Publish | upload, posting, deploy publik | Butuh approval | **Terkunci** — minimal "butuh approval" |
| R4 External Communication | email/DM, membalas komentar | Butuh approval | Ya |
| R5 Critical | pembayaran, akun, domain/iklan, kontrak, hapus data produksi | Butuh approval | **Terkunci** — minimal "butuh approval" |

Mode: `auto` (Otomatis) < `approval` (Butuh approval Manager) < `blocked` (Dilarang).

**Mode efektif** = override misi → override global → bawaan, lalu dinaikkan ke batas minimum level
(`max(mode, floor)`). Jadi R3/R5 **tidak pernah** otomatis, berlapis tiga:

1. API/service menolak perubahan R3/R5 ke `auto` (422, dicatat di audit sebagai `denied`).
2. Database menolak baris `autonomy_policies` R3/R5 bermode `auto` (CHECK constraint `locked_levels_never_auto`).
3. Saat evaluasi, mode tersimpan apa pun (termasuk yang dimanipulasi) dinaikkan ke batas minimum; nilai tak
   dikenal diperlakukan sebagai `blocked`.

Mengetatkan R3/R5 menjadi `blocked` tetap boleh.

## Urutan evaluasi (`evaluate`)

1. Level tidak dikenal → ditolak.
2. Mode efektif dari matriks policy (lihat di atas).
3. **Kill Switch** global (dashboard atau `KILL_SWITCH=true` di `.env`) atau Kill Switch misi aktif → R2–R5 `blocked`.
4. Misi berstatus `paused`, `completed`, atau `archived` → hanya R0 yang diizinkan.

Hasil: `allowed`, `requires_approval`, atau `blocked`, lengkap dengan alasan.

- `POST /api/v1/policy/evaluate` = simulasi (dry-run), tidak mencatat apa pun (Settings → *Simulasi Policy*).
- `request_action(...)` (service) = titik masuk untuk AI Employee / workflow mulai Phase 5–6: mengevaluasi lalu
  mencatat `action_requests` berstatus `allowed` / `pending` / `blocked`. Payload disensor dari kunci sensitif.

## Keputusan Manager

`POST /api/v1/action-requests/{id}/decision` (`approve` / `reject`), permission `approval:decide`:

- Hanya **akun manusia**; AI Employee, AI CEO, atau sistem selalu ditolak (juga bila "menyamar" dengan permission).
- Policy dievaluasi ulang saat approve: bila kini diblokir (mis. Kill Switch aktif, misi dijeda) → 409.
- **R3 tidak dapat di-approve di sini** (409). Publikasi wajib lewat Approval Center dengan Review Package
  dan approval terikat hash artefak (Phase 8). R3 boleh ditolak.
- Permintaan yang sudah diputuskan tidak dapat diputuskan lagi.

## Kill Switch

| Jenis | Cara | Efek |
|---|---|---|
| Global (dashboard) | Settings → Kill Switch Global, alasan wajib | R2–R5 di semua misi diblokir seketika; semua permintaan R2–R5 `pending` dibatalkan |
| Global (`.env`) | `KILL_SWITCH=true` + restart | Sama; **tidak dapat dimatikan dari dashboard** |
| Per misi | Mission Center → Kill Switch misi | R2–R5 misi itu saja; permintaan `pending` misi itu dibatalkan |

Aturan kendali: Manager (`kill_switch:toggle`) boleh menyalakan & mematikan; sistem (mis. Budget Engine
nanti) hanya boleh **menyalakan**; AI Employee tidak boleh mengendalikan Kill Switch sama sekali. Semua
perubahan masuk audit log. Saat aktif, banner merah tampil di semua halaman dashboard.

R0–R1 (membaca, menulis internal) tetap berjalan supaya pekerjaan tidak hilang dan Brain tetap bisa diperbarui.

## Siapa boleh apa

| Tindakan | Manager | Operator | Viewer | AI Employee |
|---|---|---|---|---|
| Lihat misi & antrean keputusan | ✓ | ✓ | ✓ | — |
| Lihat policy & settings | ✓ | ✓ | — | — |
| Ubah policy / settings | ✓ | — | — | **tidak pernah** |
| Kelola misi | ✓ | — | — | — |
| Kill Switch | ✓ | — | — | **tidak pernah** |
| Approve / Reject | ✓ | — | — | **tidak pernah** |

## Settings runtime

Nilai efektif = override database (diubah Manager di Settings) atau `.env`. Bisa diubah dari dashboard:
`approval_expiry_days`, `daily_video_target`, `max_concurrent_workers`, `max_concurrent_render_jobs`
(`settings:manage`), `daily_budget_limit`, `monthly_budget_limit` (`budget:manage`). Tombol *Kembali ke .env*
menghapus override. Aturan terkunci, rahasia, `PUBLISHING_ENABLED`, dan provider **tidak** dapat diubah dari
dashboard (403 + audit).

## Belum ada (fase berikutnya)

- Penegakan budget otomatis untuk R2 (berhenti saat budget habis): Budget Engine, Phase 10.
- Approval Center, Review Package, approval terikat hash + masa berlaku, auto upload: Phase 8.
- Notifikasi saat permintaan masuk antrean: Phase 6/8.
