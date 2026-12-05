# Membuat akun Human Manager.
# Contoh: powershell -ExecutionPolicy Bypass -File scripts\windows\create-manager.ps1 -Username budi -Email budi@example.com
param(
    [Parameter(Mandatory = $true)][string]$Username,
    [Parameter(Mandatory = $true)][string]$Email,
    [string]$FullName = ""
)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")
uv run python -m backend.app.cli create-manager --username $Username --email $Email --full-name $FullName
