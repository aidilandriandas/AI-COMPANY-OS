# Menjalankan PostgreSQL + Redis lewat Docker Desktop
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")
docker compose up -d --wait
docker compose ps
