#!/usr/bin/env bash
# Dashboard di http://127.0.0.1:5173 (WEB_HOST=0.0.0.0 di .env: bisa dibuka dari komputer lain di LAN)
source "$(dirname "$0")/_common.sh"
cd apps/web
# Dependency frontend berubah setelah git pull → pasang ulang otomatis
if [ ! -f node_modules/.package-lock.json ] || [ package-lock.json -nt node_modules/.package-lock.json ]; then
  info "Dependency frontend berubah, menjalankan npm ci..."
  npm ci
fi
AICOS_WEB_HOST="$(cd ../.. && env_value WEB_HOST 127.0.0.1)"
export AICOS_WEB_HOST
exec npm run dev
