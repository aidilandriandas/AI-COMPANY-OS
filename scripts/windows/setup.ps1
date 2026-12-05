# AI Company OS - setup sekali di Windows (PowerShell)
# Jalankan dari root repository:  powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")

foreach ($cmd in "uv", "node", "npm", "docker", "git") {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        throw "Perintah '$cmd' tidak ditemukan. Lihat docs\WINDOWS_SETUP.md bagian Prasyarat."
    }
}
docker info *> $null
if ($LASTEXITCODE -ne 0) { throw "Docker Desktop belum berjalan. Buka Docker Desktop lalu ulangi." }

Write-Host "Menyiapkan .env dan rahasia..."
uv run --no-project --python 3.12 python scripts\tools\ensure_secrets.py

Write-Host "Menginstal dependency Python (Python 3.12)..."
uv sync --python 3.12

Write-Host "Menginstal dependency frontend..."
Push-Location "apps\web"
npm ci --no-fund --no-audit
Pop-Location

Write-Host "Menjalankan PostgreSQL + Redis (Docker)..."
docker compose up -d --wait

Write-Host "Menjalankan migrasi database..."
uv run alembic upgrade head

Write-Host "Akun Manager..."
uv run python -m backend.app.cli setup-manager

Write-Host "Setup selesai. Lanjutkan dengan scripts\windows\start-backend.ps1 dan scripts\windows\start-frontend.ps1"
