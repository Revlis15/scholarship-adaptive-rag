#Requires -Version 7
<#
  Installs the locked dependencies: Python in .venv, Node packages in web/node_modules.
  It changes nothing outside this folder except the uv and npm download caches.
    pwsh scripts/setup.ps1
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
foreach ($tool in 'uv', 'node', 'npm') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool is not installed. See docs/14_INSTALLATION_AND_SETUP.md."
    }
}
Push-Location -LiteralPath $root
try {
    uv sync --locked --extra gcp
    if ($LASTEXITCODE) { throw 'uv sync failed' }
    npm --prefix web ci
    if ($LASTEXITCODE) { throw 'npm ci failed' }
} finally {
    Pop-Location
}
Write-Host 'Setup finished. Next: pwsh scripts/start-local.ps1'
