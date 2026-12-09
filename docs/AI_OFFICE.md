# AI Office

Kantor visual perusahaan AI. Spesifikasi lengkap: [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 7A.
Status: **v1 (Phase 5)** selesai. v2 (event real-time, animasi bekerja/meeting) di Phase 6, v3 di Phase 10.

![AI Office v1](images/phase5-office.png)

## Prinsip

- **Dibangun dari data, bukan hardcode.** Lantai = misi, ruangan = departemen, meja = AI Employee
  (`GET /api/v1/office`). Misi baru otomatis punya lantai setelah Mission Plan-nya di-approve.
- **Status jujur.** Warna titik avatar = `ai_employees.status` dari backend. Tidak ada animasi acak;
  sampai runtime agent ada (Phase 6) semua employee aktif berstatus **Siaga**.
- **Tanpa animation loop.** Denah SVG statis; diperbarui lewat polling tiap 10 detik (berhenti saat tab
  tidak terlihat). WebSocket/SSE menyusul di Phase 6.
- **Aset orisinal.** Avatar & perabot digambar sendiri dengan SVG (bentuk geometris + palet sendiri);
  tidak memakai sprite/karakter game atau merek apa pun. Nama panggilan avatar (Arsa, Bima, …) generik.

## Fitur v1

| Fitur | Keterangan |
|---|---|
| Lantai Eksekutif | AI CEO (Arsa), AI Operations Manager (Lintang), AI Brain Keeper (Nara) — dibuat otomatis saat backend start, tidak bisa dinonaktifkan |
| Lantai per misi | Hanya misi yang punya employee; Mission Switcher memfilter satu misi |
| Avatar | Warna deterministik dari kode employee, mahkota kecil untuk eksekutif, titik status, lencana jumlah tugas terbuka |
| Panel detail | Klik/Enter pada avatar: profil, status, provider (label **MOCK**), skill, tools, system prompt, catatan Brain, tugas; Manager dapat mengubah profil & menonaktifkan |
| List View | Tab **Daftar**: tabel semua employee (lantai/ruangan, status, tugas saat ini) — alternatif yang ringan & aksesibel |
| Kill Switch | Tombol di kantor (butuh `kill_switch:toggle`), wajib alasan + konfirmasi |
| `OFFICE_ENABLED=false` | Endpoint mengembalikan `enabled: false` tanpa lantai; UI menyarankan Employee Center |

## Aksesibilitas

Setiap avatar adalah `role="button"` dengan label lengkap (nama, jabatan, status, tugas) dan bisa dipilih
dengan keyboard; panel ditutup dengan Escape. Setiap ruangan punya label jumlah orang.
