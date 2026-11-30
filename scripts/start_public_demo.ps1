# One-command startup & restart script for Sentinel-AI + Cloudflare Tunnel
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

Write-Host "[1/3] Starting Docker Compose services (Postgres + FastAPI)..." -ForegroundColor Cyan
docker compose up -d

Write-Host "[2/3] Waiting for local API healthcheck (http://localhost:8000/api/v1/health)..." -ForegroundColor Cyan
$ready = $false
for ($i = 0; $i -lt 20; $i++) {
    try {
        $health = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health" -TimeoutSec 2
        if ($health.status -eq "online") {
            $ready = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 2
    }
}

if (-not $ready) {
    Write-Error "Sentinel-AI API did not become healthy on port 8000. Check 'docker compose logs api'."
}

$cf = "C:\Program Files (x86)\cloudflared\cloudflared.exe"
if (-not (Test-Path $cf)) {
    $cf = (Get-Command cloudflared -ErrorAction Stop).Source
}

$namedConfig = Join-Path $env:USERPROFILE ".cloudflared\config.yml"
if (Test-Path $namedConfig) {
    Write-Host "[3/3] Starting permanent Cloudflare Named Tunnel 'sentinel-ai' (Ctrl+C to stop)..." -ForegroundColor Green
    & $cf tunnel run sentinel-ai
} else {
    Write-Host "[3/3] Starting Cloudflare Quick Tunnel (Ctrl+C to stop)..." -ForegroundColor Green
    & $cf tunnel --url http://localhost:8000
}
