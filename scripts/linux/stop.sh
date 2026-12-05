#!/usr/bin/env bash
# Menghentikan container PostgreSQL & Redis (data tetap tersimpan di volume)
source "$(dirname "$0")/_common.sh"
docker compose stop
