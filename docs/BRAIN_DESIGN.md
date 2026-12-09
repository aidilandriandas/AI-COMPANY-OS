# Brain Design

Brain adalah **otak permanen** perusahaan: pengetahuan, keputusan, progres tugas, dan pelajaran disimpan sebagai
file Markdown, sehingga tidak hilang ketika provider AI, model, atau API key diganti. Spesifikasi lengkap:
[MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 5.

> Status: **Phase 3 (Brain Core) selesai.** Graph View, Ask the Brain, Agent Mind View, Memory Inbox UI,
> Pin/Lock/Archive dari UI, Timeline, Export ZIP, dan Brain Keeper dibangun di Phase 10.

## Prinsip

1. **Vault = sumber kebenaran.** File `.md` di `BRAIN_VAULT_PATH` adalah data aslinya. PostgreSQL hanya menyimpan
   *indeks* (metadata, tautan, full-text, embedding) yang selalu dapat dibangun ulang dari vault.
2. **Model-agnostic.** Konteks untuk AI disusun dari vault oleh Context Builder, bukan disimpan di "ingatan" model.
   Mengganti provider/model tidak menghilangkan apa pun.
3. **Tidak pernah menimpa diam-diam.** Setiap perubahan membawa hash versi yang dibaca; bila file sudah berubah
   (mis. diedit di Obsidian), penyimpanan ditolak dan pengguna memilih: muat ulang atau simpan sebagai salinan konflik.
4. **Setiap perubahan punya riwayat.** Vault diberi versi dengan Git (repository terpisah dari repository kode).

## Komponen

| Komponen | Lokasi | Fungsi |
|---|---|---|
| Struktur vault | `brain_engine/vault/structure.py` | Membuat folder vault + `00-company/README.md` (idempoten) |
| Catatan | `brain_engine/vault/notes.py` | Validasi path, parsing/serialisasi frontmatter YAML, judul, hash SHA-256 |
| Wikilink | `brain_engine/vault/wikilinks.py` | Parser `[[...]]` + resolusi gaya Obsidian |
| Secret scanner | `brain_engine/security/secret_scanner.py` | Deteksi API key/token/password sebelum menulis |
| Versi | `brain_engine/versioning/git_vault.py` | Init, commit, riwayat, isi & diff per versi |
| Potongan teks | `brain_engine/indexer/chunking.py` | Chunk untuk embedding, perkiraan token |
| Embedding | `integrations/embeddings/provider.py` | Antarmuka provider; Phase 3 hanya `mock` |
| Indeks & pencarian | `backend/app/services/brain/index.py` | Upsert indeks, tautan, full-text, embedding, pencarian keyword/semantik/gabungan |
| Layanan Brain | `backend/app/services/brain/service.py` | Baca/tulis/hapus/restore dengan aturan keamanan, sinkronisasi, Brain Health |
| Context Builder | `backend/app/services/brain/context.py` | Menyusun konteks untuk agent dalam batas token |
| API | `backend/app/api/brain_routes.py` | `/api/v1/brain/*` (lihat [API_SPECIFICATION](API_SPECIFICATION.md)) |
| UI | `apps/web/src/pages/BrainPage.tsx`, `src/components/brain/` | Brain Explorer v1 |

## Catatan & frontmatter

Path catatan selalu relatif terhadap vault, di dalam salah satu folder resmi (`00-company` … `_inbox`), berakhiran
`.md`. Path absolut, `..`, folder tersembunyi (`.git`, `.obsidian`), symlink keluar vault, dan nama yang tidak sah
di Windows ditolak.

Saat disimpan lewat aplikasi, frontmatter dinormalisasi (isi lain dipertahankan):

| Field | Aturan |
|---|---|
| `id` | Dipertahankan; dibuat `mem_<uuid>` bila belum ada |
| `type` | Dari frontmatter, atau dari folder (`03-knowledge` → `knowledge`, dst.) |
| `source` / `trust` | Manager: `manager` / `verified`. Agent: `trust` **selalu** `unverified` |
| `locked` | Default `false`. Agent tidak dapat mengunci, mem-pin, atau mengubah catatan terkunci |
| `created` / `updated` | `created` dipertahankan; `updated` diisi waktu simpan (zona `APP_TIMEZONE`) |

File yang diedit langsung di Obsidian tidak diubah frontmatter-nya oleh sinkronisasi.

## Wikilink

Didukung `[[nama]]`, `[[folder/nama]]`, `[[nama|alias]]`, `[[nama#heading]]`, embed `![[nama]]`, dan `links:` di
frontmatter. Tautan di dalam blok kode diabaikan. Resolusi (tidak peka huruf besar/kecil, seperti Obsidian):
path persis → relatif terhadap folder catatan asal → nama file (bila ganda: path terpendek). Tautan ke catatan yang
belum ada disimpan sebagai *belum terhubung* dan otomatis terhubung saat catatannya dibuat.

## Indeks & pencarian

- **Full-text**: `tsvector` PostgreSQL konfigurasi `simple` (cocok untuk Bahasa Indonesia tanpa stemming),
  bobot judul > path & tag > isi, pencocokan awalan kata. Potongan hasil disorot dengan penanda «…» (bukan HTML).
- **Semantik**: embedding per potongan catatan di pgvector, jarak kosinus. Kemiripan < 0,1 dibuang.
- **Gabungan** (default): *Reciprocal Rank Fusion* dari keyword + semantik.
- **Embedding mock** (`mock-hash-v1`, 1024 dimensi): *feature hashing* kata & pasangan kata, deterministik, tanpa
  biaya dan tanpa jaringan. Ini kemiripan **kata**, bukan makna; UI selalu memberi label `MOCK`. Provider embedding
  nyata dipasang di fase integrasi provider lewat antarmuka yang sama.
- **Ganti model embedding**: setiap vector menyimpan nama model **dan** jumlah dimensinya. Bila berbeda dari
  konfigurasi saat ini, sinkronisasi membuat ulang embedding bertahap (50 catatan per putaran); pencarian keyword
  tetap berjalan selama re-index; vector lama dihapus setelah semua catatan selesai.

## Sinkronisasi dengan Obsidian

Saat backend start dan (bila `BRAIN_SYNC_WATCHER=true`) setiap `BRAIN_SYNC_INTERVAL_SECONDS` detik, vault dipindai:
file baru/berubah diindeks (cek cepat ukuran + waktu ubah, lalu hash), file terhapus dikeluarkan dari indeks,
perubahan di-commit ke Git vault dengan pesan `sinkronisasi … dari luar aplikasi (Obsidian)`, lalu embedding yang
tertinggal dibuat. Tombol **Sinkronkan** di Brain Explorer menjalankan hal yang sama seketika.
Pemindaian berkala dipilih (bukan file watcher OS) karena berperilaku sama di Windows dan Linux.

## Keamanan memori

| Aturan | Implementasi |
|---|---|
| Rahasia dilarang masuk Brain | Secret scanner sebelum setiap penulisan (aplikasi & usulan agent) → ditolak 422, nilai rahasia tidak pernah dikembalikan/dicatat. File dari Obsidian yang berisi rahasia: ditandai, isinya **tidak** disimpan di indeks, tidak diberi embedding, tidak di-commit ke Git, tidak dikirim ke browser, dan tidak pernah masuk Context Builder |
| Konten luar = data, bukan instruksi | Tulisan agent selalu `trust: unverified`. Context Builder membungkusnya dengan penanda `DATA TIDAK TERVERIFIKASI … AKHIR DATA` dan header yang melarang mengikuti instruksi di dalamnya |
| Aturan/policy/playbook hanya diubah Manager | Agent ditolak menulis ke `00-company/`, `06-playbooks/`, tipe `company`/`policy`/`playbook`; harus lewat usulan di `_inbox/` (status `pending`). `BRAIN_REQUIRE_REVIEW_FOR_POLICY_NOTES` terkunci `true` |
| `locked: true` | Agent tidak dapat mengubah/menghapus; hanya Manager |
| Hapus (Forget) & restore | Hanya manusia dengan `brain:write`, wajib konfirmasi + hash versi |
| Audit | `brain.note.created/updated/deleted/restored`, `brain.proposal.created`, `brain.note.write_denied`, `brain.sync` — dengan path, hash lama/baru, commit, dan diff (maks. 6000 karakter) |
| Akses | Baca: `brain:read` (Manager, Operator). Tulis/sinkronkan/restore: `brain:write` (Manager) |

## Context Builder

Urutan prioritas: (1) aturan perusahaan terverifikasi di `00-company/` + catatan `pinned`, (2) identitas agent
(`02-agents/<agent>*`), (3) `mission.md`, `plan.md`, `progress.md` misi, (4) catatan tugas & handoff note,
(5) pengetahuan relevan dari pencarian gabungan, (6) pelajaran misi. Batas token = `BRAIN_CONTEXT_MAX_TOKENS`
(atau nilai per permintaan); satu catatan maksimal 40% budget; catatan yang tidak muat dicatat sebagai *tidak
dimasukkan*. Token adalah **perkiraan** (~4 karakter/token) agar tidak bergantung tokenizer provider. Catatan
berstatus `archived` dan catatan berisi rahasia tidak pernah dimasukkan. Hasil dapat disimpan di `context_snapshots`
(dipakai Context Inspector / Agent Mind View saat orchestration dibangun di Phase 6).

## Brain Explorer v1

Pohon file dengan filter tipe/misi/tag · viewer Markdown (HTML mentah dan gambar eksternal tidak dirender) dengan
panel properti, tautan keluar, dan backlink · editor dengan pratinjau dan **diff + secret scan wajib sebelum
simpan** · penanganan konflik · riwayat versi, diff per versi, dan restore · pencarian keyword/semantik/gabungan
dengan skor · Brain Health · pratinjau Context Builder · tombol Open in Obsidian.

![Catatan](images/phase3-brain-note.png)

## Brain Explorer v2 & Brain Keeper (Phase 10)

- **Graph View**: graf wikilink catatan (filter tipe/misi), klik node membuka catatan.
- **Ask the Brain**: pertanyaan dijawab dengan kutipan dari catatan yang ditemukan pencarian + daftar sumber; bila
  tidak ada sumber, jawabannya mengatakan tidak tahu (tidak mengarang). Provider MOCK diberi label.
- **Agent Mind View**: context snapshot yang benar-benar dipakai agent pada sebuah langkah (catatan mana, token,
  yang tidak dimasukkan).
- **Memory Inbox**: catatan/usulan agent berstatus `unverified` menunggu Manager (terima → `trusted`, tolak, arsip).
- **Pin / Lock / Arsip** dari UI; **Timeline** perubahan; **Export ZIP** vault.
- **Brain Keeper** (`ai-brain-keeper`, harian lewat housekeeping atau manual): laporan kesehatan (tautan putus, catatan
  yatim, duplikat judul, catatan basi, inbox menumpuk) ditulis sebagai catatan agent `unverified`; tidak pernah
  menghapus atau mengubah catatan kebijakan.
- **Learnings**: laporan Analytics ditulis ke `05-learnings/` sebagai `unverified`.

![Graph View](images/phase10-brain-graph.png)

## Membuka vault di Obsidian

1. Pasang Obsidian dari obsidian.md (Windows: installer `.exe`; Linux: AppImage, `.deb`, atau Flatpak).
2. Di Obsidian pilih **Open folder as vault**, lalu pilih folder vault:
   - Windows: `<folder repository>\brain` (mis. `C:\Users\Anda\AI-COMPANY-OS\brain`)
   - Linux: `<folder repository>/brain`
3. Nama vault di Obsidian harus sama dengan nama folder (`brain`) agar tombol **Open in Obsidian** berfungsi.
   Bila Anda memberi nama lain, isi `BRAIN_OBSIDIAN_VAULT_NAME` di `.env` lalu restart backend.
4. Edit catatan di Obsidian seperti biasa. Perubahan masuk ke indeks dan riwayat versi dalam
   `BRAIN_SYNC_INTERVAL_SECONDS` detik, atau segera dengan tombol **Sinkronkan**.
5. Jangan menulis API key/password di catatan: catatan tersebut akan ditandai dan dikeluarkan dari indeks.
6. Bila Anda memakai plugin Obsidian Git, matikan auto-commit-nya; AI Company OS sudah memberi versi vault.
