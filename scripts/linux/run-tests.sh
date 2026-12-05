#!/usr/bin/env bash
# Menjalankan seluruh automated tests.
# Butuh: docker compose up -d. Tes E2E butuh backend berjalan + AICOS_E2E_USER/AICOS_E2E_PASSWORD.
source "$(dirname "$0")/_common.sh"

info "Lint backend"
uv run ruff check .
info "Tes backend (unit + integrasi; memakai database tes terpisah)"
uv run pytest
cd apps/web
info "Typecheck & tes frontend"
npm run typecheck
npm test
info "Build frontend"
npm run build
info "Tes E2E"
npm run test:e2e
