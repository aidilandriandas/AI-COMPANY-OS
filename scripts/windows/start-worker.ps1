# Worker Celery orkestrasi (antrean "aicos-runs"): menjalankan task run AI Employee.
# Windows wajib memakai --pool=solo (prefork Celery tidak didukung di Windows).
# Tanpa worker, run tetap "Antre". Alternatif tanpa worker: ORCHESTRATOR_QUEUE=thread di .env.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")
uv run celery -A workers.celery_app worker --loglevel=INFO --pool=solo
