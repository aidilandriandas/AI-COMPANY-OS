# Menjalankan dashboard di http://127.0.0.1:5173 (WEB_HOST=0.0.0.0 di .env: bisa dibuka dari komputer lain di LAN)
$ErrorActionPreference = "Stop"
$root = Join-Path $PSScriptRoot "..\.."
$webHost = "127.0.0.1"
$envFile = Join-Path $root ".env"
if (Test-Path $envFile) {
    $line = Select-String -Path $envFile -Pattern '^WEB_HOST=(.*)$' | Select-Object -Last 1
    if ($line -and $line.Matches[0].Groups[1].Value.Trim()) { $webHost = $line.Matches[0].Groups[1].Value.Trim().Trim('"') }
}
Set-Location (Join-Path $root "apps\web")
# Dependency frontend berubah setelah git pull -> pasang ulang otomatis
$marker = "node_modules\.package-lock.json"
if (-not (Test-Path $marker) -or (Get-Item "package-lock.json").LastWriteTime -gt (Get-Item $marker).LastWriteTime) {
    Write-Host "Dependency frontend berubah, menjalankan npm ci..."
    npm ci
}
$env:AICOS_WEB_HOST = $webHost
npm run dev
