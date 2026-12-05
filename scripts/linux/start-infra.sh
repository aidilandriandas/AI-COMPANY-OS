#!/usr/bin/env bash
# Menjalankan PostgreSQL + Redis lewat Docker
source "$(dirname "$0")/_common.sh"
require_docker
docker compose up -d --wait
docker compose ps
