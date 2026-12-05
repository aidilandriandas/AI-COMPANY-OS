# Menjalankan dashboard di http://127.0.0.1:5173
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..\apps\web")
npm run dev
