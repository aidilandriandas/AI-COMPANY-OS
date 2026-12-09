#!/usr/bin/env bash
# Menjalankan infrastruktur, backend, worker Celery, dan frontend sekaligus. Ctrl+C menghentikan semuanya.
source "$(dirname "$0")/_common.sh"
require_docker
docker compose up -d --wait
uv run alembic upgrade head

pids=()
cleanup() {
  info "Menghentikan backend, worker & frontend..."
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

scripts/linux/start-backend.sh & pids+=($!)
scripts/linux/start-worker.sh & pids+=($!)
scripts/linux/start-frontend.sh & pids+=($!)
info "Dashboard: http://127.0.0.1:5173   API: http://127.0.0.1:8000/api/docs   (Ctrl+C untuk berhenti)"
wait -n "${pids[@]}"
