# Registers a Windows Scheduled Task to auto-start Sentinel-AI + Cloudflare Tunnel on login
$ErrorActionPreference = "Stop"

$taskName = "SentinelAI-AutoStart"
$scriptPath = Join-Path $PSScriptRoot "start_public_demo.ps1"

if (-not (Test-Path $scriptPath)) {
    Write-Error "Startup script not found at $scriptPath"
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Minimized -File `"$scriptPath`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Description "Auto-starts Docker Compose and Cloudflare Tunnel for Sentinel-AI" -Force | Out-Null

Write-Host "Registered Windows logon task '$taskName' -> $scriptPath" -ForegroundColor Green
