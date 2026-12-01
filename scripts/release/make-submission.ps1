# Builds a ScholarLens Submission Candidate: a clean source tree from ONE accepted Git commit.
#   .\scripts\release\make-submission.ps1 -Commit <sha> -Out <empty folder>
# - Source comes from `git archive <commit>`: only tracked files of that commit, so no untracked
#   files, local secrets (.env, client JSON, scripts/gcp/config.local.ps1), dependencies, build
#   output or caches can enter.
# - Removed: docs/review (internal reports and evidence; they stay in the repository).
# - HUST snapshot: NOT distributed by default, because its publication manifest is still
#   PENDING_OWNER_PUBLICATION_APPROVAL. The candidate is switched to the synthetic fixture profile
#   with the project's own scripts/select-content-profile.mjs (dev-synthetic): it removes
#   web/content/hust_r3 and the HUST publication manifest and points lib/r3/content.ts at
#   content/dev_synthetic. That profile is refused in a deploy build (content-profile.mjs), so the
#   publication gate is not bypassed. -IncludeHustSnapshot keeps the snapshot only when the
#   project's own deploy-mode publication gate (web/scripts/check-r3-metadata.mjs with a deploy
#   signal, run on the candidate's bytes: the publication manifest must be OWNER_APPROVED for
#   exactly this snapshot digest, and the R3 admission gate must pass); otherwise the build stops
#   (RLS-01). The switch alone never decides.
# - Personal and machine data are replaced in text files: Gmail addresses -> owner@example.com,
#   the GCP project number -> 000000000000, local workspace and home paths -> <workspace>/<home>.
#   Any residue fails the build. The GCP scripts read account and project from
#   scripts/gcp/config.local.ps1 (see config.example.ps1), so none is hard-coded.
# - Added: SUBMISSION_NOTES.md, RELEASE.json (commit, tree, date, counts, transformations) and
#   SHA256SUMS.txt over every file.
# - Refuses a non-empty -Out, an unknown commit, secret-like files or credential patterns, and a
#   candidate with fewer than 50 files.
# - RLS-01: scripts/release/check_package.py then checks every file against a positive inventory
#   (expected binaries only, no evaluation/corpus/RAW/review paths, no internal paths, PII or
#   credentials, lockfiles resolved from the public registries only) and writes INVENTORY.json
#   (path, size, SHA-256, kind; no timestamp), which SHA256SUMS.txt covers.
# Not the final thesis submission: dataset, corpus integration and research are not finished.
param(
  [Parameter(Mandatory)] [string]$Commit,
  [Parameter(Mandatory)] [string]$Out,
  [string]$Repo = (Resolve-Path "$PSScriptRoot\..\..").Path,
  [switch]$IncludeHustSnapshot
)
$ErrorActionPreference = 'Stop'
$sha = (git -C $Repo rev-parse --verify "$Commit^{commit}").Trim()
if ($LASTEXITCODE -ne 0 -or -not $sha) { throw "unknown commit $Commit" }
if ((Test-Path -LiteralPath $Out) -and (Get-ChildItem -LiteralPath $Out -Force | Select-Object -First 1)) { throw "$Out is not empty" }
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$root = (Resolve-Path -LiteralPath $Out).Path

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("sl-submission-" + $sha.Substring(0, 12) + ".tar")
git -C $Repo archive --format=tar -o $tmp $sha
if ($LASTEXITCODE -ne 0) { throw "git archive failed" }
# Extract from inside -Out: Windows tar cannot take a non-ASCII path in -C.
Push-Location -LiteralPath $root
try { tar -x -f $tmp; if ($LASTEXITCODE -ne 0) { throw "tar failed ($LASTEXITCODE)" } } finally { Pop-Location }
Remove-Item -LiteralPath $tmp -Force
$transforms = [System.Collections.Generic.List[string]]::new()

# Internal reports and acceptance evidence are not part of the submitted source tree.
$review = Join-Path $root 'docs\review'
if (Test-Path -LiteralPath $review) { Remove-Item -LiteralPath $review -Recurse -Force; $transforms.Add('removed docs/review') }

# The HUST snapshot stays out unless the owner decides otherwise (publication still pending).
$contentProfile = 'hust'
$py = Join-Path $Repo '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $py)) { $py = (Get-Command python -ErrorAction Stop).Source }
if ($IncludeHustSnapshot) {
  # RLS-01: only with the owner's publication decision for exactly these snapshot bytes. CONTEXT is
  # a deploy signal (web/scripts/deploy-gate.mjs), so the check requires OWNER_APPROVED.
  $savedContext = $env:CONTEXT
  $env:CONTEXT = 'submission'
  Push-Location -LiteralPath (Join-Path $root 'web')
  try { node scripts/check-r3-metadata.mjs | Out-Null; $gate = $LASTEXITCODE } finally { Pop-Location; $env:CONTEXT = $savedContext }
  if ($gate -ne 0) { throw "the HUST snapshot has no OWNER_APPROVED publication for its digest; -IncludeHustSnapshot refused" }
  $transforms.Add('HUST snapshot kept: owner publication gate passed for its digest')
}
if (-not $IncludeHustSnapshot) {
  Push-Location -LiteralPath (Join-Path $root 'web')
  try { node scripts/select-content-profile.mjs dev-synthetic | Out-Null; if ($LASTEXITCODE -ne 0) { throw "select-content-profile failed" } } finally { Pop-Location }
  foreach ($gone in 'web\content\hust_r3', 'web\publication\PUBLICATION_MANIFEST.json') {
    if (Test-Path -LiteralPath (Join-Path $root $gone)) { throw "$gone is still in the candidate" }
  }
  $contentProfile = 'dev-synthetic'
  $transforms.Add('HUST snapshot and its PENDING publication manifest removed; content profile dev-synthetic (select-content-profile.mjs)')
}

# Personal and machine-specific data in text files.
$text = '\.(md|txt|ps1|psm1|sh|py|mjs|js|ts|tsx|json|toml|ya?ml|sql|css|example|cfg|ini)$|^(Dockerfile|\.gitignore|\.dockerignore|\.env\.example)$'
# No literal identifier is written here: the project number is the 12-digit run inside the Cloud
# Run host names, the bucket name and the OAuth client ID; the workspace is any folder under VSC.
$rules = @(
  @('[A-Za-z0-9._%+-]+@gmail\.com', 'owner@example.com'),
  # F-06: the real GCP project ID is not needed to rebuild (config.local.ps1 supplies it to deploy).
  @('\bscholarlens-d[e]v\b', 'your-gcp-project'),
  @('(?<=scholarlens-(web|api)-)(?!0{12})\d{12}(?=\.)', '000000000000'),
  @('(?<=-)(?!0{12})\d{12}(?=-artifacts)', '000000000000'),
  @('\b(?!0{12})\d{12}(?=-[0-9a-z]{20,}\.apps\.googleusercontent\.com)', '000000000000'),
  @('[A-Za-z]:[\\/]+VSC[\\/]+[^\\/\r\n"''`|<>]+', '<workspace>'),
  @('/[a-z]/VSC/[^/\r\n"''`|<>]+', '<workspace>'),
  @('[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s"'']+', '<home>'),
  @('/[c]/Users/[^/\s"'']+', '<home>')
)
$utf8 = [Text.UTF8Encoding]::new($false)
$changed = 0
foreach ($f in Get-ChildItem -LiteralPath $root -Recurse -Force -File | Where-Object { $_.Name -match $text -and $_.Length -lt 5MB }) {
  $raw = [IO.File]::ReadAllBytes($f.FullName)
  $bom = $raw.Length -ge 3 -and $raw[0] -eq 0xEF -and $raw[1] -eq 0xBB -and $raw[2] -eq 0xBF
  $s = [IO.File]::ReadAllText($f.FullName, $utf8)
  $n = $s
  foreach ($r in $rules) { $n = [regex]::Replace($n, $r[0], $r[1]) }
  if ($n -ne $s) {
    [IO.File]::WriteAllText($f.FullName, $n, [Text.UTF8Encoding]::new($bom))
    $changed++
  }
}
$transforms.Add("personal/machine data replaced in $changed text file(s): Gmail addresses, GCP project ID and number, local paths")
$residue = Get-ChildItem -LiteralPath $root -Recurse -Force -File | Where-Object { $_.Length -lt 5MB } |
  Select-String -Pattern ($rules | ForEach-Object { $_[0] }) -List
if ($residue) { throw "personal or machine data left in: $($residue.Path -join ', ')" }

# G-01: every e-mail address, any domain, must be a declared fixture. F-06: so must every public
# IPv4 address (Cloud SQL and other real hosts). Only file names and counts are reported.
$emailRe = '(?<![\w.%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}'
$emailDomainsOk = '(?i)@(([a-z0-9-]+\.)*(example\.(com|org|net|edu)|example|invalid|test|localhost)|bff\.internal)$'
$emailFixtures = @('someone@hust.edu.vn', 'pw@scholarlens.netlify.app', 'tester@example.com.evil', 'pw@api.openai.com', 'p@api.openai.com')  # test inputs (web/tests, tests: credentials-in-URL egress cases)
$ipRe = '(?<![\w.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\w.])'
$ipOk = '^(127\.|10\.|0\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|169\.254\.|192\.0\.2\.|198\.51\.100\.|203\.0\.113\.|255\.)'
$ipFixtures = @('1.2.3.4', '5.6.7.8', '6.6.6.6', '7.7.7.7', '35.191.0.1')  # client-IP parsing tests (web/tests)
$versionFiles = '(^|[\\/])(.*requirements.*\.txt|.*\.lock|package-lock\.json)$'
$badEmail = @{}; $badIp = @{}
foreach ($f in Get-ChildItem -LiteralPath $root -Recurse -Force -File | Where-Object { $_.Length -lt 5MB }) {
  $s = [IO.File]::ReadAllText($f.FullName, $utf8)
  if ($s.Contains([char]0) -or $s.Contains([char]0xFFFD)) { continue }  # binary (fonts, images, PDF streams): not UTF-8 text
  foreach ($m in [regex]::Matches($s, $emailRe)) {
    if ($m.Value -notmatch $emailDomainsOk -and $emailFixtures -notcontains $m.Value.ToLowerInvariant()) { $badEmail[$f.FullName] = 1 + [int]$badEmail[$f.FullName] }
  }
  if ($f.FullName -notmatch $versionFiles) {
    foreach ($m in [regex]::Matches($s, $ipRe)) {
      if ($m.Value -notmatch $ipOk -and $ipFixtures -notcontains $m.Value) { $badIp[$f.FullName] = 1 + [int]$badIp[$f.FullName] }
    }
  }
}
if ($badEmail.Count) { throw "undeclared e-mail addresses in: $(($badEmail.GetEnumerator() | ForEach-Object { "$($_.Key) ($($_.Value))" }) -join ', ')" }
if ($badIp.Count) { throw "public IPv4 addresses in: $(($badIp.GetEnumerator() | ForEach-Object { "$($_.Key) ($($_.Value))" }) -join ', ')" }
$transforms.Add('every e-mail address and public IPv4 address checked against the declared fixtures')
# The operator's own values, if this machine has them, must not appear anywhere either.
$cfg = Join-Path $Repo 'scripts\gcp\config.local.ps1'
if (Test-Path -LiteralPath $cfg) {
  . $cfg
  $known = @($env:SL_GCP_ACCOUNT, $env:SL_GCP_PROJECT_NUMBER, $env:SL_OAUTH_CLIENT_ID) | Where-Object { $_ } | ForEach-Object { [regex]::Escape($_) }
  if ($known) {
    $hit = Get-ChildItem -LiteralPath $root -Recurse -Force -File | Where-Object { $_.Length -lt 5MB } | Select-String -Pattern $known -List
    if ($hit) { throw "operator account, project number or client ID left in: $($hit.Path -join ', ')" }
  }
}

# Fail closed on anything that looks like a secret.
$secret = Get-ChildItem -LiteralPath $root -Recurse -Force -File | Where-Object {
  $_.Name -match '^\.env($|\.)' -and $_.Name -ne '.env.example' -or $_.Name -match '^client_secret.*\.json$' -or
  $_.Name -eq 'config.local.ps1' -or $_.Name -match 'apikey' -or $_.Extension -in '.pem', '.key', '.p12', '.pfx'
}
if ($secret) { throw "secret-like files in the candidate: $($secret.FullName -join ', ')" }
$leaks = Get-ChildItem -LiteralPath $root -Recurse -Force -File | Where-Object { $_.Length -lt 2MB } |
  Select-String -Pattern 'AIza[0-9A-Za-z_-]{30,}|GOCSPX-[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9]{32,}|ya29\.[0-9A-Za-z_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY|\d{6,}-[0-9a-z]{20,}\.apps\.googleusercontent\.com' -List
if ($leaks) { throw "credential patterns found: $($leaks.Path -join ', ')" }

$profileText = if ($contentProfile -eq 'dev-synthetic') {
  "Snapshot metadata HUST **không** có trong gói vì manifest công bố vẫn ở trạng thái ``PENDING_OWNER_PUBLICATION_APPROVAL``. " +
  "Gói dùng bộ dữ liệu thử nghiệm hư cấu ``web/content/dev_synthetic`` (DEV-SYNTHETIC-1). Hồ sơ này bị từ chối trong mọi bản build triển khai " +
  "(``web/scripts/content-profile.mjs``), nên publication gate không bị vượt qua.`n`n" +
  "- Build web: ``cd web; npm ci; `$env:SARAG_CONTENT_PROFILE='dev-synthetic'; npm run build`` (bash: ``SARAG_CONTENT_PROFILE=dev-synthetic npm run build``).`n" +
  "- Test web không cần snapshot HUST: ``npm run test:fixture``. ``npm test`` và ``npm run test:e2e`` kiểm snapshot HUST, chỉ chạy được khi có snapshot đã được duyệt."
} else { 'Gói giữ snapshot metadata HUST theo quyết định của owner.' }
$notes = @(
  '# ScholarLens · Submission Candidate', '',
  "Sinh từ commit ``$sha`` bằng ``scripts/release/make-submission.ps1``. Đây là bản ứng viên, chưa phải bản nộp đồ án cuối cùng.", '',
  '## Biến đổi khi đóng gói', '',
  ($transforms | ForEach-Object { "- $_" }), '',
  "## Hồ sơ nội dung: ``$contentProfile``", '', $profileText, '',
  '## Vận hành GCP', '',
  '`scripts/gcp/*.ps1` đọc tài khoản, project và OAuth client ID từ `scripts/gcp/config.local.ps1` (xem `config.example.ps1`) hoặc biến môi trường. Tài liệu dùng placeholder `owner@example.com` và số project `000000000000`.'
) | ForEach-Object { $_ }
Set-Content -LiteralPath (Join-Path $root 'SUBMISSION_NOTES.md') -Value $notes -Encoding utf8

# RLS-01: positive inventory and content gate over the final tree (INVENTORY.json is deterministic).
$gateArgs = @((Join-Path $Repo 'scripts\release\check_package.py'), $root, '--out', (Join-Path $root 'INVENTORY.json'))
if ($IncludeHustSnapshot) { $gateArgs += '--allow-hust' }
& $py @gateArgs
if ($LASTEXITCODE -ne 0) { throw "package gate refused the candidate (see PACKAGE GATE FAIL lines)" }

$files = Get-ChildItem -LiteralPath $root -Recurse -Force -File | Sort-Object FullName
if ($files.Count -lt 50) { throw "the candidate has only $($files.Count) files" }
$sums = foreach ($f in $files) {
  $rel = $f.FullName.Substring($root.Length + 1).Replace('\', '/')
  "$((Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower())  $rel"
}
$release = [ordered]@{
  name = 'ScholarLens Submission Candidate'
  status = 'CANDIDATE (not the final thesis submission)'
  commit = $sha
  tree = (git -C $Repo rev-parse "$sha^{tree}").Trim()
  commitDate = (git -C $Repo show -s --format=%cI $sha).Trim()
  generated = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
  contentProfile = $contentProfile
  files = $files.Count
  bytes = ($files | Measure-Object Length -Sum).Sum
  transformations = $transforms
  excluded = @('docs/review (internal reports and evidence)', 'untracked and ignored files', 'Git history')
  inventory = 'INVENTORY.json (scripts/release/check_package.py)'
}
$release | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $root 'RELEASE.json') -Encoding utf8
$sums | Set-Content -LiteralPath (Join-Path $root 'SHA256SUMS.txt') -Encoding utf8
Write-Output "candidate: $root  commit: $sha  profile: $contentProfile  files: $($files.Count)"
