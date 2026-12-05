# Policy & Autonomy

> Status: **direncanakan**. Spesifikasi lengkap ada di [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 6.
> Implementasi dijadwalkan di Phase 4 (Policy Engine dasar, Kill Switch) dan 8 (Approval & Publishing). Dokumen ini diperbarui dengan detail implementasi saat fitur dibangun.

## Yang sudah ada (Phase 1)

- `REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD=true` dan `ALLOW_UNAPPROVED_PUBLISH=false` terkunci: nilai lain membuat backend menolak start.
- `PUBLISHING_ENABLED=false`, `KILL_SWITCH=false`, `AUTONOMY_DEFAULT_MODE=supervised` sebagai default, ditampilkan di dashboard.
