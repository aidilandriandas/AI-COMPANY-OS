#!/usr/bin/env bash
# Backend FastAPI di http://127.0.0.1:8000 (dokumentasi API: /api/docs)
source "$(dirname "$0")/_common.sh"
exec uv run uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload \
  --reload-dir backend --reload-dir brain_engine --reload-dir integrations --reload-dir ai_engine
