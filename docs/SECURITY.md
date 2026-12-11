# Security

## Prinsip

1. **Review & approval Manager wajib sebelum setiap upload** — terkunci di konfigurasi
   (`REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=true`, `ALLOW_UNAPPROVED_PUBLISH=false`). Nilai lain → aplikasi menolak start.
2. `PUBLISHING_ENABLED=false` dan `KILL_SWITCH=false` secara default.
3. Rahasia hanya di backend (`.env`, nanti: penyimpanan terenkripsi). Tidak pernah di frontend, `VITE_*`, log, atau Brain.
4. Mock provider berlabel jelas `MOCK`; adapter yang belum dibuat tidak pernah dilaporkan sebagai terhubung.
5. Database dan Redis hanya di-bind ke `127.0.0.1` dan tidak boleh diekspos ke internet.

## Sudah diterapkan (Phase 1–10)

| Kontrol | Implementasi |
|---|---|
| Nilai keamanan terkunci | `backend/app/core/config.py` (`UnsafeConfigurationError`) |
| Rahasia kuat di staging/production | Validasi panjang minimal 32 karakter |
| Rahasia tidak bocor | `SecretStr` di settings; sensor di logger (nilai dikenal + pola `sk-…`, `Bearer …`, `api_key=…`, password di URL database/Redis) |
| CORS terbatas | Daftar origin eksplisit (`CORS_ORIGINS`) |
| Port lokal saja | `docker-compose.yml` bind `127.0.0.1` |
| Pesan error aman | Error tak tertangani → `500` generik + `request_id`, detail hanya di log |
| AI Employee & Mission Plan | Merekrut, mengubah profil, approve/reject rencana, menugaskan hanya oleh manusia `missions:manage` (diperiksa di service; agent/sistem → 403 + audit). AI CEO tidak dapat meng-approve rencananya sendiri. Provider selain `mock` ditolak sampai adapter ada |
| Profil & template agent | Prompt/skill/tugas/rencana/template impor dipindai secret scanner; tool hanya dari katalog; `max_risk_level` bukan izin (tetap lewat Policy Engine); risiko tugas ≤ batas employee |
| Import YAML/JSON | `yaml.safe_load` (tanpa objek Python), maks 200 KB, skema & tingkat risiko divalidasi, selalu jadi template kustom (bawaan tidak bisa ditimpa) |
| Brain identitas agent | `02-agents/<kode>.md`, `plan.md`, catatan tugas ditulis atas nama Manager (aktor manusia); aturan sistem "hanya `_inbox`" tidak dilonggarkan |
| Runtime agent (Phase 6) | Policy Engine dicek sebelum **setiap** langkah, bukan hanya saat mulai; tahap R3+ berhenti di `waiting_approval`; Kill Switch & misi dijeda menghentikan run; employee dinonaktifkan → run dijeda. Agent tidak bisa menjalankan, me-retry, atau meng-approve run-nya sendiri |
| Talk to Employee | Instruksi berisiko (upload/publish, deploy, hapus, bayar) diubah menjadi permintaan agent ke Policy Engine — tidak pernah dijalankan langsung. Pesan dipindai secret scanner dan tercatat di Brain & audit |
| WebSocket | Token di pesan pertama (bukan URL/log), batas 5 detik, izin `missions:read`, token kedaluwarsa → tutup `4401`; event tidak memuat rahasia |
| Workflow Studio | Tahap R3+ (review/publish) tidak bisa dihapus/diubah; risiko tidak bisa diturunkan; edit konkuren ditolak (`base_version`) |
| Media (Phase 7) | File video/audio dialirkan lewat URL bertanda tangan HMAC-SHA256 (kunci turunan `JWT_SECRET`) yang terikat ke satu aset + waktu kedaluwarsa (`MEDIA_URL_TTL_SECONDS`); token sesi tidak pernah masuk URL. Path file divalidasi tetap di dalam `storage/videos` (traversal ditolak) |
| Content Factory | Brief berisi rahasia ditolak; URL sumber hanya http/https; aksi buat/produksi ulang/arsip hanya akun manusia (`missions:manage`); naskah hanya memakai klaim terverifikasi; video lulus QC berstatus `ready_for_review` — **tidak ada upload** (Phase 8, tetap butuh approval Manager); `storage/` di-ignore Git |
| Proses eksternal | FFmpeg/eSpeak/Piper dipanggil dengan daftar argumen (tanpa shell), teks narasi lewat file/stdin, ada batas waktu |
| Approval & Publishing (Phase 8) | Keputusan hanya manusia ber-`approval:decide` (diperiksa di service); approval terikat SHA-256 video + hash metadata dan kedaluwarsa; validasi ulang tepat sebelum upload (approval, hash, platform, Kill Switch, `PUBLISHING_ENABLED`); idempotensi; hanya API resmi (tanpa otomasi browser). OAuth: authorization code + PKCE, `state` sekali pakai disimpan sebagai hash; access/refresh token dienkripsi Fernet (kunci HKDF dari `ENCRYPTION_KEY`), tidak pernah dikirim ke browser atau log; `YOUTUBE_CLIENT_SECRET` hanya di `.env` backend. Tautan "terpublikasi" hanya http/https |
| `.gitignore` | `.env`, `storage/`, `brain/`, `logs/` tidak di-commit |
| `.env` | Rahasia acak dibuat skrip setup; di Linux/macOS izin file `600` |
| Password | Argon2id; kebijakan min. 12 karakter, 3 jenis karakter, tidak memuat username/email; tidak pernah dicatat |
| Login | Pesan error sama untuk user tak dikenal & password salah (+ waktu respons disamakan); kunci 15 menit setelah 5 kali gagal |
| Token | Access JWT HS256 15 menit (algoritma dikunci, `none` ditolak, issuer & `typ` diperiksa); refresh token opaque di cookie `HttpOnly`+`SameSite=Strict`, disimpan sebagai SHA-256 |
| Sesi | Divalidasi di database setiap request; logout, ganti password, dan menonaktifkan user mencabut sesi seketika |
| Pencurian refresh token | Rotasi setiap refresh; pemakaian ulang token lama mencabut **semua** sesi user + audit `auth.refresh_reuse_detected` |
| Access token di frontend | Hanya di memori (tidak di localStorage) |
| RBAC | Role `manager` / `operator` / `viewer`; `approval:decide`, `settings:manage`, `users:manage` hanya Manager (dicek saat startup dan di tes) |
| Akun manusia saja | `account_type = 'human'` (constraint DB). AI Employee tidak dapat login atau menyetujui apa pun |
| Manager terakhir | Tidak bisa dinonaktifkan / diturunkan role-nya; user tidak bisa menonaktifkan dirinya sendiri |
| Audit log | Login (sukses/gagal/terkunci), logout, refresh reuse, ganti/reset password, user create/update, sesi dicabut, akses ditolak (403). Ditulis dalam transaksi terpisah sehingga event gagal tetap tercatat. Tabel append-only (trigger menolak UPDATE/DELETE/TRUNCATE) |
| Endpoint | Semua endpoint data membutuhkan login; publik hanya `/health/live`, `/health/ready` (tanpa detail), `/system/info`, login & refresh |
| Production | Menolak start tanpa `JWT_SECRET`/`ENCRYPTION_KEY` kuat atau dengan `AUTH_COOKIE_SECURE=false` |
| Brain: rahasia | Secret scanner (API key OpenAI/Anthropic/Google/AWS/GitHub/Stripe/Slack/HF, private key, JWT, bearer, kredensial di URL, `password=`/`api_key:`…, nilai rahasia aplikasi) sebelum menulis. File berisi rahasia dari Obsidian dikeluarkan dari indeks, Git vault, browser, dan konteks AI |
| Brain: prompt injection | Tulisan agent selalu `trust: unverified`; Context Builder membungkus data tak terverifikasi dan menaruh aturan perusahaan di urutan pertama |
| Brain: aturan & policy | Agent tidak dapat menulis `00-company/`, `06-playbooks/`, tipe policy/playbook, atau catatan `locked`; wajib usulan ke `_inbox/`. `BRAIN_REQUIRE_REVIEW_FOR_POLICY_NOTES` terkunci |
| Brain: path | Path relatif tervalidasi; `..`, path absolut, folder tersembunyi, symlink keluar vault ditolak |
| Brain: konflik | Penulisan wajib membawa hash versi; tidak pernah menimpa perubahan Obsidian diam-diam |
| Brain: tampilan | Markdown dirender tanpa HTML mentah dan tanpa memuat gambar eksternal; sorotan hasil pencarian bukan HTML |
| Brain: Git vault | Hook git dimatikan (`core.hooksPath`), tanpa signing/prompt, identitas commit lokal `*@*.aicos.local` (bukan email asli) |
| Brain: audit | Tulis, hapus, restore, usulan, penolakan, dan sinkronisasi tercatat dengan diff |
| Policy Engine | R3 (publish) & R5 (critical) tidak pernah otomatis: ditolak API, dicegah CHECK constraint database, dan dinaikkan ke "butuh approval" saat evaluasi apa pun isi database. Lihat [POLICY_AND_AUTONOMY.md](POLICY_AND_AUTONOMY.md) |
| Kill Switch | Global (dashboard / `.env`, yang dari `.env` tak bisa dimatikan dari UI) & per misi: R2–R5 diblokir seketika, permintaan menunggu dibatalkan, approve ditolak selama aktif. AI Employee tidak dapat mengendalikannya; sistem hanya boleh menyalakan |
| Keputusan & policy | Hanya akun manusia dengan permission yang dapat approve/reject, mengubah policy, atau settings — diperiksa di service (bukan hanya endpoint) sehingga agent tidak bisa melewatinya |
| Settings | Hanya kunci whitelist yang bisa diubah dari dashboard, permission per kunci; aturan terkunci, rahasia, dan provider ditolak (403 + audit). API settings tidak pernah mengembalikan rahasia |
| Misi | Teks misi berisi rahasia ditolak; catatan Brain misi tidak menimpa catatan yang sudah ada |
| `.gitignore` | Pola data lokal (`/brain/`, `/logs/`) di-anchor ke root; tes otomatis memastikan kode sumber tidak ikut ter-ignore |

| Pratinjau situs (Phase 9) | HTML hasil AI dilayani di path bertanda tangan HMAC berumur pendek dengan CSP `sandbox; default-src 'none'` + iframe `sandbox=""`: tidak ada skrip, tidak bisa membaca sesi/token dashboard. Path divalidasi, file dibaca dari bundle; `/media` juga diberi CSP sandbox |
| Situs & kode (Phase 9) | JSON-LD di-escape (`<`, `>`, `&`); QA hard-fail bila ada skrip pihak ketiga atau pola rahasia/API key di file situs; brief berisi rahasia ditolak; git MVP lokal tanpa remote |
| Deploy & promosi (Phase 9) | R3: hanya setelah approval terikat SHA-256 `site.zip` + hash teks promosi; validasi ulang sebelum deploy; `NETLIFY_AUTH_TOKEN` hanya di `.env` backend (disensor di log, tidak pernah di respons/`VITE_`); posting tanpa URL online diblokir (tidak ada tautan palsu) |

| Biaya (Phase 10) | Budget Engine memeriksa batas global/misi/karyawan sebelum setiap pekerjaan berbiaya (langkah agent, balasan chat, giliran rapat); batas tercapai → pekerjaan tidak dimulai + notifikasi. Semua panggilan tercatat di `cost_records`, termasuk yang ditolak model tetapi ditagih |
| API key dari Settings | Key dikirim sekali (HTTPS bila dipasang) ke endpoint khusus Manager (`settings:manage`), disimpan terenkripsi Fernet (kunci dari `ENCRYPTION_KEY`) di `system_settings`, tidak pernah dikembalikan API (hanya 4 karakter terakhir), tidak ada di audit log (hanya jenis perubahan), input `type=password` dikosongkan setelah simpan. Tombol test hanya memanggil daftar model (tanpa token, tanpa biaya); pesan error tidak memuat key |
| Provider AI nyata (Phase 10) | `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` hanya di `.env` backend, disensor di log, tidak pernah di respons API/`VITE_`; status `CONFIGURED` tidak mengirim permintaan uji (tidak ada biaya diam-diam); model tanpa harga ditolak; keluaran model tetap melewati Policy Engine & approval yang sama |
| Rapat AI (Phase 10) | Usulan berisiko di notulen menjadi permintaan Approval Center (R3+) atau diblokir; Kill Switch menghentikan rapat |
| Backup & retensi (Phase 10) | Password database lewat env `PGPASSWORD`, bukan argumen proses; unduhan backup butuh `settings:manage` dan path diverifikasi di dalam `BACKUP_PATH`; hapus file versi hanya untuk status gagal/ditolak/dibatalkan, hanya ID kandidat saat ini, dengan konfirmasi Manager; versi final & catatan Brain tidak pernah dihapus otomatis |
| Desktop (Phase 10) | Tauri: CSP ketat, capability minimal untuk jendela utama, hanya origin backend yang dimuat di jendela; tautan lain dibuka di browser sistem. Dashboard satu origin dengan API sehingga cookie refresh tetap `SameSite=strict` |

## Belum diterapkan (fase berikutnya)

- Pembatasan laju (rate limit) per IP di level reverse proxy, 2FA untuk Manager — dipertimbangkan sebelum production.
- Role database terpisah (bukan pemilik tabel) agar trigger audit tidak bisa dimatikan aplikasi.
- Key provider AI disimpan di `.env` backend (tidak di database); vault rahasia OS/keyring dipertimbangkan.
- Backup belum dienkripsi; simpan `BACKUP_PATH` di disk terenkripsi atau salin ke lokasi aman.
- Secret scanner berbasis entropi untuk rahasia berformat tak dikenal — dipertimbangkan.
- Code signing installer desktop (Windows/macOS) — butuh sertifikat milik pemilik produk.

## Melaporkan masalah

Jangan menempelkan isi `.env` atau API key ke issue/chat. Sertakan `request_id` dari respons atau log.
