#!/usr/bin/env bash
# Setup sekali di Linux: dependency, .env + rahasia, PostgreSQL + Redis, migrasi, akun Manager pertama.
source "$(dirname "$0")/_common.sh"

require_cmd uv "Instal: curl -LsSf https://astral.sh/uv/install.sh | sh"
require_cmd node "Instal Node.js 22 LTS."
require_cmd npm "Instal Node.js 22 LTS (npm ikut terpasang)."
require_cmd git "Instal git (dipakai untuk riwayat versi Brain): sudo apt install git"
require_docker

node_major="$(node -p 'process.versions.node.split(".")[0]')"
[ "$node_major" -ge 20 ] || fail "Node.js minimal versi 20 (terpasang: $(node -v))."

info "Menyiapkan .env dan rahasia"
python3 scripts/tools/ensure_secrets.py 2>/dev/null || uv run --no-project python scripts/tools/ensure_secrets.py

info "Menginstal dependency Python (Python 3.12 diunduh otomatis bila perlu)"
uv sync --python 3.12

info "Menginstal dependency frontend"
(cd apps/web && npm ci --no-fund --no-audit)

info "Menjalankan PostgreSQL + Redis (Docker)"
docker compose up -d --wait

info "Menjalankan migrasi database"
uv run alembic upgrade head

info "Akun Manager (otomatis bila belum ada)"
uv run python -m backend.app.cli setup-manager

info "Setup selesai. Jalankan aplikasi: make dev   (atau scripts/linux/dev.sh)"
