#Requires -Version 7
<#
  Runs the project checks in parallel and prints one line per check. Nothing leaves this machine.
    pwsh scripts/verify-local.ps1          lint, types, tests, repository rules
    pwsh scripts/verify-local.ps1 -Full    also the production build and the end-to-end tests
  Python tests that need PostgreSQL are skipped unless SARAG_TEST_RAG_ADMIN_URL points to a
  throwaway server (docs/16_TESTING_GUIDE.md).
#>
param([switch]$Full)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$logs = Join-Path $root 'reports/verify-local'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$checks = [ordered]@{
    'ruff-check'   = 'uv run --no-sync ruff check .'
    'ruff-format'  = 'uv run --no-sync ruff format --check .'
    'mypy'         = 'uv run --no-sync python -m mypy'
    'fixtures'     = 'uv run --no-sync sarag verify-fixtures'
    'hygiene'      = 'uv run --no-sync python scripts/check_repo_hygiene.py'
    'pytest'       = 'uv run --no-sync python -m pytest -q -p no:cacheprovider'
    'web-types'    = 'npm --prefix web run typecheck'
    'web-tests'    = 'npm --prefix web test'
}
$run = {
    param($name, $command, $root, $logs)
    Set-Location -LiteralPath $root
    $watch = [Diagnostics.Stopwatch]::StartNew()
    Invoke-Expression "$command *> `"$(Join-Path $logs "$name.log")`""
    [pscustomobject]@{ Check = $name; ExitCode = $LASTEXITCODE; Seconds = [int]$watch.Elapsed.TotalSeconds }
}
$results = @($checks.GetEnumerator() | ForEach-Object {
        Start-ThreadJob -ThrottleLimit 4 -ScriptBlock $run -ArgumentList $_.Key, $_.Value, $root, $logs
    } | Receive-Job -Wait -AutoRemoveJob)
if ($Full) {
    # One after the other: the end-to-end tests use the build and fixed ports.
    $results += & $run 'web-build' 'npm --prefix web run build' $root $logs
    $results += & $run 'web-e2e' 'npm --prefix web run test:e2e' $root $logs
}
$results | Format-Table -AutoSize | Out-Host
$tests = Join-Path $logs 'pytest.log'
Write-Host "pytest: $((Get-Content -LiteralPath $tests -Tail 1).Trim())"
$web = Get-Content -LiteralPath (Join-Path $logs 'web-tests.log') | Where-Object { $_ -match '^# (pass|fail|skipped) ' }
Write-Host "web-tests: $(($web -replace '^# ') -join ', ')"
Write-Host "Logs: $logs"
if ($results | Where-Object ExitCode -NE 0) { exit 1 }
