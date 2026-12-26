#Requires -Version 7
<#
  Runs the web application on this machine: the real pages and server routes, an embedded test
  database, and a stand-in for the answering API that returns one sample answer. No model, cloud
  service, API key or Google account is used. The first run builds the application.
    pwsh scripts/start-local.ps1 [-Port 4402] [-Rebuild]
  Stop with Ctrl+C, or with scripts/stop-local.ps1 from another window.
#>
param([ValidateRange(1024, 65535)][int]$Port = 4402, [switch]$Rebuild)
$ErrorActionPreference = 'Stop'
$web = Join-Path (Split-Path $PSScriptRoot -Parent) 'web'
$stop = Join-Path $web '.next/stop-local'
if (-not (Test-Path -LiteralPath (Join-Path $web 'node_modules'))) { throw 'Run scripts/setup.ps1 first.' }
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
    throw "Port $Port is in use. Choose another one with -Port."
}
$previous = @{ PORT = $env:PORT; STOP = $env:STOP }
Push-Location -LiteralPath $web
try {
    if ($Rebuild -or -not (Test-Path -LiteralPath '.next/BUILD_ID')) {
        npm run build
        if ($LASTEXITCODE) { throw 'The web build failed' }
    }
    if (Test-Path -LiteralPath $stop) { Remove-Item -LiteralPath $stop }
    $env:PORT = $Port
    $env:STOP = $stop
    Write-Host "http://127.0.0.1:$Port   (sample answers only)"
    node tests/local-server.mjs
} finally {
    $env:PORT = $previous.PORT
    $env:STOP = $previous.STOP
    Pop-Location
}
