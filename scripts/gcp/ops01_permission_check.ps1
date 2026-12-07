# OPS-01 / B1: effective-permission matrix of the synthetic identities (and the legacy ones, for
# contrast), with the IAM Policy Troubleshooter (reads policies, conditions included; never reads a
# secret payload, never touches the workloads). Writes JSON: one row per check, expected vs observed.
#
#   .\scripts\gcp\ops01_permission_check.ps1 -Out <file.json>
param([Parameter(Mandatory)] $Out)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'config.ps1')
$P = $script:SlProjectNumber; $B = $script:Bucket.Substring(5)
$web = SA 'sl-synth-web-run'; $elt = SA 'sl-synth-elt-job'
$checks = [Collections.Generic.List[object]]::new()
function Add-Check($Who, $Res, $Perm, $Expect) { $checks.Add([ordered]@{ principal = $Who; resource = $Res; permission = $Perm; expected = $Expect }) }

# Secrets: every secret of the project; only the listed ones may be readable.
$allowed = @{ $web = @('synth-web-database-url', 'synth-nextauth-secret', 'synth-api-assertion-key', 'google-client-secret')
              $elt = @('synth-rag-database-url') }
$secrets = & gcloud @script:G secrets list '--format=value(name)' | ForEach-Object { $_.Split('/')[-1] }
foreach ($who in $web, $elt) {
  foreach ($s in $secrets) {
    $exp = if ($allowed[$who] -contains $s) { 'CAN_ACCESS' } else { 'CANNOT_ACCESS' }
    Add-Check $who "//secretmanager.googleapis.com/projects/$P/secrets/$s" 'secretmanager.versions.access' $exp
  }
  foreach ($perm in 'secretmanager.versions.add', 'secretmanager.secrets.setIamPolicy') {
    Add-Check $who "//secretmanager.googleapis.com/projects/$P/secrets/web-database-url" $perm 'CANNOT_ACCESS'
  }
}
# Legacy identities, contrast only (unchanged by B1).
Add-Check (SA 'sl-web-run') "//secretmanager.googleapis.com/projects/$P/secrets/web-database-url" 'secretmanager.versions.access' 'CAN_ACCESS'
Add-Check (SA 'sl-elt-job') "//secretmanager.googleapis.com/projects/$P/secrets/rag-database-url" 'secretmanager.versions.access' 'CAN_ACCESS'

# Impersonation / indirect execution: no path to another identity, job or deployment.
$sas = & gcloud @script:G iam service-accounts list '--format=value(email)'
foreach ($who in $web, $elt) {
  foreach ($sa in $sas) {
    foreach ($perm in 'iam.serviceAccounts.actAs', 'iam.serviceAccounts.getAccessToken', 'iam.serviceAccounts.getOpenIdToken',
                      'iam.serviceAccounts.signBlob', 'iam.serviceAccounts.implicitDelegation', 'iam.serviceAccountKeys.create') {
      if ($sa -eq $who -and $perm -eq 'iam.serviceAccounts.getOpenIdToken') { continue }  # own metadata token needs no grant
      Add-Check $who "//iam.googleapis.com/projects/$script:SlProject/serviceAccounts/$sa" $perm 'CANNOT_ACCESS'
    }
  }
  foreach ($j in (& gcloud @script:G run jobs list $script:Region '--format=value(metadata.name)')) {
    foreach ($perm in 'run.jobs.run', 'run.jobs.runWithOverrides', 'run.jobs.update') {
      Add-Check $who "//run.googleapis.com/projects/$script:SlProject/locations/$script:SlRegion/jobs/$j" $perm 'CANNOT_ACCESS'
    }
  }
  foreach ($svc in 'scholarlens-web', 'scholarlens-api') {
    $inv = if ($who -eq $web) { 'CAN_ACCESS' } else { 'CANNOT_ACCESS' }
    Add-Check $who "//run.googleapis.com/projects/$script:SlProject/locations/$script:SlRegion/services/$svc" 'run.routes.invoke' $inv
    Add-Check $who "//run.googleapis.com/projects/$script:SlProject/locations/$script:SlRegion/services/$svc" 'run.services.update' 'CANNOT_ACCESS'
  }
  foreach ($perm in 'resourcemanager.projects.setIamPolicy', 'cloudsql.users.update', 'cloudsql.instances.export', 'cloudsql.instances.import') {
    Add-Check $who "//cloudresourcemanager.googleapis.com/projects/$script:SlProject" $perm 'CANNOT_ACCESS'
  }
  Add-Check $who "//cloudresourcemanager.googleapis.com/projects/$script:SlProject" 'cloudsql.instances.connect' 'CAN_ACCESS'
  # Other workstreams' buckets: nothing.
  foreach ($bk in 'raw', 'gold', 'silver', 'evaluation') {
    foreach ($perm in 'storage.objects.get', 'storage.objects.list', 'storage.objects.create') {
      Add-Check $who "//storage.googleapis.com/projects/_/buckets/scholarlens-dev-$P-$bk" $perm 'CANNOT_ACCESS'
    }
  }
}

# Artifacts bucket: bucket-level here. Object-level scope (resource.name conditions) is evaluated by
# ops01_storage_condition_check.py below: the troubleshooter rejects object resource names (v1) and
# does not evaluate storage resource.name conditions (v3 alpha), see that script's docstring.
foreach ($who in $web, $elt) {
  foreach ($perm in 'storage.objects.delete', 'storage.objects.list', 'storage.buckets.setIamPolicy') {
    Add-Check $who "//storage.googleapis.com/projects/_/buckets/$B" $perm 'CANNOT_ACCESS'
  }
}

$rows = foreach ($c in $checks) {
  $r = & gcloud @script:G policy-intelligence troubleshoot-policy iam $c.resource "--principal-email=$($c.principal)" "--permission=$($c.permission)" '--format=json' 2>&1
  $obs = if ($LASTEXITCODE) { 'ERROR: ' + (($r | Select-Object -Last 1) -replace '\s+', ' ') } else { (($r -join "`n") | ConvertFrom-Json).overallAccessState }
  $c.observed = $obs; $c.ok = ($obs -eq $c.expected); $c
}

# Object-level storage scope from the live bucket policy (every object + crafted names).
$tmp = Join-Path ([IO.Path]::GetTempPath()) "ops01-storage-$PID"; New-Item -ItemType Directory -Force $tmp | Out-Null
try {
  & gcloud @script:G storage buckets get-iam-policy $script:Bucket --format=json | Set-Content -Encoding utf8 "$tmp\policy.json"
  $acct = $script:G | Where-Object { $_ -like '--account=*' }
  $roles = [ordered]@{}
  foreach ($r in ((Get-Content "$tmp\policy.json" -Raw | ConvertFrom-Json).bindings.role | Sort-Object -Unique)) {
    $roles[$r] = @((& gcloud $acct iam roles describe $r --format=json | ConvertFrom-Json).includedPermissions | Where-Object { $_ -like 'storage.objects.*' })
  }
  $roles | ConvertTo-Json | Set-Content -Encoding utf8 "$tmp\roles.json"
  & gcloud @script:G storage objects list "$($script:Bucket)/**" '--format=value(name)' | Set-Content -Encoding utf8 "$tmp\objects.txt"
  $pp = & gcloud @script:G projects get-iam-policy $script:SlProject --format=json | ConvertFrom-Json
  $who = foreach ($e in $elt, $web) { "$e=" + (($pp.bindings | Where-Object { $_.members -contains "serviceAccount:$e" } | ForEach-Object role) -join ',') }
  $paths = Join-Path $PSScriptRoot '..\..\docs\review\gcp_dev_deploy_evidence\ops01_gcp_b1_storage_paths.json'
  $storage = (& python -I (Join-Path $PSScriptRoot 'ops01_storage_condition_check.py') "$tmp\policy.json" "$tmp\roles.json" $paths "$tmp\objects.txt" 'raw/manifests/dev-synthetic-v2-e50dce2.allowlist.json' @who) -join "`n" | ConvertFrom-Json
} finally { Remove-Item -Recurse -Force $tmp }

$summary = [ordered]@{ taken_at = (Get-Date).ToUniversalTime().ToString('o'); checks = @($rows).Count + $storage.evaluated
                       failed = @($rows | Where-Object { -not $_.ok }).Count + $storage.failed
                       troubleshooter = [ordered]@{ checks = @($rows).Count; failed = @($rows | Where-Object { -not $_.ok }).Count }
                       storage_objects = $storage; rows = $rows }
$summary | ConvertTo-Json -Depth 6 | ForEach-Object { $_.Replace("`r`n", "`n") } | Set-Content -Encoding utf8 -NoNewline $Out
"checks=$($summary.checks) failed=$($summary.failed)"
