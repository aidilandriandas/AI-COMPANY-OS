#!/usr/bin/env bash
# Membuat akun Human Manager. Contoh: scripts/linux/create-manager.sh --username budi --email budi@example.com
source "$(dirname "$0")/_common.sh"
exec uv run python -m backend.app.cli create-manager "$@"
