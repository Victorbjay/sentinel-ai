# One-command / auto-login startup script for Sentinel-AI + Cloudflare Tunnel
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

Write-Host "[1/4] Checking Docker Desktop..." -ForegroundColor Cyan
$dockerExe = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
$dockerReady = $false

try {
    docker info *> $null
    if ($LASTEXITCODE -eq 0) { $dockerReady = $true }
} catch {}

if (-not $dockerReady) {
    if (Test-Path $dockerExe) {
        Write-Host "Starting Docker Desktop..." -ForegroundColor Yellow
        Start-Process $dockerExe
    }
    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Seconds 2
        try {
            docker info *> $null
            if ($LASTEXITCODE -eq 0) {
                $dockerReady = $true
                break
            }
        } catch {}
    }
}

if (-not $dockerReady) {
    Write-Error "Docker Desktop did not become ready in time."
}

Write-Host "[2/4] Starting Docker Compose services (Postgres + FastAPI)..." -ForegroundColor Cyan
docker compose up -d

Write-Host "[3/4] Waiting for local API healthcheck (http://localhost:8000/api/v1/health)..." -ForegroundColor Cyan
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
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

$cf = Join-Path ${env:ProgramFiles(x86)} "cloudflared\cloudflared.exe"
if (-not (Test-Path $cf)) {
    $cf = (Get-Command cloudflared -ErrorAction Stop).Source
}

# Avoid duplicate cloudflared processes
Get-Process -Name "cloudflared" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

$namedConfig = Join-Path $env:USERPROFILE ".cloudflared\config.yml"
if (Test-Path $namedConfig) {
    Write-Host "[4/4] Starting permanent Cloudflare Named Tunnel 'sentinel-ai'..." -ForegroundColor Green
    & $cf tunnel run sentinel-ai
} else {
    Write-Host "[4/4] Starting Cloudflare Quick Tunnel..." -ForegroundColor Green
    & $cf tunnel --url http://localhost:8000
}
