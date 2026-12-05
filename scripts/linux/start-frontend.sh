#!/usr/bin/env bash
# Dashboard di http://127.0.0.1:5173
source "$(dirname "$0")/_common.sh"
cd apps/web
exec npm run dev
