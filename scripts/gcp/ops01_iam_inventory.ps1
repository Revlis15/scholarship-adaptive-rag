# OPS-01 / B1: read-only inventory of runtime identities, secret references and IAM (services,
# revisions, jobs, secrets, project, service accounts and their user keys, artifacts bucket). Reads
# policies and names only; never a secret payload.
#
#   .\scripts\gcp\ops01_iam_inventory.ps1 -Out <file.json>
param([Parameter(Mandatory)] $Out)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'config.ps1')
function J { param([Parameter(ValueFromRemainingArguments)] $A) $r = & gcloud @script:G @A '--format=json'; if ($LASTEXITCODE) { throw "gcloud $($A[0..2] -join ' ')" }; ($r -join "`n") | ConvertFrom-Json }
$res = [ordered]@{ taken_at = (Get-Date).ToUniversalTime().ToString('o') }

$revs = @()
foreach ($svc in 'scholarlens-web', 'scholarlens-api') {
  $d = J run services describe $svc $script:Region
  $traffic = @($d.status.traffic | ForEach-Object { "$($_.revisionName)=$($_.percent) tag=$($_.tag)" })
  $res["traffic_$svc"] = $traffic
  $res["invokers_$svc"] = (J run services get-iam-policy $svc $script:Region).bindings
  foreach ($r in (J run revisions list "--service=$svc" $script:Region)) {
    $c = $r.spec.containers[0]
    $revs += [ordered]@{ service = $svc; revision = $r.metadata.name; sa = $r.spec.serviceAccountName
      secrets = @($c.env | Where-Object { $_.valueFrom } | ForEach-Object { "$($_.name)<-$($_.valueFrom.secretKeyRef.name):$($_.valueFrom.secretKeyRef.key)" }) }
  }
}
$res.revisions = $revs

$jobs = @()
foreach ($j in (J run jobs list $script:Region)) {
  $d = J run jobs describe $j.metadata.name $script:Region
  $t = $d.spec.template.spec.template.spec
  $c = $t.containers[0]
  $jobs += [ordered]@{ job = $j.metadata.name; sa = $t.serviceAccountName
    secrets = @($c.env | Where-Object { $_.valueFrom } | ForEach-Object { "$($_.name)<-$($_.valueFrom.secretKeyRef.name):$($_.valueFrom.secretKeyRef.key)" })
    iam = (J run jobs get-iam-policy $j.metadata.name $script:Region).bindings }
}
$res.jobs = $jobs

$secrets = @()
foreach ($s in (J secrets list)) {
  $n = $s.name.Split('/')[-1]
  $secrets += [ordered]@{ secret = $n
    versions = @((J secrets versions list $n) | ForEach-Object { "$($_.name.Split('/')[-1]):$($_.state)" })
    bindings = (J secrets get-iam-policy $n).bindings }
}
$res.secrets = $secrets

$proj = J projects get-iam-policy $script:SlProject
$res.project_bindings_sa = @($proj.bindings | ForEach-Object { $b = $_; $b.members | Where-Object { $_ -match 'serviceAccount:' } | ForEach-Object { "$($b.role) $_" + $(if ($b.condition) { " cond=$($b.condition.title)" } else { '' }) } })

$sas = @()
foreach ($sa in (J iam service-accounts list)) {
  $sas += [ordered]@{ sa = $sa.email; disabled = $sa.disabled
    policy = (J iam service-accounts get-iam-policy $sa.email).bindings
    user_keys = @((J iam service-accounts keys list "--iam-account=$($sa.email)" '--managed-by=user')).Count }
}
$res.service_accounts = $sas
$res.bucket_artifacts = (J storage buckets get-iam-policy $script:Bucket).bindings
$res | ConvertTo-Json -Depth 12 | ForEach-Object { $_.Replace("`r`n", "`n") } | Set-Content -Encoding utf8 -NoNewline $Out
"written $Out"
