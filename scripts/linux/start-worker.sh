#!/usr/bin/env bash
# Worker Celery orkestrasi (antrean "aicos-runs"): menjalankan task run AI Employee.
# Tanpa worker, run tetap "Antre" (lihat Production Monitor). Alternatif: ORCHESTRATOR_QUEUE=thread di .env.
source "$(dirname "$0")/_common.sh"
exec uv run celery -A workers.celery_app worker --loglevel=INFO
