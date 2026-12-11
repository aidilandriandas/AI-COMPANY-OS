# Architecture

## Gambaran besar

```
┌──────────────────────────┐      ┌─────────────────────────────────────────────┐
│ Web Dashboard (React)    │      │ Backend (FastAPI, Python 3.12)              │
│ Desktop (Tauri, Phase 10)│─────▶│  /api/v1/health, /dashboard/summary, ...    │
│ apps/web                 │ HTTP │  core/config  (aturan keamanan terkunci)    │
└──────────────────────────┘      │  core/logging (JSON + sensor rahasia)       │
                                  │  services/health (cek paralel + timeout)    │
                                  └───────┬───────────┬───────────┬─────────────┘
                                          │           │           │
                                PostgreSQL 16     Redis 7     Filesystem
                                + pgvector        (queue,     storage/ + brain/
                                (Docker)          cache)      (vault Obsidian)
```

Lapisan target lengkap (Company Core + Missions, Brain, Policy Engine, AI Office) dijelaskan di
[MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 4. Dokumen ini mencatat apa yang **sudah** dibangun dan
keputusan arsitekturnya.

## Yang dibangun di Phase 1

| Komponen | Lokasi | Keterangan |
|---|---|---|
| Konfigurasi | `backend/app/core/config.py` | pydantic-settings, dibaca dari `.env`. Aturan review Manager & larangan publish tanpa approval **terkunci**: nilai tidak aman → aplikasi menolak start. Production wajib JWT_SECRET/ENCRYPTION_KEY kuat. |
| Logging | `backend/app/core/logging.py` | JSON per baris ke stdout + `logs/app.log` (rotasi 5 MB × 5). Rahasia yang dikenal dan pola token/password/URL kredensial disensor. Setiap request punya `X-Request-ID`. |
| Health check | `backend/app/services/health.py` | Backend, PostgreSQL (+pgvector), Redis, AI provider, storage, Brain. Dicek paralel di thread dengan timeout, sehingga satu komponen mati tidak membuat endpoint menggantung. |
| Dashboard summary | `backend/app/services/dashboard.py` | Metrik yang fiturnya belum dibangun dikembalikan `null` + fase, bukan angka palsu. Status keamanan (review terkunci, publishing, kill switch). |
| Brain vault | `brain_engine/vault/structure.py` | Membuat struktur folder vault + `00-company/README.md` secara idempoten (tidak pernah menimpa). Inspeksi tanpa memuat isi file ke RAM. |
| Provider status | `integrations/llm/registry.py` | Hanya `mock` yang didukung. Provider lain ditampilkan `NOT_IMPLEMENTED`, tidak pernah seolah terhubung. |
| Migrasi | `backend/migrations` | Alembic; revisi `0001_enable_pgvector`. |
| Frontend | `apps/web` | React 19 + Vite + Tailwind 4 + Zustand. Data dari backend lewat proxy Vite `/api`. Auto-refresh 15 detik, berhenti saat tab tersembunyi. Menu fase berikutnya ditampilkan nonaktif dengan label fase (bukan tombol palsu). |
| Infrastruktur | `docker-compose.yml` | `pgvector/pgvector:pg16` dan `redis:7-alpine`, port di-bind ke `127.0.0.1`, batas memori, healthcheck. |

## Yang dibangun di Phase 2

| Komponen | Lokasi | Keterangan |
|---|---|---|
| Model | `backend/app/models/` | `identity.py` (User, Role, Permission, UserSession), `audit.py` (ActivityLog), `base.py` (UUID + timestamp, konvensi nama constraint) |
| Migrasi | `backend/migrations/versions/0002_identity_audit.py` | Tabel, trigger append-only, seed RBAC (snapshot) |
| Katalog RBAC | `backend/app/security/permissions.py` | 14 permission, 3 role; assert bahwa permission khusus Manager tidak bocor ke role lain |
| Password & token | `backend/app/security/passwords.py`, `tokens.py` | Argon2id; JWT HS256; refresh token opaque + SHA-256 |
| Dependency | `backend/app/security/deps.py` | `get_current_user` (token + sesi di DB), `require_permission(...)` (403 + audit) |
| Service | `backend/app/services/auth.py`, `users.py`, `audit.py` | Login/lockout, rotasi & deteksi reuse refresh, kelola user, audit di transaksi terpisah |
| API | `backend/app/api/auth_routes.py`, `admin_routes.py` | `/auth/*`, `/users`, `/roles`, `/audit-logs` |
| CLI | `backend/app/cli.py` | Administrasi akun dari terminal |
| Frontend | `apps/web/src/` | React Router; `stores/authStore.ts` (token di memori); `services/api.ts` (Bearer, refresh otomatis saat 401, satu refresh untuk banyak request); halaman Login, Users, Audit, Account |
| Linux | `scripts/linux/`, `Makefile` | Setup, dev (semua proses sekaligus), tes |

## Yang dibangun di Phase 3

Rincian: [BRAIN_DESIGN.md](BRAIN_DESIGN.md).

| Komponen | Lokasi |
|---|---|
| Vault (path, frontmatter, wikilink) | `brain_engine/vault/` |
| Secret scanner | `brain_engine/security/secret_scanner.py` |
| Versi Git vault | `brain_engine/versioning/git_vault.py` |
| Chunking & perkiraan token | `brain_engine/indexer/chunking.py` |
| Provider embedding (mock) | `integrations/embeddings/provider.py` |
| Indeks, pencarian, layanan, Context Builder | `backend/app/services/brain/` |
| Model & migrasi | `backend/app/models/brain.py`, `0003_brain_index` |
| API | `backend/app/api/brain_routes.py` |
| Sinkronisasi berkala | `backend/app/main.py` (`_brain_sync_loop`, tidak berjalan di `APP_ENV=test`) |
| UI | `apps/web/src/pages/BrainPage.tsx`, `apps/web/src/components/brain/` |

## Yang dibangun di Phase 4

Rincian: [POLICY_AND_AUTONOMY.md](POLICY_AND_AUTONOMY.md), [MISSION_TEMPLATES.md](MISSION_TEMPLATES.md).

| Komponen | Lokasi |
|---|---|
| Aturan R0–R5 (murni) | `backend/app/policy/rules.py` |
| Policy Engine, Kill Switch, keputusan | `backend/app/services/policy.py` |
| Misi & template | `backend/app/services/missions.py`, `mission_templates.py` |
| Settings runtime | `backend/app/services/runtime_settings.py` |
| Dashboard | `backend/app/services/dashboard.py` |
| Model & migrasi | `backend/app/models/mission.py`, `policy.py`, `0004_mission_core` |
| API | `backend/app/api/mission_routes.py`, `/dashboard/summary` di `routes.py` |
| UI | `apps/web/src/pages/MissionsPage.tsx`, `SettingsPage.tsx`, `DashboardPage.tsx`, `components/missions/`, `stores/missionStore.ts`, `stores/killSwitchStore.ts` |

## Yang dibangun di Phase 5

Rincian: [AI_OFFICE.md](AI_OFFICE.md), [MISSION_TEMPLATES.md](MISSION_TEMPLATES.md).

| Komponen | Lokasi |
|---|---|
| Data agent, workflow, tool | `ai_engine/agent_templates/builtin.py`, `ai_engine/workflows/builtin.py`, `ai_engine/tools/catalog.py` |
| AI CEO planner (MOCK) | `ai_engine/agents/planner.py` |
| Layanan | `backend/app/services/agent_templates.py`, `employees.py`, `mission_plans.py`, `tasks.py`, `office.py`, `actors.py` |
| Model & migrasi | `backend/app/models/company.py`, `0005_employees` |
| API | `backend/app/api/company_routes.py` |
| UI | `apps/web/src/pages/EmployeesPage.tsx`, `OfficePage.tsx`, `office/OfficeMap.tsx`, `components/company/` |

## Yang dibangun di Phase 6

```
Manager ─▶ POST /tasks/{id}/run ─▶ task_runs (queued) ─▶ Celery "aicos-runs" / thread
                                                         │
                     LangGraph StateGraph (thread_id = run id, checkpoint PostgreSQL)
                     context ─▶ work ─▶ review ─▶ handoff      (Policy Engine sebelum tiap langkah)
                                                         │
             Brain (catatan tugas, handoff, Decision Log) · office_events ─▶ Redis pub/sub ─▶ WebSocket ─▶ AI Office v2
```

| Komponen | Lokasi |
|---|---|
| Langkah & graph LangGraph | `ai_engine/orchestrator/steps.py`, `runtime.py` |
| Chat model MOCK (`mock`, `mock-alt`) | `integrations/llm/chat.py`, `registry.py` |
| Runtime, antrean, pesan, workflow | `backend/app/services/orchestration.py`, `run_queue.py`, `messages.py`, `workflows.py` |
| Event & WebSocket | `backend/app/realtime/events.py`, `ws.py` |
| Worker | `workers/celery_app.py` |
| API | `backend/app/api/orchestration_routes.py` |
| UI | `pages/ProductionPage.tsx`, `WorkflowPage.tsx`, `OfficePage.tsx`, `office/HandoffLayer.tsx`, `components/orchestration/`, `services/realtime.ts` |

## Yang dibangun di Phase 7

```
Manager ─▶ POST /missions/{id}/content ─▶ artifacts + artifact_versions + 9 tugas (tasks.artifact_version_id)
                                          │  orkestrator Phase 6: context ─▶ produce (tool) ─▶ review ─▶ handoff
 riset ─▶ cek fakta ─▶ naskah ─▶ voice (Piper/eSpeak NG) ─▶ visual (Pillow) ─▶ subtitle (SRT/ASS)
       ─▶ render FFmpeg (MP4 1080×1920) ─▶ QC (ffprobe, loudness, black frame, skor) ─▶ metadata per platform
                                          │
       storage/videos/<misi>/<konten>/v<N>/ · media_assets (sha256) · Brain 01-missions/<misi>/content/
                                          │
       Content & Asset Library ◀── GET /media/{id}?sig=… (URL bertanda tangan, Range)
```

| Komponen | Lokasi |
|---|---|
| Fungsi murni: riset, cek fakta, naskah, subtitle, metadata, QC | `ai_engine/content/` |
| FFmpeg, TTS lokal, visual Pillow, pipeline file | `integrations/media/` |
| Service produksi, handler tiap tahap, URL bertanda tangan | `backend/app/services/content.py` |
| API | `backend/app/api/content_routes.py` |
| UI | `pages/LibraryPage.tsx`, `components/content/ContentParts.tsx` |
| Font (DejaVu, lisensi bebas) | `assets/fonts/` |

## Yang dibangun di Phase 8

```
QC lulus ─▶ publishing.open_review ─▶ approvals (pending_review) + metadata_revisions r1 ─▶ notifications
Approval Center ─▶ POST /approvals/{id}/approve ─▶ binding_problem() (hash file & metadata) ─▶ approvals (approved)
                                                 ─▶ publish_jobs per platform (api | manual, idempotency_key)
_publish_loop (API) ─▶ tick(): backfill · expire · recover · dispatch_due ─▶ Celery aicos.publish_job
worker ─▶ _claim (NO KEY UPDATE SKIP LOCKED) ─▶ validate_before_upload ─▶ adapter (youtube | mock) ─▶ published
```

| Komponen | Lokasi |
|---|---|
| Adapter platform (YouTube OAuth & upload, MOCK) | `integrations/publishing/` |
| Enkripsi token | `backend/app/security/crypto.py` |
| Service review, approval, jadwal, eksekusi, notifikasi | `backend/app/services/publishing.py` |
| API | `backend/app/api/publishing_routes.py` |
| UI | `pages/ApprovalCenterPage.tsx`, `pages/PublishingCenterPage.tsx`, `components/notifications/NotificationBell.tsx` |

## Yang dibangun di Phase 9

```
Studio ─▶ POST /missions/{id}/projects ─▶ projects.create_project ─▶ artifact (website|startup) + versi + Task per tahap
runtime Phase 6 (langkah `produce`) ─▶ content.produce_step ─▶ projects.HANDLERS[kind][stage]
   ─▶ ai_engine/web (writer · builder · audit · startup · mvp · promo · bundle) ─▶ storage/websites|startups/…/v<N>/
QA lulus ─▶ publishing.open_review (Phase 8, video_sha256 = SHA-256 site.zip) ─▶ Approval Center (pratinjau situs)
approve ─▶ job "website" (mock | netlify | manual) ─▶ record_deploy → hosted_sites ─▶ lepas job promosi `{url}`
```

| Komponen | Lokasi |
|---|---|
| Mesin web & startup (fungsi murni) | `ai_engine/web/` |
| Gambar OG, git MVP, adapter hosting (MOCK, Netlify) | `integrations/web/` |
| Service proyek (produksi, pratinjau bertanda tangan, deploy) | `backend/app/services/projects.py` |
| API | `backend/app/api/project_routes.py` |
| UI | `pages/StudioPage.tsx`, `components/projects/ProjectParts.tsx` (+ Approval/Publishing Center) |

## Keputusan arsitektur (ADR singkat)

1. **Backend dijalankan dari root repository** (`uvicorn backend.app.main:app`) agar paket `backend`,
   `brain_engine`, `integrations`, `ai_engine` dapat saling impor tanpa instalasi paket terpisah.
2. **uv sebagai pengelola Python**: mengunduh Python 3.12 otomatis di Windows dan membuat lockfile
   (`uv.lock`) agar dependency sama persis di semua mesin.
3. **SQLAlchemy sinkron + psycopg 3** untuk Phase 1. Pemeriksaan dijalankan di thread (`asyncio.to_thread`).
   Tetap sinkron di Phase 2 (beban rendah, satu Manager); async dipertimbangkan bila profiling menunjukkan kebutuhan.
4. **Image `pgvector/pgvector:pg16`** dipilih agar ekstensi pgvector tersedia tanpa kompilasi di Windows.
5. **React Router** ditambahkan di Phase 2 (sebelumnya tanpa router karena hanya ada satu halaman).
6. **Celery & LangGraph dipasang di Phase 6** (sebelumnya belum dibutuhkan). Lihat ADR 32–37.
7. **Tailwind 4** (plugin `@tailwindcss/vite`), tanpa file konfigurasi terpisah.
8. **Diverifikasi di Linux (Ubuntu 24.04)**; skrip Windows (`scripts/windows/*.ps1`) memanggil perintah yang sama.
9. **Access token di memori + refresh token di cookie httpOnly**: token yang bisa dibaca JavaScript berumur
   pendek; token berumur panjang tidak terjangkau JavaScript. Path cookie dibatasi `/api/v1/auth`.
10. **Sesi divalidasi di database setiap request** (bukan JWT murni stateless): biaya satu query kecil, tetapi
    logout, ganti password, dan menonaktifkan user berlaku seketika.
11. **Audit di transaksi terpisah**: event kegagalan (login gagal, 403) tetap tersimpan walaupun transaksi
    request di-rollback.
12. **Tidak ada akun default / password default**: akun Manager pertama dibuat lewat CLI/skrip setup.
13. **Tes memakai database terpisah** (`<nama>_test`) yang dibuat ulang per sesi pytest.
14. **Linux didukung setara Windows**: skrip `bash` + `Makefile`, helper lintas platform di `scripts/tools/`
    (Python standard library) agar logika setup tidak diduplikasi.
15. **Vault Markdown sebagai sumber kebenaran, PostgreSQL sebagai indeks**: indeks dapat dibangun ulang; Manager
    tetap bisa membaca/mengedit memori tanpa aplikasi (Obsidian).
16. **Git CLI untuk versi vault** (bukan library Git murni Python): Git sudah dibutuhkan untuk mengunduh kode, ada
    di Windows & Linux, dan riwayatnya dapat dibuka dengan alat Git apa pun. Bila tidak ada, versi nonaktif dan
    dilaporkan di Brain Health.
17. **Sinkronisasi berkala, bukan file watcher OS**: perilaku identik di Windows/Linux, tanpa dependency tambahan,
    cukup cepat (cek ukuran + waktu ubah dulu, hash hanya untuk file yang berubah).
18. **Kunci tulis tunggal per proses** untuk file + Git + indeks agar selalu konsisten. Konsekuensi: backend
    dijalankan satu worker; multi-worker memerlukan kunci terdistribusi (Redis) — dicatat untuk Phase 10.
19. **Ruang vector = nama model + dimensi**: vector yang beda model/dimensi tidak pernah dibandingkan, dan
    di-re-index bertahap.
20. **Embedding mock berbasis feature hashing** agar pencarian semantik dapat diuji end-to-end tanpa biaya;
    selalu berlabel MOCK.
21. **`react-markdown` + `remark-gfm`** untuk merender catatan: tidak merender HTML mentah secara default
    (aman terhadap XSS dari isi catatan).
22. **Policy Engine sebagai service backend yang dipanggil semua pelaku** (manusia, agent, sistem) dengan
    `PolicyActor`: pemeriksaan izin ada di service, bukan hanya di endpoint, sehingga agent di Phase 5–6 tidak
    bisa melewatinya.
23. **Override policy disimpan sebagai baris opsional** (tanpa baris = bawaan kode): bawaan bisa diperbaiki
    lewat kode, dan R3/R5 dijaga tiga lapis (validasi, CHECK database, `enforce_floor` saat evaluasi).
24. **Kill Switch `.env` OR dashboard**: `.env` = sakelar darurat di luar aplikasi yang tidak bisa dimatikan dari
    UI; dashboard = sakelar cepat Manager. Menyalakan membatalkan antrean R2–R5 agar tidak ada yang lolos setelah
    sakelar dimatikan lagi.
25. **Settings runtime = whitelist kunci + override di `system_settings`**: `.env` tetap sumber default dan
    satu-satunya tempat rahasia & aturan terkunci.
26. **Template misi sebagai data yang disinkronkan saat start** (upsert per `key` + `version`), bukan seed migrasi,
    agar template bawaan bisa diperbarui tanpa migrasi.
27. **Mission Switcher disimpan di localStorage (ID misi saja)**: bukan data sensitif; token tetap hanya di memori.
28. **Planner AI CEO dipisah sebagai fungsi murni di `ai_engine`** (input data → rencana JSON): versi MOCK
    sekarang, versi LLM nanti memakai antarmuka yang sama; database & policy tetap di backend.
29. **Approve rencana = transaksi DB dulu, catatan Brain sesudahnya**: `BrainService.write_note` meng-commit sesi,
    jadi catatan ditulis setelah employee & tugas tersimpan; gagal tulis catatan tidak membatalkan approve (dicatat di audit).
30. **Catatan Brain agent ditulis atas nama Manager**, bukan melonggarkan aturan sistem `_inbox`; executive yang
    dibuat saat start mendapat catatannya saat approve pertama atau lewat tombol "Buat catatan Brain".
31. **AI Office v1 = SVG statis + polling 10 detik**, tanpa canvas/game loop: ringan, aksesibel, dan jujur
    (tidak ada gerakan tanpa status backend). Real-time di Phase 6.
32. **LangGraph + `langgraph-checkpoint-postgres`** untuk runtime agent: graph linear dibangun dari data langkah,
    `thread_id` = ID run, sehingga crash/retry melanjutkan dari langkah terakhir tanpa mengulang pekerjaan.
    Tabel checkpoint dikelola `PostgresSaver.setup()` dan dikecualikan dari Alembic (`include_name`).
33. **Status run di tabel sendiri (`task_runs`)**, checkpoint hanya untuk state graph: dashboard tidak bergantung pada
    format internal LangGraph; satu run aktif per tugas dijamin unique index parsial.
34. **Celery sebagai antrean default, `thread` sebagai alternatif**: Celery (Redis broker, `acks_late`,
    `reject_on_worker_lost`, prefetch 1) tahan restart; mode `thread` untuk satu komputer tanpa worker. Windows memakai
    `--pool=solo`. Status worker di dashboard berasal dari ping Celery sungguhan, bukan asumsi.
35. **Event ditulis ke database dulu, baru dipublikasikan ke Redis**: riwayat event (Activity Feed) tetap ada walau
    Redis/WebSocket putus; klien memuat ulang snapshot setelah reconnect.
36. **WebSocket diautentikasi lewat pesan pertama** (`{"type":"auth","token":…}` ≤ 5 dtk), bukan query string, agar
    token tidak masuk log proxy/riwayat; izin `missions:read` dicek, re-auth sebelum token kedaluwarsa.
37. **Provider `mock-alt`** ditambahkan agar alur ganti provider di tengah tugas bisa diuji nyata tanpa API key;
    keduanya berlabel MOCK. Provider/model dibaca ulang sebelum setiap langkah.
38. **Instruksi berisiko dari chat diperlakukan sebagai permintaan agent** ke Policy Engine (bukan perintah langsung),
    sehingga Talk to Employee tidak bisa menjadi jalan pintas melewati approval.
39. **TTS lokal gratis sebagai default (`TTS_PROVIDER=auto`)**: Piper (bila modelnya diisi) → eSpeak NG → MOCK.
    Tanpa biaya & API key, berjalan di Windows/Linux; MOCK (nada) selalu berlabel dan diberi penalti QC.
40. **Visual prosedural dengan Pillow** (gradien, bentuk, teks, font DejaVu) agar semua aset orisinal dan berlisensi
    jelas (`owned-generated`); judul mengecil otomatis agar muat utuh, elipsis hanya bila tetap terlalu panjang.
41. **FFmpeg dipanggil sebagai proses dengan path relatif** (cwd = folder versi) di dalam filter
    (`subtitles=`, `fontsdir=`), karena path absolut Windows (`C:\…`) merusak sintaks filtergraph.
42. **Tahap produksi = langkah `produce` (jenis `tool`) di graph Phase 6**, bukan pipeline terpisah: retry,
    checkpoint, pause/kill switch, event real-time, dan AI Office berlaku sama. Alat tidak terpasang = gagal
    permanen (tanpa retry sia-sia) dengan pesan cara memasang.
43. **Auto-continue dibatasi per kelompok** (versi konten yang sama, atau tugas biasa saja) agar menyelesaikan satu
    tahap tidak ikut menjalankan tugas lain di misi yang sama.
44. **Media dialirkan lewat URL bertanda tangan HMAC berumur pendek**: `<video src>` tidak bisa mengirim header
    Authorization, dan token sesi tidak boleh masuk URL. Tanda tangan terikat ke satu aset + waktu kedaluwarsa.
45. **Penulis naskah tidak pernah mengarang fakta**: hanya klaim berstatus `verified` (URL http/https atau catatan
    Brain tepercaya) yang boleh dipakai; klaim penting tanpa sumber = hard-fail QC.
46. **Kode media di `integrations/media/` (adapter alat eksternal: FFmpeg, TTS, Pillow) + `ai_engine/content/` (logika
    murni)**, bukan di `media_engine/` dari kerangka MASTER_PROMPT: mengikuti pola fase sebelumnya (adapter provider di
    `integrations/`), sehingga mengganti TTS/renderer cukup menambah adapter. Folder kosong `media_engine/` tidak dipakai.
47. **Approval terikat isi, bukan hanya ID**: approval menyimpan SHA-256 file video dan hash metadata per platform;
    worker menghitung ulang hash file tepat sebelum upload. File/metadata berubah → approval `invalidated` dan review
    baru dibuat. Mengedit metadata membuat revisi baru, sehingga yang disetujui selalu yang terakhir dilihat Manager.
48. **Job per platform + `idempotency_key`** (hash approval+platform+video) dan klaim `SKIP LOCKED`: retry, restart worker,
    atau dua worker tidak pernah menghasilkan unggahan ganda. Upload macet ditandai gagal (tidak diulang otomatis)
    karena status di platform tidak pasti.
49. **Hanya API resmi; platform tanpa akses API = Manual Publishing Mode** (paket unduh + teks siap salin), bukan
    otomasi browser — sesuai aturan platform dan MASTER_PROMPT.
50. **Token OAuth dienkripsi Fernet dengan kunci HKDF dari `ENCRYPTION_KEY`** (library `cryptography`): tidak ada kunci
    baru untuk dikelola; OAuth memakai PKCE + `state` sekali pakai yang disimpan sebagai hash.
51. **Penjadwal publishing di proses API (asyncio loop), eksekusi di worker Celery**: cukup untuk satu instance; untuk
    multi-instance penjadwal perlu dipindah ke Celery beat dengan kunci terdistribusi (Phase 10).
52. **Klaim baris memakai `FOR NO KEY UPDATE SKIP LOCKED`**: event yang menulis FK ke baris yang sama memegang kunci
    `FOR KEY SHARE`; `FOR UPDATE` akan bentrok dan `SKIP LOCKED` melewati run/job yang baru dibuat.
53. **Website & startup memakai ulang `artifacts`/`artifact_versions`** (jenis baru), bukan tabel baru: Approval Center,
    publishing, versi, QC, dan Library sudah teruji; satu alur review untuk semua jenis konten.
54. **Kolom `video_sha256` dipakai ulang untuk SHA-256 file utama** (`PRIMARY_ASSET`: video → MP4, website/startup →
    `site.zip`). Mengganti nama kolom berarti migrasi besar + perubahan API Phase 8 tanpa manfaat fungsional; nama kolom
    didokumentasikan di sini dan di [DATABASE_DESIGN.md](DATABASE_DESIGN.md).
55. **Bundle situs deterministik** (urutan entri & timestamp tetap, manifest SHA-256 per file + tree hash): build ulang
    dari input sama menghasilkan hash sama, dan satu byte berubah membatalkan approval.
56. **Pratinjau situs lewat path bertanda tangan** (`/sites/{version}/{sig}/{path}`), bukan query string, agar tautan
    relatif di HTML situs tetap jalan; dilayani dengan CSP `sandbox` + iframe `sandbox=""` sehingga HTML situs tidak
    pernah berjalan satu origin dengan dashboard.
57. **Situs statis tanpa framework** (HTML + CSS, tanpa JS pihak ketiga): bisa di-hosting di mana saja (ZIP manual atau
    Netlify), cepat, mudah diaudit tanpa browser. Kode MVP vanilla JS + `node --test` agar tes jalan tanpa `npm install`.
58. **Repository git MVP lokal per versi** (penulis tetap `noreply@aicos.local`, tanpa remote): kode bisa dibuka/di-clone
    Manager; push ke GitHub sengaja tidak otomatis (tindakan eksternal).
59. **Netlify sebagai satu-satunya adapter hosting API di Phase 9**: API deploy ZIP resmi & sederhana, token Personal
    Access Token cukup di `.env` backend; adapter lain bisa ditambah di `integrations/web/hosting/`.
60. **Promosi bergantung pada deploy di level job** (jadwal ulang / blokir / dilepas saat deploy tercatat), bukan
    merangkai approval terpisah: satu keputusan Manager mencakup situs + teks promosi yang sama-sama terikat hash.
61. **Biaya dicatat per panggilan di `cost_records`, Budget Engine memeriksa sebelum pekerjaan berbiaya**: batas
    global/misi/karyawan dicek sebelum langkah dimulai (bukan dipotong di tengah); MOCK & alat lokal selalu lolos
    dan tercatat `is_mock`. Panggilan yang ditolak model tetapi ditagih (refusal) tetap dicatat.
62. **Learnings ditulis ke Brain sebagai catatan `unverified` oleh agent** (`ai-brain-keeper`, `ai-operations-manager`):
    jadwal tidak pernah menulis kebijakan; catatan kebijakan tetap butuh review Manager
    (`BRAIN_REQUIRE_REVIEW_FOR_POLICY_NOTES=true`).
63. **Rapat AI dijalankan di worker sebagai job tersendiri** dengan batas ronde/peserta, cek Kill Switch & Budget
    sebelum setiap giliran; USUL/KEPUTUSAN berisiko dari notulen menjadi `action_request` (Approval Center), bukan
    dieksekusi langsung.
64. **Daily Standup disusun dari data runtime, tanpa LLM**: gratis, deterministik, tidak mengarang progres.
65. **Office Editor menyimpan susunan logis (ruang + meja + avatar dari allowlist), bukan koordinat bebas**: tata
    letak tetap dihitung frontend, validasi ketat di backend, versi optimistik mencegah tumpang tindih simpan.
66. **Replay = event yang sudah tersimpan di database** (≤ 7 hari), diputar ulang di browser: tidak ada rekaman baru,
    tidak ada data yang dikarang.
67. **Housekeeping di loop asyncio proses API** (temp cleanup, snapshot analitik, Brain Keeper, standup, laporan
    mingguan, backup) dengan status per periode di `system_settings`: satu instance cukup; multi-instance perlu
    Celery beat + kunci terdistribusi.
68. **Backup = `pg_dump` format custom + salinan vault (termasuk `.git`) dalam satu tar.gz + manifest SHA-256**:
    `pg_dump` lokal dipakai bila ada, bila tidak lewat `docker exec` ke container Postgres; password lewat env
    `PGPASSWORD`, tidak di argumen. Rotasi menyimpan N terbaru.
69. **Retensi hanya untuk versi gagal/ditolak/dibatalkan dan hanya dengan konfirmasi Manager**: versi final,
    file yang sedang diproses, dan catatan Brain tidak pernah dihapus otomatis.
70. **Backend dapat menyajikan SPA (`SERVE_FRONTEND`) sehingga dashboard & API satu origin**: cookie refresh
    `SameSite=strict` tetap berlaku di aplikasi desktop tanpa melonggarkan keamanan.
71. **Aplikasi desktop = Tauri 2 sebagai jendela (splash + navigasi ke backend)**, bukan membundel Python/Postgres/
    Redis: installer kecil, backend tetap satu sumber kebenaran; navigasi ke origin lain dibuka di browser sistem.
72. **Provider AI nyata lewat SDK resmi (`anthropic`) dan API native Ollama**, key hanya di `.env` backend. Model tanpa
    harga di tabel ditolak (biaya tidak pernah tercatat 0 diam-diam); error dibagi permanen vs sementara agar
    retry hanya untuk yang bisa pulih. Status `CONFIGURED` tidak menguji key secara otomatis (tidak ada biaya diam-diam).
73. **Gemini lewat SDK resmi `google-genai` (Gemini Developer API), harga dari `GEMINI_PRICES` di `.env`**: halaman harga
    resmi tidak bisa diverifikasi dari lingkungan pengembangan dan harga berubah-ubah, jadi tidak ada angka bawaan di kode;
    model tanpa harga ditolak. 429/5xx/timeout = sementara (retry), 401/403/404/400 = permanen; jawaban yang diblokir
    filter keamanan = gagal permanen tetapi biaya tetap dicatat. Token thinking dihitung sebagai output.
74. **API key provider AI bisa diisi dari Settings, disimpan terenkripsi di database backend**: memudahkan Manager
    tanpa SSH/edit `.env`, tanpa melanggar aturan key hanya di backend — key dienkripsi Fernet (`ENCRYPTION_KEY`), API
    tidak pernah mengembalikannya, hanya Manager yang boleh mengubah/menguji. Nilai Settings mengalahkan `.env`.
    Tombol test memakai endpoint daftar model (gratis, tanpa token) sehingga menguji key tanpa biaya diam-diam.
