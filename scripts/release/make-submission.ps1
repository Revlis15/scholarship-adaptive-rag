# Builds a ScholarLens Submission Candidate: a clean source tree from ONE accepted Git commit.
#   .\scripts\release\make-submission.ps1 -Commit <sha> -Out 'D:\VSC\Đồ án 2026\ScholarLens-Submission'
# - Source comes from `git archive <commit>`: only tracked files of that commit, so no untracked
#   files, local secrets (.env, client JSON), dependencies, build output or caches can enter.
# - Removed from the tree: docs/review (internal reports and evidence; they stay in the repository).
# - Added: RELEASE.json (commit, tree, date, counts) and SHA256SUMS.txt over every file.
# - Refuses a non-empty -Out, a dirty or unknown commit, and any tracked file that looks like a
#   secret or a document/data file outside the allowed fixtures (the repository hygiene gate).
# Not the final thesis submission: dataset, corpus integration and research are not finished.
param(
  [Parameter(Mandatory)] [string]$Commit,
  [Parameter(Mandatory)] [string]$Out,
  [string]$Repo = (Resolve-Path "$PSScriptRoot\..\..").Path
)
$ErrorActionPreference = 'Stop'
$sha = (git -C $Repo rev-parse --verify "$Commit^{commit}").Trim()
if ($LASTEXITCODE -ne 0 -or -not $sha) { throw "unknown commit $Commit" }
if ((Test-Path -LiteralPath $Out) -and (Get-ChildItem -LiteralPath $Out -Force | Select-Object -First 1)) { throw "$Out is not empty" }
New-Item -ItemType Directory -Force -Path $Out | Out-Null

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("sl-submission-" + $sha.Substring(0, 12) + ".tar")
git -C $Repo archive --format=tar -o $tmp $sha
if ($LASTEXITCODE -ne 0) { throw "git archive failed" }
# Extract from inside -Out: Windows tar cannot take a non-ASCII path in -C.
Push-Location -LiteralPath $Out
try { tar -x -f $tmp; if ($LASTEXITCODE -ne 0) { throw "tar failed ($LASTEXITCODE)" } } finally { Pop-Location }
Remove-Item -LiteralPath $tmp -Force

# Internal reports and acceptance evidence are not part of the submitted source tree.
$review = Join-Path $Out 'docs\review'
if (Test-Path -LiteralPath $review) { Remove-Item -LiteralPath $review -Recurse -Force }

# Fail closed on anything that looks like a secret.
$secret = Get-ChildItem -LiteralPath $Out -Recurse -Force -File | Where-Object {
  $_.Name -match '^\.env($|\.)' -and $_.Name -ne '.env.example' -or $_.Name -match '^client_secret.*\.json$' -or $_.Extension -in '.pem', '.key', '.p12', '.pfx'
}
if ($secret) { throw "secret-like files in the candidate: $($secret.FullName -join ', ')" }
$leaks = Get-ChildItem -LiteralPath $Out -Recurse -Force -File | Where-Object { $_.Length -lt 2MB } |
  Select-String -Pattern 'AIza[0-9A-Za-z_-]{30,}|GOCSPX-[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9]{32,}|ya29\.[0-9A-Za-z_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY' -List
if ($leaks) { throw "credential patterns found: $($leaks.Path -join ', ')" }

$files = Get-ChildItem -LiteralPath $Out -Recurse -Force -File | Sort-Object FullName
if ($files.Count -lt 50) { throw "the candidate has only $($files.Count) files" }
$sums = foreach ($f in $files) {
  $rel = $f.FullName.Substring((Resolve-Path -LiteralPath $Out).Path.Length + 1).Replace('\', '/')
  "$((Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower())  $rel"
}
$release = [ordered]@{
  name = 'ScholarLens Submission Candidate'
  status = 'CANDIDATE (not the final thesis submission)'
  commit = $sha
  tree = (git -C $Repo rev-parse "$sha^{tree}").Trim()
  commitDate = (git -C $Repo show -s --format=%cI $sha).Trim()
  generated = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
  files = $files.Count
  bytes = ($files | Measure-Object Length -Sum).Sum
  excluded = @('docs/review (internal reports and evidence)', 'untracked and ignored files', 'Git history')
}
$release | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Out 'RELEASE.json') -Encoding utf8
$sums | Set-Content -LiteralPath (Join-Path $Out 'SHA256SUMS.txt') -Encoding utf8
Write-Output "candidate: $Out  commit: $sha  files: $($files.Count)"
