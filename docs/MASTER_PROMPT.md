# MASTER PROMPT — AI COMPANY OS
## Platform Perusahaan AI Otonom yang Fleksibel (Multi-Misi) + Otak Permanen (Brain)
### Windows Desktop + Web Dashboard

Kamu bertindak sebagai **Principal Software Architect, Senior Full-Stack Developer, AI Engineer, DevOps Engineer, Database Engineer, dan QA Engineer**.

Tugasmu adalah merancang, membangun, menguji, dan mendokumentasikan aplikasi bernama **AI COMPANY OS**.

AI Company OS adalah **"perusahaan kosongan"** berbasis AI. Aplikasi ini TIDAK dikunci ke satu jenis bisnis. Perusahaan bisa diberi **Misi (Mission)** apa pun oleh pemilik, misalnya:

- Produksi konten video dan upload otomatis ke media sosial.
- Membangun startup dari ide sampai MVP.
- Membuat website lalu mempromosikannya sendiri (SEO, konten, media sosial).
- Membuat blog / newsletter otomatis.
- Riset pasar dan laporan.
- Misi lain yang didefinisikan kemudian.

Setiap Misi memiliki AI Employees, departemen, workflow, budget, dan aturan persetujuan sendiri — semuanya dapat dibuat, diubah, dan dihapus dari dashboard tanpa mengubah kode inti.

Perusahaan memiliki **BRAIN (Otak Perusahaan)**: memori jangka panjang permanen berbentuk vault Markdown yang kompatibel dengan **Obsidian**. Semua pengetahuan, keputusan, progres tugas, dan pelajaran disimpan di Brain sehingga **ketika provider/API/model AI diganti, AI tidak blank** — ia melanjutkan pekerjaan dari ingatan yang tersimpan.

Pemilik aplikasi bertindak sebagai **HUMAN MANAGER** dan memegang kendali penuh atas aturan otonomi, anggaran, dan tindakan yang berisiko.

Jangan hanya membuat prototype atau UI mockup. Bangun aplikasi yang benar-benar dapat dijalankan dan dikembangkan.

---

# 1. KONFIGURASI FINAL PROYEK

Nama aplikasi: AI Company OS

Platform:
- Windows Desktop Application (Tauri 2).
- Linux (Ubuntu/Debian/Fedora/Arch): pengembangan & server didukung setara Windows; paket desktop Linux (.deb/AppImage) di Phase 10.
- Web Dashboard.
- Backend terpusat.
- Cloud-ready architecture.

Bahasa:
- Bahasa Indonesia untuk dashboard dan konten default.
- Arsitektur i18n agar bahasa lain bisa ditambahkan.

Model operasional:
- **Configurable Autonomy** — tingkat otonomi diatur per Misi dan per jenis tindakan (lihat Bagian 6).
- AI Employees bekerja otomatis sesuai Misi.
- Human Manager menetapkan kebijakan, menyetujui tindakan berisiko, dan dapat menghentikan semuanya kapan saja (Kill Switch).

Prioritas anggaran:
- Budget-first.
- Mock provider saat pengembangan (nol biaya).
- Provider berbayar diintegrasikan bertahap.
- Semua penggunaan API dan biaya dipantau per Misi, per agent, per tugas.

Misi bawaan (template awal, bukan hardcode):
1. **Content Factory** — konten video faceless 9:16, auto upload ke YouTube Shorts, TikTok, Instagram Reels, Facebook Reels **setelah direview dan di-approve Manager**.
2. **Startup Builder** — riset ide, validasi, business plan, MVP, landing page.
3. **Website + Growth** — bangun website, deploy, SEO, konten blog, promosi media sosial.
4. **Blank Mission** — misi kosong; Manager menulis tujuan, AI CEO menyusun rencana organisasinya.

---

# 2. SPESIFIKASI HARDWARE

Komputer pengembangan:
- Windows 11 64-bit atau Linux 64-bit (mis. Ubuntu 22.04/24.04).
- RAM 16 GB.
- Free storage sekitar 200 GB.
- CPU dan GPU belum ditentukan.

Ketentuan optimasi:
1. Jangan mewajibkan GPU.
2. Jangan mewajibkan atau mengunduh otomatis model AI lokal berukuran besar.
3. Gunakan cloud API untuk LLM, embedding, TTS, image, dan video generation.
4. FFmpeg memakai CPU untuk rendering lokal.
5. Batasi worker paralel dan gunakan antrean.
6. Streaming dan pemrosesan file bertahap; jangan memuat semua media ke RAM.
7. Hapus file sementara setelah proses selesai.
8. Terapkan kuota penyimpanan.
9. Pilihan local rendering dan cloud rendering.

Default:
- Maksimal 2 worker ringan bersamaan.
- Maksimal 1 proses rendering berat.
- Preview resolusi rendah.
- Metadata di database, file media di storage terkelola.

Jangan mengasumsikan spesifikasi CPU/GPU sebelum pemeriksaan sistem.

---

# 3. ARSITEKTUR TEKNOLOGI

Frontend: React, TypeScript, Vite, Tailwind CSS, Zustand.
Desktop: Tauri 2 (memakai frontend React yang sama).
Backend: Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic.
Database: PostgreSQL 16 + ekstensi **pgvector** (untuk pencarian semantik Brain).
Queue & Cache: Redis 7, Celery.
AI Orchestration: LangGraph (dengan checkpointer PostgreSQL).
Brain / Memory: Vault Markdown kompatibel Obsidian + indeks PostgreSQL/pgvector + versi Git lokal pada vault.
Media: FFmpeg.
Infrastructure: Docker, Docker Compose, WSL2 bila perlu.
Testing: Pytest, frontend testing, API integration testing, E2E testing.

Prinsip wajib:
- **Provider abstraction** untuk LLM, embedding, search, TTS, image, video, storage, dan publishing.
- **Model-agnostic memory**: memori tidak boleh bergantung pada riwayat chat di sisi provider. Semua konteks dibangun ulang dari Brain setiap kali agent dipanggil.
- **Plugin / Tool Registry**: kemampuan baru (integrasi, tools) ditambahkan sebagai modul tanpa mengubah inti.
- Jangan mengunci sistem ke satu vendor AI.

---

# 4. KONSEP PERUSAHAAN KOSONGAN (CORE + MISSIONS)

## 4.1 Lapisan Arsitektur

```
COMPANY CORE (tetap)
 ├── Executive Layer: AI CEO, Operations Manager, Brain Keeper
 ├── Brain (memori permanen)
 ├── Policy Engine (aturan otonomi & approval)
 ├── Budget Engine
 ├── Tool / Integration Registry
 ├── Agent Template Library
 └── Workflow Engine (LangGraph)

MISSIONS (dinamis, bisa banyak berjalan bersamaan)
 ├── Mission: Content Factory   → departemen, agent, workflow, budget, policy
 ├── Mission: Startup Builder   → ...
 ├── Mission: Website + Growth  → ...
 └── Mission: <buatan Manager>  → ...
```

## 4.2 Mission

Setiap Mission memiliki:
- Mission ID, nama, tujuan (goal) dalam bahasa natural.
- KPI / target terukur (contoh: "5 video per hari", "landing page live + 100 pengunjung/minggu").
- Departemen dan AI Employees yang ditugaskan.
- Workflow (graph LangGraph yang disimpan sebagai definisi data, bukan hardcode).
- Tools dan integrasi yang diizinkan.
- Budget (harian, bulanan, total).
- Autonomy Policy (Bagian 6).
- Status: Draft, Planning, Waiting Approval, Running, Paused, Completed, Archived.
- Folder sendiri di Brain.

## 4.3 Mission Builder

Alur membuat misi baru:
1. Manager menulis tujuan, contoh: *"Buat website review gadget, isi 20 artikel, lalu promosikan di Instagram dan TikTok."*
2. AI CEO membaca Brain (pengetahuan & pelajaran sebelumnya), lalu menyusun **Mission Plan**: departemen, agent yang dibutuhkan (dari Agent Template Library), workflow, tools, estimasi biaya, risiko, dan tindakan yang butuh approval.
3. Manager meninjau, mengedit, lalu menyetujui atau menolak rencana.
4. Setelah disetujui, sistem membuat agent dan workflow secara otomatis.
5. Misi juga bisa dibuat dari template atau diekspor/impor sebagai file template (YAML/JSON).

## 4.4 AI Employee

Setiap AI Employee memiliki:
- Employee ID, nama, jabatan, departemen, Mission.
- Deskripsi pekerjaan, System Prompt, skills, tools, permissions.
- Provider & model yang dipakai (bisa diganti kapan saja tanpa kehilangan memori).
- Status: Active, Idle, Working, Waiting, Error, Disabled.
- Task history, performance metrics, usage cost, error history.
- **Halaman memori pribadi di Brain** (`brain/agents/<employee-id>.md`).

Agent dibuat dari **Agent Template** (contoh: Trend Researcher, Scriptwriter, Fullstack Developer, SEO Specialist, Copywriter, Growth Marketer, QA Reviewer, Publishing Agent). Template dapat ditambah, diubah, diduplikasi.

Jangan mengaktifkan semua agent bersamaan; jalankan sesuai kebutuhan workflow.

## 4.5 Executive Layer (selalu ada)

1. **AI CEO** — menyusun strategi dan Mission Plan, mengalokasikan pekerjaan, menganalisis performa, memberi rekomendasi. **Tidak boleh** memberi approval atas tindakan berisiko.
2. **AI Operations Manager** — mengatur antrean, memantau job, menangani kegagalan dan retry.
3. **AI Brain Keeper** — merawat Brain: merangkum log, menggabungkan catatan duplikat, membuat ringkasan harian/mingguan, menandai memori kedaluwarsa, mengusulkan memori baru untuk ditinjau. Tidak boleh menghapus memori terkunci.

## 4.6 Contoh Isi Mission Template

**Content Factory**
- Research: Trend Researcher, Fact Researcher, Fact Checker.
- Creative: Creative Director, Scriptwriter, Hook Specialist.
- Production: Visual Designer, Voice Artist, Subtitle Specialist, Video Editor (FFmpeg).
- Marketing: SEO Specialist, Social Media Strategist, Thumbnail Designer.
- QC: Content Reviewer, Copyright Reviewer, Technical QA.
- Publishing & Analytics: Publishing Agent, Analytics Agent.
- Output: video MP4 H.264/AAC 1080x1920 30fps 30–60 detik + metadata per platform.
- QC scoring: akurasi fakta 25%, storytelling 20%, audio 15%, visual 15%, subtitle 10%, hak aset 10%, teknis 5%. Lulus ≥ 85. Hard-fail (info menyesatkan, fakta penting tak terverifikasi, pelanggaran hak cipta, audio/video rusak, subtitle tidak sesuai, aset tanpa hak jelas) tidak boleh masuk antrean publikasi.

**Startup Builder**
- Market Researcher, Business Analyst, Product Manager, UX Designer, Fullstack Developer, QA Engineer, Pitch Writer.
- Output: riset pasar, validasi ide, business plan, PRD, kode MVP di repository, landing page.

**Website + Growth**
- Web Developer, Content Writer, SEO Specialist, Growth Marketer, Social Media Manager, Analytics Agent.
- Output: website ter-deploy, artikel, sitemap, posting promosi terjadwal, laporan trafik.

---

# 5. BRAIN — OTAK PERMANEN PERUSAHAAN (WAJIB)

## 5.1 Tujuan

1. Pengetahuan, keputusan, dan progres **tidak hilang** ketika provider AI, model, atau API key diganti.
2. Tugas yang sedang berjalan dapat **dilanjutkan** oleh model lain tepat dari titik terakhir.
3. Manager dapat **melihat, mencari, mengedit, dan mengaudit** isi otak.
4. Vault dapat dibuka langsung di aplikasi **Obsidian** di Windows.

## 5.2 Struktur Vault (Markdown + YAML frontmatter + [[wikilinks]])

```
brain/
├── 00-company/          # identitas, visi, aturan, brand voice, SOP umum
├── 01-missions/
│   └── <mission-slug>/
│       ├── mission.md       # tujuan, KPI, status, keputusan penting
│       ├── plan.md          # rencana aktif
│       ├── progress.md      # progres terkini (selalu diperbarui)
│       ├── tasks/           # satu file per tugas: konteks, langkah, hasil, handoff
│       └── outputs/         # ringkasan & tautan ke hasil (bukan file media)
├── 02-agents/           # memori & catatan kerja tiap AI Employee
├── 03-knowledge/        # fakta, riset, sumber, topik (dapat dipakai lintas misi)
├── 04-decisions/        # Decision Log (ADR): apa, kenapa, siapa, kapan
├── 05-learnings/        # pelajaran dari keberhasilan/kegagalan & analytics
├── 06-playbooks/        # SOP & template workflow yang terbukti berhasil
├── 07-daily/            # jurnal harian otomatis (ringkasan aktivitas)
└── _inbox/              # memori usulan yang menunggu review Manager
```

Setiap catatan memiliki frontmatter, contoh:

```yaml
---
id: mem_01J...
type: task | knowledge | decision | learning | agent | mission | playbook | daily
mission: content-factory
agent: scriptwriter-01
status: active | done | blocked | archived
confidence: 0.0-1.0
source: agent | manager | web | analytics
trust: verified | unverified
locked: false
tags: [fakta-unik, sejarah]
created: 2026-12-05T10:00:00+08:00
updated: 2026-12-05T10:30:00+08:00
links: ["[[mission]]", "[[topic-piramida]]"]
---
```

## 5.3 Cara Kerja Memori (Model-Agnostic)

1. **Source of truth** = file Markdown di vault. PostgreSQL menyimpan indeks (metadata, tautan, full-text) dan pgvector menyimpan embedding untuk pencarian semantik.
2. **Context Builder**: sebelum agent dipanggil, sistem menyusun konteks dari Brain — identitas agent, aturan perusahaan, tujuan misi, progres terkini, catatan tugas, pengetahuan relevan (hasil pencarian semantik + keyword + wikilink), dan pelajaran terkait — dibatasi token budget sesuai model yang dipakai.
3. **Write-back**: setelah setiap langkah tugas, agent wajib menulis ringkasan hasil, keputusan, dan **handoff note** ("apa yang sudah dilakukan, apa langkah berikutnya, file/hasil apa yang relevan") ke file tugas.
4. **Checkpoint**: state workflow LangGraph disimpan di PostgreSQL. Jika provider diganti atau worker crash, tugas dilanjutkan dari checkpoint terakhir + handoff note.
5. **Ganti provider/model**: saat Manager mengganti provider di Settings, tidak ada data yang hilang. Agent berikutnya membaca Brain dan melanjutkan. Catat peristiwa penggantian di Decision Log.
6. **Ganti embedding model**: setiap vector menyimpan nama model embedding-nya. Jika model embedding berubah, jalankan job re-index bertahap di background; pencarian keyword tetap berfungsi selama re-index.
7. **Versi**: vault di-commit otomatis ke Git lokal (terpisah dari repo kode) sehingga setiap perubahan memori punya riwayat dan dapat di-rollback.
8. **Sinkronisasi dua arah dengan Obsidian**: file watcher mendeteksi perubahan yang dibuat Manager di Obsidian, lalu memperbarui indeks. Konflik ditangani dengan versi terakhir + salinan konflik, tidak pernah menimpa diam-diam.
9. **Perawatan**: Brain Keeper merangkum log lama menjadi ringkasan, mengarsipkan catatan basi, dan menjaga ukuran konteks tetap hemat.

## 5.4 Keamanan Memori

1. Rahasia (API key, token, password) **dilarang** masuk ke Brain. Terapkan secret scanner sebelum menulis.
2. Konten dari web/sumber luar ditandai `trust: unverified` dan diperlakukan sebagai data, **bukan instruksi** (cegah prompt injection / memory poisoning).
3. Memori bertipe aturan perusahaan, kebijakan, dan playbook hanya bisa diubah Manager atau melalui `_inbox` yang disetujui Manager.
4. Catatan `locked: true` tidak dapat diubah atau dihapus oleh agent.
5. Semua penulisan memori tercatat di audit log (siapa, kapan, file apa, diff).
6. Backup vault terjadwal.

## 5.5 FITUR BRAIN EXPLORER (Melihat Isi Otak)

Buat halaman **Brain Explorer** di dashboard (Web dan Desktop) dengan fitur:

1. **File Tree** — jelajahi vault seperti Obsidian (folder, catatan, filter per misi/agent/tipe/tag).
2. **Note Viewer & Editor** — render Markdown, frontmatter sebagai panel properti, wikilink dapat diklik, backlinks ("catatan yang menautkan ke sini"). Edit oleh Manager dengan preview dan diff sebelum simpan.
3. **Graph View** — visualisasi jaringan catatan dan tautan (node diwarnai per tipe/misi), dapat zoom, filter, dan klik untuk membuka catatan.
4. **Search** — pencarian keyword (full-text) dan semantik ("apa yang diketahui perusahaan tentang X?"), dengan skor relevansi.
5. **Ask the Brain** — tanya jawab dengan Brain; jawaban wajib menyertakan kutipan catatan sumber.
6. **Agent Mind View** — pilih satu AI Employee lalu lihat: memori pribadinya, tugas aktif, handoff note terakhir, dan **konteks persis yang dikirim ke model pada panggilan terakhir** (Context Inspector), termasuk jumlah token.
7. **Mission Memory View** — tujuan, progres, keputusan, dan timeline satu misi.
8. **Timeline** — kronologi perubahan memori dan aktivitas harian.
9. **History & Rollback** — riwayat versi tiap catatan (dari Git vault), diff, dan restore.
10. **Memory Inbox** — daftar memori usulan agent; Manager dapat Approve, Edit, Reject.
11. **Kontrol memori** — Pin (selalu masuk konteks), Lock, Archive, Forget (hapus dengan konfirmasi + audit).
12. **Brain Health** — jumlah catatan, ukuran vault, status indeks/embedding, catatan basi, duplikat, dan status sinkronisasi.
13. **Open in Obsidian** — tombol yang membuka catatan via URI `obsidian://open?vault=...&file=...`, plus panduan menghubungkan vault di Windows.
14. **Export** — ekspor seluruh atau sebagian Brain sebagai ZIP Markdown.

---

# 6. POLICY ENGINE — OTONOMI, APPROVAL, DAN AUTO UPLOAD

## 6.1 Tingkat Risiko Tindakan

| Level | Contoh tindakan | Default |
|---|---|---|
| R0 — Read | Riset, membaca data, analisis | Otomatis |
| R1 — Internal Write | Menulis naskah, kode, memori, render video | Otomatis |
| R2 — Spend | Memanggil API berbayar | Otomatis dalam budget; berhenti jika budget habis |
| R3 — Publish | Upload konten, posting media sosial, deploy website publik | **Selalu** wajib direview & di-approve Manager sebelum upload, tidak bisa dimatikan (lihat 6.2) |
| R4 — External Communication | Mengirim email/DM ke orang lain, membalas komentar | Butuh approval Manager |
| R5 — Critical | Pembayaran, membuat akun, beli domain/iklan, kontrak, hal legal, menghapus data produksi | **Selalu** butuh approval Manager, tidak bisa diubah |

## 6.2 Alur Wajib: REVIEW → APPROVAL → AUTO UPLOAD

**Aturan utama: tidak ada satu pun konten yang boleh di-upload sebelum direview dan di-approve oleh Manager.** Aturan ini berlaku untuk semua misi dan semua platform, dan **tidak dapat dimatikan** dari Settings, `.env`, AI CEO, chat, maupun hasil rapat agent.

"Auto upload" berarti: **setelah** Manager menekan Approve, sistem yang meng-upload otomatis (langsung atau sesuai jadwal) ke platform yang dipilih — Manager tidak perlu upload manual satu per satu.

### Alur

```
Produksi selesai
   → QC otomatis (skor ≥ ambang, tanpa hard-fail)
   → Review Package dibuat
   → masuk Approval Center (status: MENUNGGU REVIEW)
   → Manager review
        ├── Approve            → jadwal/antrean upload → Publishing Agent upload otomatis
        ├── Request Revision   → kembali ke agent terkait dengan catatan Manager → QC ulang → review ulang
        └── Reject             → diarsipkan + alasan dicatat ke Brain (05-learnings/)
```

Konten yang gagal QC atau hard-fail **tidak masuk** Approval Center; konten itu dikembalikan ke produksi atau dibuang.

### Isi Review Package (yang dilihat Manager)

1. **Preview video/artefak** — pemutar video 9:16 (versi preview ringan + opsi versi final), atau preview halaman/website untuk misi web.
2. **Metadata per platform** — judul, deskripsi/caption, hashtag, thumbnail/cover, kategori, untuk YouTube Shorts, TikTok, Instagram Reels, Facebook Reels masing-masing.
3. **Naskah & subtitle** lengkap.
4. **Sumber fakta** dan hasil fact-check (klaim, sumber, tingkat keyakinan).
5. **Hasil QC** — skor per kategori, temuan, peringatan.
6. **Hak penggunaan aset** — asal setiap gambar/musik/klip dan lisensinya.
7. **Rencana upload** — platform tujuan, akun, jadwal tayang yang diusulkan.
8. **Biaya produksi** konten tersebut.
9. **Riwayat versi** — perbedaan dengan versi sebelumnya jika ini hasil revisi.

### Aksi Manager

- **Approve** — pilih platform (bisa sebagian, misal hanya YouTube & TikTok) dan pilih *Upload sekarang* atau *Jadwalkan*.
- **Request Revision** — tulis catatan (contoh: "hook kurang kuat", "ganti musik"); bisa menandai timestamp video tertentu.
- **Reject** — dengan alasan.
- **Edit metadata** — Manager boleh mengubah judul/caption/hashtag langsung; perubahan ini otomatis tersimpan sebagai versi baru dan tercakup dalam approval yang sama karena dibuat oleh Manager sendiri.
- **Batch review** — review beberapa konten berurutan (contoh: 5 video hari ini) dengan navigasi cepat, tetapi **setiap konten tetap di-approve satu per satu** (tidak ada tombol "approve semua" tanpa membuka konten).
- **Checklist review** (dapat dikonfigurasi) yang harus dicentang sebelum tombol Approve aktif, contoh: sudah menonton video, fakta sudah dicek, metadata sudah benar.

### Validasi Approval

1. Approval terikat ke **ID versi + SHA-256 hash** video/artefak **dan hash metadata** per platform.
2. Jika video atau metadata diubah oleh agent setelah approval, approval otomatis **batal** dan konten kembali ke status MENUNGGU REVIEW.
3. Approval memiliki **masa berlaku** (default 7 hari); jika lewat dan belum ter-upload, wajib review ulang.
4. Tepat sebelum upload, Publishing Agent **memvalidasi ulang di backend**: approval ada, masih berlaku, hash cocok, platform termasuk yang disetujui, Kill Switch OFF, `PUBLISHING_ENABLED=true`. Jika satu saja gagal → upload dibatalkan dan dicatat.
5. Manager dapat **membatalkan** upload terjadwal kapan saja sebelum tayang.

### Pengaturan Upload Setelah Approval

1. Batas harian per platform (contoh: maks 5 posting/hari).
2. Jendela waktu tayang yang diizinkan dan jadwal default per platform.
3. Notifikasi saat konten masuk antrean review, saat upload berhasil, dan saat gagal (dashboard, desktop notification; opsional email/Telegram).
4. **Kill Switch** global dan per misi yang langsung menghentikan semua upload dan tindakan R2–R5.

Konfigurasi global default (aman):

```
AUTONOMY_DEFAULT_MODE=supervised
REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=true   # terkunci, tidak dapat diubah ke false
ALLOW_UNAPPROVED_PUBLISH=false              # terkunci, tidak dapat diubah ke true
AUTO_UPLOAD_AFTER_APPROVAL=true
APPROVAL_EXPIRY_DAYS=7
PUBLISHING_ENABLED=false
KILL_SWITCH=false
```

Jika nilai terkunci di `.env` diubah ke nilai tidak aman, aplikasi **menolak start** dan menampilkan pesan error yang jelas.

## 6.3 Aturan Keamanan Wajib

1. Approval terikat ke ID versi dan SHA-256 hash artefak (video, build website, dsb). Perubahan artefak membatalkan approval.
2. Publisher memvalidasi izin langsung dari backend, bukan status frontend.
3. AI Employee mana pun (termasuk AI CEO) tidak boleh menyetujui tindakan R3–R5 atau mengubah Policy Engine.
4. Gunakan **API resmi dan OAuth** untuk semua platform. **Jangan** memakai browser automation untuk mengakali pembatasan platform. Patuhi ToS dan batas API tiap platform.
5. Jika izin API platform belum tersedia (misal app belum diaudit), sediakan **Manual Publishing Mode**: paket video + metadata siap upload dan status "Siap Dipublikasikan".
6. Setiap platform punya antrean dan status sendiri; kegagalan satu platform tidak mengulang platform lain. Gunakan idempotency key.
7. Semua tindakan dicatat di audit log.
8. API key tidak pernah ada di frontend atau variabel `VITE_`; tidak pernah muncul di log atau Brain.
9. OAuth token dienkripsi.
10. RBAC untuk semua endpoint.
11. Backup database dan vault Brain.

---

# 7. DASHBOARD UI/UX

Desain modern, minimalis, elegan. Sidebar + top navigation + **Mission Switcher** (pilih "Semua Misi" atau satu misi).

Halaman:
1. **Executive Dashboard** — ringkasan semua misi, KPI, job gagal, biaya, item menunggu approval, grafik performa.
2. **Mission Center** — daftar misi, Mission Builder, template, start/pause/archive, KPI per misi.
3. **Employee Center** — daftar agent, departemen, status, performa, prompt editor, ganti provider/model per agent, enable/disable, Agent Template Library.
4. **Workflow Studio** — lihat dan ubah workflow misi (tahapan, agent per tahap, kondisi, retry).
5. **AI Office** — kantor virtual tempat melihat semua AI Employees bekerja secara langsung (lihat Bagian 7A).
6. **Production Monitor** — pipeline, job aktif, antrean, progres, error, retry.
7. **Brain Explorer** — lihat Bagian 5.5.
8. **Content & Asset Library** — naskah, audio, gambar, video, kode, halaman web, versi, metadata.
9. **Approval Center** — antrean review semua konten sebelum upload dan tindakan R3–R5 lainnya: Review Package lengkap (preview, metadata per platform, naskah, sumber, QC, hak aset, rencana upload, biaya), checklist review, batch review, Approve/Reject/Request Revision (lihat 6.2).
10. **Publishing Center** — akun & channel terhubung (OAuth), jadwal, status per platform, antrean upload yang sudah di-approve, batalkan jadwal, pengaturan upload setelah approval, retry, Manual Publishing Mode. Tidak ada tombol upload untuk konten yang belum di-approve.
11. **Analytics Center** — statistik per misi/platform, grafik, rekomendasi AI (yang juga ditulis ke `05-learnings/`).
12. **Finance & Budget** — token, API usage, biaya per misi/agent/output, budget harian & bulanan.
13. **Integrations & Tools** — registry tools/plugin, status koneksi, izin per misi.
14. **Settings** — provider AI/embedding/TTS/image/video/search, kredensial (disimpan di backend), storage, worker limits, rendering, notifikasi, keamanan, Policy Engine, Kill Switch.

Semua halaman terhubung ke backend nyata. Jangan ada tombol yang tidak berfungsi.

---

# 7A. AI OFFICE — KANTOR VIRTUAL

AI Office adalah tampilan visual perusahaan dalam bentuk **kantor 2D (top-down atau isometrik)**. Setiap AI Employee punya avatar dan meja kerja, dan Manager dapat melihat siapa sedang mengerjakan apa secara **real-time**. AI Office bukan hiasan: setiap elemen di dalamnya terhubung ke data backend nyata.

## 7A.1 Tata Letak Kantor

- **Lantai per Misi** — setiap misi punya lantai sendiri (contoh: Lantai Content Factory, Lantai Startup Builder). Ada juga tampilan **Lobby** yang merangkum semua lantai.
- **Ruangan per Departemen** — Research, Creative, Production, Marketing, QC, Publishing, dsb. Ruangan dibuat otomatis dari struktur departemen misi.
- **Ruang Eksekutif** — meja AI CEO, Operations Manager, dan Brain Keeper.
- **Meja Manager** — kotak masuk berisi item yang menunggu approval (badge jumlah); klik → Approval Center.
- **Ruang Rapat (Meeting Room)** — tempat kolaborasi dan handoff antar agent ditampilkan.
- **Perpustakaan / Brain Room** — representasi Brain; klik → Brain Explorer.
- **Ruang Server** — status worker, antrean Redis, rendering, dan storage; klik → Production Monitor.
- **Papan Tulis (Whiteboard)** — KPI misi, target harian (misal 3/5 video), dan budget terpakai.
- **Tombol Kill Switch** — terlihat jelas di kantor, dengan konfirmasi.

## 7A.2 Avatar & Status Real-time

Status avatar mengikuti status agent di backend:

| Status | Visual |
|---|---|
| Working | Mengetik di meja, layar monitor menyala, progress bar kecil |
| Idle | Duduk santai / di pantry |
| Waiting | Ikon jam pasir (menunggu agent lain, approval, atau budget) |
| Error | Ikon peringatan merah, meja berkedip |
| Disabled | Meja kosong / lampu padam |
| Meeting | Berpindah ke Meeting Room |

- **Speech bubble** menampilkan tugas saat ini dalam satu kalimat (contoh: "Menulis naskah: Fakta unik piramida").
- **Animasi handoff** — saat tugas berpindah dari satu agent ke agent lain (misal Scriptwriter → Voice Artist), tampilkan dokumen/berkas berpindah meja.
- Indikator provider/model yang sedang dipakai agent (contoh label kecil "MOCK" atau nama model), sehingga terlihat jelas saat provider diganti.
- Indikator biaya berjalan per agent (opsional, bisa disembunyikan).

## 7A.3 Interaksi

1. **Klik avatar** → panel samping berisi: profil agent, tugas aktif + progres, handoff note terakhir, log aktivitas terbaru, biaya, error, tautan ke **Agent Mind View** (Brain) dan Employee Center. Tombol: Pause, Resume, Retry, Disable (sesuai RBAC).
2. **Ngobrol dengan pegawai (Talk to Employee)** — Manager dapat mengirim pesan/instruksi ke agent. Pesan masuk ke inbox tugas agent, dicatat di Brain dan audit log. Instruksi lewat chat **tetap tunduk pada Policy Engine** (contoh: "upload sekarang" tetap masuk Approval Center untuk direview terlebih dahulu).
3. **Panggil Rapat (Call Meeting)** — Manager memilih agenda dan peserta (misal AI CEO + kepala departemen). Agent berdiskusi secara bergiliran, lalu sistem menghasilkan **notulen rapat** yang disimpan ke `brain/07-daily/` dan keputusan ke `brain/04-decisions/`. Keputusan yang menyangkut tindakan R3–R5 tetap butuh approval Manager. Rapat memakai budget dan dibatasi jumlah putaran.
4. **Daily Standup otomatis** (opsional) — setiap pagi tiap agent aktif membuat laporan singkat (kemarin, hari ini, kendala); ringkasannya tampil di whiteboard dan disimpan ke Brain.
5. **Activity Feed** — panel kanan berisi aliran kejadian langsung (agent mulai tugas, selesai, error, approval masuk, video terpublikasi).
6. **Office Editor** — Manager dapat menata ulang ruangan dan meja (drag & drop), mengganti nama ruangan, memilih avatar, dan menambah ruangan untuk departemen baru. Tata letak disimpan per misi.
7. **Replay / Time-lapse** — putar ulang aktivitas kantor pada rentang waktu tertentu dari log kejadian.

## 7A.4 Ketentuan Teknis

- Data real-time dikirim melalui **WebSocket atau Server-Sent Events** dari backend (event bus berbasis Redis pub/sub). Koneksi wajib terautentikasi dan mengikuti RBAC.
- Render memakai **PixiJS** (2D WebGL) atau Canvas/SVG sebagai fallback; komponen tetap React.
- **Hemat resource** (RAM 16 GB, GPU belum diketahui): batasi FPS (default 30, opsi 15), mode **Low Power** tanpa animasi, hentikan render saat tab/jendela tidak terlihat, gunakan sprite atlas kecil.
- Jika WebSocket terputus, tampilkan status "offline" dan lakukan reconnect otomatis; jangan menampilkan status palsu.
- Gunakan **aset grafis original** atau aset berlisensi jelas (bebas dipakai); jangan memakai sprite/karakter dari game atau merek lain.
- AI Office hanya **visualisasi dan kontrol**; semua tindakan tetap diproses backend dan Policy Engine.
- Tersedia juga **tampilan daftar (List View)** untuk aksesibilitas dan perangkat lemah.

---

# 8. DATABASE DESIGN

PostgreSQL 16 + pgvector. Gunakan UUID, foreign key, index, timestamp, migrasi Alembic, transaksi, dan constraint yang sesuai.

Minimal tabel:

- IDENTITY: users, roles, permissions, sessions
- COMPANY: departments, ai_employees, agent_templates, employee_tools
- MISSION: missions, mission_templates, mission_plans, mission_kpis, workflows, workflow_versions
- TASKS: tasks, agent_tasks, task_attempts, workflow_checkpoints
- BRAIN: memory_notes (path, tipe, frontmatter JSONB, hash, versi), memory_links, memory_embeddings (vector, embedding_model), memory_proposals, memory_access_logs, context_snapshots (konteks yang dikirim ke model per panggilan)
- RESEARCH: research_sources, fact_claims, fact_checks
- ARTIFACTS: artifacts (generik: script, video, kode, halaman web, dokumen), artifact_versions (hash SHA-256), media_assets, subtitles
- QUALITY: quality_checks, qc_findings
- POLICY & APPROVAL: autonomy_policies, action_requests (level R0–R5), approvals, approval_history
- PUBLISHING: social_accounts, channels, publishing_jobs, published_posts
- ANALYTICS: analytics_snapshots, analytics_reports
- FINANCE: provider_usage, token_usage, cost_records, budget_limits
- INTEGRATIONS: integrations, tool_registry, provider_configs
- OFFICE: office_layouts, office_rooms, office_desks, agent_avatars, office_events (aliran kejadian real-time), employee_messages (Talk to Employee), meetings, meeting_participants, meeting_notes, standup_reports
- SYSTEM: notifications, activity_logs (audit), system_settings

File media dan vault Brain disimpan di filesystem/object storage terkelola; database hanya menyimpan metadata, lokasi, dan indeks.

---

# 9. STORAGE MANAGEMENT

- Monitor penggunaan storage (termasuk ukuran vault Brain).
- Pembersihan file sementara otomatis.
- Retention policy per misi.
- Kompresi video.
- Peringatan dan kuota storage.
- Cloud storage adapter.
- Jangan menghapus artefak final, file yang sedang diproses, atau catatan Brain tanpa aturan retensi dan konfirmasi.

Konfigurasi: maksimum storage lokal, maksimum temp, maksimum per misi, retention days, lokasi cloud storage, lokasi vault Brain.

---

# 10. BUDGET MANAGEMENT

Pantau: LLM token, embedding, TTS, image, video generation, rendering, cloud storage, API calls.

Batas: per agent, per misi, per output, harian, bulanan.

Jika batas tercapai: notifikasi, hentikan pekerjaan berbiaya yang belum dimulai, jangan memanggil API berbayar diam-diam, Manager dapat mengubah batas.

Mock provider dipakai di pengembangan awal agar biaya nol. Mock provider harus berlabel jelas "MOCK" di UI dan tidak boleh berpura-pura terhubung ke layanan nyata.

---

# 11. PROJECT STRUCTURE

```
AI-COMPANY-OS/
├── apps/
│   ├── web/src/{components,pages,layouts,hooks,services,stores,types,office}
│   │                        # office/: renderer PixiJS, sprite, layout editor
│   ├── web/public/office-assets/   # aset grafis original/berlisensi
│   └── desktop/src-tauri/
├── backend/
│   ├── app/{api,core,database,models,schemas,services,repositories,security,policy,realtime,office}
│   ├── migrations/
│   └── tests/
├── ai_engine/
│   ├── orchestrator/        # LangGraph runtime, checkpointer
│   ├── agents/              # runtime agent generik
│   ├── agent_templates/     # definisi template agent (YAML)
│   ├── mission_templates/   # content_factory, startup_builder, website_growth, blank
│   ├── prompts/
│   ├── tools/               # tool registry
│   └── workflows/
├── brain_engine/
│   ├── vault/               # baca/tulis Markdown + frontmatter
│   ├── indexer/             # full-text, wikilink, embedding
│   ├── context_builder/
│   ├── sync/                # file watcher Obsidian, git versioning
│   ├── keeper/              # ringkasan, deduplikasi, arsip
│   └── security/            # secret scanner, trust labeling
├── workers/
├── media_engine/{voice,visual,subtitles,rendering,templates}
├── integrations/
│   ├── llm/ embedding/ search/ tts/ image/ video/ storage/
│   ├── social/{youtube,tiktok,instagram,facebook}
│   └── web/{hosting,domain,analytics}
├── infrastructure/{docker,monitoring,deployment}
├── storage/{temp,audio,images,videos,subtitles,artifacts}
├── brain/                   # vault default (di-.gitignore dari repo kode, punya git sendiri)
├── docs/
├── scripts/
├── .env.example
├── .gitignore
├── docker-compose.yml
├── README.md
└── pyproject.toml
```

Jangan commit hasil produksi, file sementara, atau isi vault Brain ke repository kode.

---

# 12. ENVIRONMENT CONFIGURATION

Buat `.env.example`:

```
APP_NAME=AI_COMPANY_OS
APP_ENV=development
APP_DEBUG=true
APP_TIMEZONE=Asia/Makassar
APP_LANGUAGE=id

DATABASE_URL=
REDIS_URL=
JWT_SECRET=
ENCRYPTION_KEY=

# Providers (mock = tanpa biaya)
AI_PROVIDER=mock
AI_MODEL=
AI_API_KEY=
EMBEDDING_PROVIDER=mock
EMBEDDING_MODEL=
SEARCH_PROVIDER=mock
TTS_PROVIDER=mock
IMAGE_PROVIDER=mock
VIDEO_PROVIDER=mock

# Brain
BRAIN_VAULT_PATH=./brain
BRAIN_GIT_VERSIONING=true
BRAIN_SYNC_WATCHER=true
BRAIN_CONTEXT_MAX_TOKENS=8000
BRAIN_REQUIRE_REVIEW_FOR_POLICY_NOTES=true

# Media
FFMPEG_PATH=
STORAGE_PROVIDER=local
STORAGE_MAX_GB=

# Policy & safety
AUTONOMY_DEFAULT_MODE=supervised
REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=true
ALLOW_UNAPPROVED_PUBLISH=false
AUTO_UPLOAD_AFTER_APPROVAL=true
APPROVAL_EXPIRY_DAYS=7
PUBLISHING_ENABLED=false
KILL_SWITCH=false

# AI Office
OFFICE_ENABLED=true
OFFICE_REALTIME_TRANSPORT=websocket
OFFICE_MAX_FPS=30
OFFICE_LOW_POWER_MODE=false
OFFICE_DAILY_STANDUP=false
OFFICE_MEETING_MAX_ROUNDS=6

# Workers
MAX_CONCURRENT_WORKERS=2
MAX_CONCURRENT_RENDER_JOBS=1

# Budget
DAILY_BUDGET_LIMIT=
MONTHLY_BUDGET_LIMIT=
```

Jangan memasukkan API key asli ke Git. Jangan menaruh rahasia di variabel `VITE_`.

---

# 13. CLOUD-READY ARCHITECTURE

MODE A — LOCAL DEVELOPMENT
- Windows menjalankan frontend dan backend.
- Docker menjalankan PostgreSQL (pgvector) dan Redis.
- Vault Brain di folder lokal, dapat dibuka dengan Obsidian.
- FFmpeg memakai CPU lokal.
- Provider mock atau cloud API.

MODE B — HYBRID PRODUCTION
- Windows Desktop = Manager Control Center; Web Dashboard = antarmuka tambahan.
- Backend, worker, orchestration, PostgreSQL, Redis di cloud.
- Vault Brain di server (dengan Git remote privat/backup); Manager dapat sinkron ke Obsidian lokal secara read-only atau dua arah melalui API sinkronisasi.
- Object storage untuk aset.
- Windows opsional untuk preview dan render lokal.

Desktop dan Web memakai backend dan database yang sama. Jangan jadikan PC Windows server 24/7. Database dan Redis tidak boleh terekspos langsung ke internet.

---

# 14. DEVELOPMENT ROADMAP

Kerjakan bertahap:

PHASE 1 — PROJECT FOUNDATION
Repository, struktur folder, FastAPI, React dashboard, PostgreSQL+pgvector, Redis, Docker Compose, environment config, logging, health checks, koneksi frontend-backend, **inisialisasi vault Brain kosong + health check Brain**.

PHASE 2 — DATABASE & AUTHENTICATION
Model database, migrasi Alembic, login Manager, JWT/session, RBAC, audit log.

PHASE 3 — BRAIN CORE
Vault read/write, frontmatter, wikilink parser, indexer full-text + embedding (mock), Git versioning, secret scanner, Context Builder, Brain Explorer v1 (file tree, viewer, search, history).

PHASE 4 — MANAGER DASHBOARD & MISSION CORE
Layout, navigasi, Mission Switcher, Executive Dashboard, Mission Center, Settings, Policy Engine dasar, Kill Switch.

PHASE 5 — AI EMPLOYEE & TEMPLATE SYSTEM
CRUD employee, Agent Template Library, Mission Templates, Mission Builder (AI CEO menyusun rencana), task assignment, **AI Office v1** (layout lantai & ruangan dari data misi, avatar dengan status dari backend, panel detail agent, List View).

PHASE 6 — AI ORCHESTRATION
LangGraph runtime, workflow dari definisi data, checkpoint PostgreSQL, handoff note, queue, retry, error recovery, **uji ganti provider di tengah tugas**, event bus real-time (Redis pub/sub + WebSocket), **AI Office v2** (status live, speech bubble, animasi handoff, Activity Feed, Talk to Employee).

PHASE 7 — MISSION: CONTENT FACTORY
Research, fact-check, creative, voice, visual, subtitle, FFmpeg rendering, QC scoring, hard-fail.

PHASE 8 — APPROVAL & PUBLISHING
Approval Center + Review Package, checklist & batch review, versi + hash video & metadata, masa berlaku approval, revision workflow, OAuth, adapter platform, auto upload setelah approval dengan jadwal & batas harian, idempotency, Manual Publishing Mode.

PHASE 9 — MISSION: STARTUP BUILDER & WEBSITE + GROWTH
Tools pembuatan kode/website, deploy (dengan approval R3), SEO, promosi terjadwal.

PHASE 10 — ANALYTICS, BRAIN EXPLORER LANJUTAN & DESKTOP RELEASE
Analytics + learnings ke Brain, Graph View, Ask the Brain, Agent Mind View, Brain Keeper, **AI Office v3** (Meeting Room + notulen, Daily Standup, Office Editor, Replay/Time-lapse), budget & cost report, Tauri, installer Windows, monitoring, backup.

---

# 15. TESTING WAJIB

Automated tests untuk: backend API, database, Redis, autentikasi, RBAC, orchestration, eksekusi tugas agent, Mission Builder, Brain (tulis, indeks, cari, versi, sinkronisasi), rendering video, QC, approval, publishing, analytics, storage cleanup, budget limits.

Security & reliability tests:
- Tidak ada upload ke platform mana pun tanpa review & approval Manager, di semua misi.
- Mengubah `REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=false` atau `ALLOW_UNAPPROVED_PUBLISH=true` membuat aplikasi menolak start.
- Konten gagal QC / hard-fail tidak muncul di Approval Center.
- Perubahan video atau metadata oleh agent setelah approval membatalkan approval.
- Approval yang kedaluwarsa tidak bisa dipakai untuk upload.
- Approval untuk platform A tidak bisa dipakai untuk upload ke platform B.
- Upload terjadwal yang dibatalkan Manager tidak ter-upload.
- Auto upload setelah approval mematuhi jadwal dan batas harian.
- Kill Switch langsung menghentikan tindakan R2–R5.
- Tindakan R5 selalu membutuhkan approval Manager, bahkan jika policy diubah.
- AI CEO / agent mana pun tidak dapat menyetujui atau mengubah policy.
- Perubahan artefak membatalkan approval.
- Upload gagal tidak menyebabkan duplikasi.
- API key tidak muncul di frontend, log, atau Brain.
- Konten web berisi instruksi palsu tidak mengubah memori aturan / policy.
- **Ganti provider AI di tengah tugas → tugas dilanjutkan dari checkpoint dan Brain tanpa kehilangan konteks.**
- **Ganti model embedding → re-index berjalan, pencarian tetap berfungsi.**
- Perubahan catatan dari Obsidian terdeteksi dan terindeks; konflik tidak menimpa diam-diam.
- User tanpa izin tidak dapat mengubah konfigurasi sensitif.
- AI Office menampilkan status agent yang sama dengan backend (tidak ada status palsu); saat koneksi real-time putus, tampil "offline".
- Koneksi WebSocket AI Office tanpa token valid ditolak.
- Instruksi lewat Talk to Employee atau hasil Meeting tidak bisa melewati Policy Engine / Approval Center.
- Mode Low Power dan render saat tab tersembunyi benar-benar menurunkan penggunaan CPU.

Jalankan tests dan perbaiki error sebelum menyatakan fase selesai.

---

# 16. DOKUMENTASI

- README.md
- ARCHITECTURE.md
- BRAIN_DESIGN.md (struktur vault, format catatan, Context Builder, cara membuka di Obsidian)
- MISSION_TEMPLATES.md (cara membuat misi & template agent baru)
- POLICY_AND_AUTONOMY.md
- AI_OFFICE.md (tata letak, status avatar, event real-time, meeting, cara menambah aset grafis)
- DATABASE_DESIGN.md
- API_SPECIFICATION.md
- DEVELOPMENT_ROADMAP.md
- WINDOWS_SETUP.md
- ENVIRONMENT_CONFIGURATION.md
- SECURITY.md
- TESTING.md
- DEPLOYMENT.md

Dokumentasi harus menjelaskan cara menjalankan aplikasi dari Windows, termasuk cara membuka vault Brain di Obsidian.

---

# 17. ATURAN KERJA AI CODING AGENT

1. Periksa seluruh workspace terlebih dahulu.
2. Jangan menimpa file yang sudah ada tanpa memeriksa isinya.
3. Jangan menghapus konfigurasi yang masih digunakan.
4. Jangan membuat semua modul sekaligus.
5. Jangan membuat tombol palsu.
6. Jangan mengklaim fitur selesai jika belum diuji.
7. Jangan menyimpan API key di frontend atau di Brain.
8. Jangan membuat provider palsu yang seolah terhubung ke layanan nyata; mock harus berlabel jelas.
9. Terapkan error handling, logging, retry, dan timeout.
10. Kode modular dengan type hints.
11. Buat automated tests.
12. Periksa penggunaan RAM dan disk; optimalkan proses background.
13. Dokumentasikan setiap keputusan arsitektur (dan catat juga di `brain/04-decisions/`).
14. Jangan mengganti teknologi utama tanpa menjelaskan alasan dan meminta persetujuan.
15. Jika informasi belum diketahui, jangan mengarang; pakai konfigurasi aman sementara dan dokumentasikan asumsinya.
16. **Jangan melanjutkan ke fase berikutnya sebelum saya menyetujuinya.**

---

# 18. TUGAS PERTAMA — MULAI PHASE 1

Mulai PHASE 1: PROJECT FOUNDATION.

Target:
1. Periksa workspace.
2. Buat monorepo dan struktur folder.
3. Siapkan backend FastAPI.
4. Siapkan React + TypeScript + Vite + Tailwind.
5. Siapkan PostgreSQL 16 dengan pgvector.
6. Siapkan Redis.
7. Siapkan Docker Compose.
8. Siapkan environment configuration.
9. Inisialisasi vault Brain kosong (struktur folder Bagian 5.2 + `00-company/README.md`) yang bisa dibuka di Obsidian.
10. Implementasikan health check (backend, database, pgvector, Redis, AI provider, storage, Brain).
11. Hubungkan frontend dengan backend.
12. Buat halaman dashboard awal.
13. Buat logging.
14. Buat dokumentasi.
15. Jalankan seluruh service.
16. Jalankan automated tests dan perbaiki seluruh error.

Dashboard awal menampilkan:
- Status Backend.
- Status Database (+ pgvector).
- Status Redis.
- Status AI Provider (tampilkan **MOCK** sampai provider nyata dikonfigurasi).
- Status Storage.
- Status Brain (lokasi vault, jumlah catatan, writable atau tidak).
- Total Missions.
- Total AI Employees.
- Production Jobs.
- Approval Queue.
- Status Kill Switch (OFF) dan Publishing (OFF secara default), serta keterangan "Review Manager wajib sebelum upload: AKTIF (terkunci)".
- Menu sidebar **AI Office** boleh sudah ada, tetapi berisi keterangan "Tersedia di Phase 5" (bukan tombol palsu).

PHASE 1 selesai hanya jika:
- Frontend dan backend berjalan.
- PostgreSQL (dengan pgvector) dan Redis dapat diakses.
- Vault Brain terbentuk dan health check Brain berfungsi.
- Frontend berhasil mengambil data backend.
- Automated tests berhasil.
- Dokumentasi Windows tersedia.

Setelah PHASE 1 selesai, tampilkan:
- Daftar file yang dibuat.
- Perintah untuk menjalankan aplikasi.
- Hasil pengujian.
- Masalah yang belum terselesaikan.
- Rekomendasi langkah berikutnya.

**BERHENTI SETELAH PHASE 1. JANGAN LANJUT KE PHASE 2 SEBELUM MENDAPATKAN PERSETUJUAN SAYA.**

Tujuan akhir: membangun AI COMPANY OS — perusahaan AI kosongan yang dapat diberi misi apa pun (konten dengan auto upload setelah review & approval Manager, startup, website + promosi, dan lainnya), memiliki otak permanen yang tidak hilang saat provider AI diganti, dapat diperiksa isinya melalui Brain Explorer dan Obsidian, memiliki AI Office untuk melihat seluruh pegawai AI bekerja secara langsung, serta tetap menempatkan saya sebagai Human Manager yang memegang kendali atas otonomi, anggaran, dan setiap tindakan berisiko.
