#Requires -Version 7
<# Asks the server started by scripts/start-local.ps1 to exit. No other process is touched. #>
$ErrorActionPreference = 'Stop'
$next = Join-Path (Split-Path $PSScriptRoot -Parent) 'web/.next'
if (-not (Test-Path -LiteralPath $next)) { Write-Host 'Nothing to stop.'; return }
New-Item -ItemType File -Force -Path (Join-Path $next 'stop-local') | Out-Null
Write-Host 'Stop requested; the server exits within a second.'
