# Menjalankan backend FastAPI di http://127.0.0.1:8000 (dokumentasi API: /api/docs)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")
uv run uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend --reload-dir brain_engine --reload-dir integrations --reload-dir ai_engine
