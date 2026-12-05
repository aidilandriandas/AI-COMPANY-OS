# Brain Design

> Status: **direncanakan**. Spesifikasi lengkap ada di [MASTER_PROMPT.md](MASTER_PROMPT.md) Bagian 5.
> Implementasi dijadwalkan di Phase 3 (Brain Core) dan 10 (Brain Explorer lanjutan). Dokumen ini diperbarui dengan detail implementasi saat fitur dibangun.

## Yang sudah ada (Phase 1)

- `brain_engine/vault/structure.py` membuat vault di `BRAIN_VAULT_PATH` (default `./brain`) saat backend start:
  `00-company`, `01-missions`, `02-agents`, `03-knowledge`, `04-decisions`, `05-learnings`, `06-playbooks`, `07-daily`, `_inbox`,
  plus `00-company/README.md` (frontmatter `locked: true`).
- Inisialisasi idempoten: file yang sudah ada tidak pernah ditimpa.
- Health check Brain: ada/tidak, dapat ditulis, jumlah catatan `.md`, ukuran, folder yang hilang. Folder tersembunyi (`.obsidian`, `.git`) diabaikan.
- Membuka di Obsidian: **Open folder as vault** → pilih folder `brain`.
