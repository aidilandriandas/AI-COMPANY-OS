# Menjalankan seluruh automated tests. Butuh: docker compose up -d dan backend berjalan (untuk E2E).
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")

Write-Host "== Lint backend =="
uv run ruff check .
Write-Host "== Tes backend (unit + integrasi) =="
uv run pytest

Push-Location "apps\web"
Write-Host "== Typecheck & tes frontend =="
npm run typecheck
npm test
Write-Host "== Build frontend =="
npm run build
Write-Host "== Tes E2E (butuh backend berjalan + AICOS_E2E_USER / AICOS_E2E_PASSWORD) =="
npm run test:e2e
Pop-Location
