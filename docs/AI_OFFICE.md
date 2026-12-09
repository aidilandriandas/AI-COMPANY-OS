# AI Office

Kantor visual perusahaan AI. Spesifikasi lengkap: [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 7A.
Status: **v2 (Phase 6)** selesai — real-time dari runtime agent nyata. Meeting Room, Office Editor, Replay di v3 (Phase 10).

![AI Office v2](images/phase6-office.png)

![Panel employee + Talk to Employee](images/phase6-office-panel.png)

## Prinsip

- **Dibangun dari data, bukan hardcode.** Lantai = misi, ruangan = departemen, meja = AI Employee
  (`GET /api/v1/office`). Misi baru otomatis punya lantai setelah Mission Plan-nya di-approve.
- **Status jujur.** Warna titik avatar = `ai_employees.status` dari backend, yang diubah oleh runtime agent
  (Phase 6). Setiap animasi dipicu event nyata (`run.step`, `task.handoff`, …); tidak ada gerakan acak.
- **Real-time hemat.** WebSocket `/api/v1/realtime/ws` mengirim event; kantor memuat ulang snapshot saat ada event.
  Polling hanya sebagai cadangan (60 dtk saat online, `OFFICE_POLL_SECONDS` saat WebSocket terputus) dan berhenti
  saat tab tidak terlihat. Animasi handoff memakai `requestAnimationFrame` dengan batas FPS.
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

## Fitur v2 (Phase 6)

| Fitur | Keterangan |
|---|---|
| Badge Real-time | `online` / `menghubungkan` / `offline (polling)` — status koneksi WebSocket yang sebenarnya |
| Speech bubble | Langkah yang sedang dikerjakan (`Baca konteks Brain`, `Kerjakan tugas`, …) dari run aktif |
| Animasi mengetik | Titik-titik di meja hanya saat run `running` |
| Ikon status | ⏳ menunggu approval Manager, ⚠ error/gagal; progres langkah di bawah meja |
| Label provider | `provider/model` + lencana **MOCK** untuk provider mock |
| Handoff | Ikon dokumen terbang dari meja pengirim ke penerima saat event `task.handoff` |
| Activity Feed | 30 event terakhir (run, approval, handoff, pesan) |
| Panel employee | Run aktif + kontrol (Jeda/Lanjutkan/Retry/Batalkan), run gagal, handoff terakhir, log aktivitas, **Talk to Employee**, Agent Mind View (prompt & langkah) |
| Low Power & FPS | Matikan semua animasi; FPS 10/20/30/60. Disimpan di browser (`aicos.office.prefs`), default dari `OFFICE_LOW_POWER_MODE` / `OFFICE_MAX_FPS` |

### Talk to Employee

Pesan Manager masuk inbox tugas dan dibaca agent di langkah "Kerjakan tugas" berikutnya; balasan agent tampil
di chat. Instruksi berisiko (upload/publish, deploy, hapus, bayar) **tidak** dijalankan langsung: diteruskan ke
Policy Engine sebagai permintaan agent (butuh approval Manager atau diblokir). Semua pesan tercatat di Brain & audit.

## Fitur v3 (Phase 10)

| Fitur | Keterangan |
|---|---|
| Meeting Room | Manager memilih agenda, 2–8 peserta, ronde ≤ `OFFICE_MEETING_MAX_ROUNDS`. Dijalankan worker; Kill Switch & Budget Engine dicek sebelum setiap giliran (giliran dilewati dengan keterangan bila budget habis). Moderator menyusun ringkasan; baris `USUL:`/`KEPUTUSAN:` berisiko (publish, deploy, hapus, bayar) menjadi permintaan di Approval Center, bukan dieksekusi. Notulen ditulis ke Brain (`07-daily/` dan `04-decisions/`). Keluaran MOCK diberi label |
| Daily Standup | Disusun dari data runtime (tugas selesai, sedang dikerjakan, hambatan) — tanpa LLM, gratis, tidak mengarang. Manual atau otomatis harian (`OFFICE_DAILY_STANDUP=true`), ringkasan di Brain `07-daily/` |
| Office Editor | Manager mengatur ruang (nama, departemen), pindah meja (drag & drop atau pilihan "Pindah … ke"), dan avatar dari 12 varian orisinal. Disimpan per lantai dengan versi (simpan bersamaan → `409`); "Kembali ke bawaan" menghapus susunan kustom |
| Replay / Time-lapse | Memutar ulang event yang tersimpan (1 jam–7 hari): slider waktu, putar/jeda, kecepatan, status per karyawan pada titik waktu itu. Tidak ada data yang direkam khusus atau dikarang |

![Meeting Room](images/phase10-office-meeting.png)

## Aksesibilitas

Setiap avatar adalah `role="button"` dengan label lengkap (nama, jabatan, status, tugas) dan bisa dipilih
dengan keyboard; panel ditutup dengan Escape. Setiap ruangan punya label jumlah orang. Activity Feed dan
badge real-time memakai `role="status"`/`aria-live`; Low Power menghormati pengguna yang sensitif terhadap gerakan.
