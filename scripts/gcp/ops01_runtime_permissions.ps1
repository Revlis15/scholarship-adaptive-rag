# OPS-01 / B1: runtime permission self-test of the synthetic web identity, from inside the job
# scholarlens-synth-functional (runs as sl-synth-web-run): testIamPermissions on every secret,
# service account, job and bucket of the project, and on every object of the artifacts bucket.
# Returns permission names only: no secret payload, no object content. No chat, no budget.
#
#   .\scripts\gcp\ops01_runtime_permissions.ps1 -Out <file.json>
param([Parameter(Mandatory)] $Out)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scholarlens-synthetic.ps1')
$q = { param($x) "'" + $x + "'" }
$secrets = & gcloud @script:G secrets list '--format=value(name)' | ForEach-Object { & $q $_.Split('/')[-1] }
$sas = & gcloud @script:G iam service-accounts list '--format=value(email)' | ForEach-Object { & $q $_ }
$jobs = & gcloud @script:G run jobs list $script:Region '--format=value(metadata.name)' | ForEach-Object { & $q $_ }
$buckets = & gcloud @script:G storage buckets list '--format=value(name)' | ForEach-Object { & $q $_ }
$B = $script:Bucket.Substring(5)
$objects = @(& gcloud @script:G storage objects list "$($script:Bucket)/**" '--format=value(name)') + @('raw/manifests/forged.allowlist.json')
$objs = $objects | ForEach-Object { "['$B','$_']" }
$pre = "const PROJECT='$script:SlProject',REGION='$script:SlRegion',SECRETS=[$($secrets -join ',')],SAS=[$($sas -join ',')]," +
       "JOBS=[$($jobs -join ',')],BUCKETS=[$($buckets -join ',')],OBJECTS=[$($objs -join ',')];`n"
$js = $pre + [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'ops01_runtime_permissions.js'))
$b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($js))
$exec = Invoke-Job scholarlens-synth-functional @("--args=^~^-e~eval(Buffer.from('$b64','base64').toString())")
"execution: $exec"
$filter = "resource.type=`"cloud_run_job`" AND labels.`"run.googleapis.com/execution_name`"=`"$exec`" AND jsonPayload.message=`"ops01 runtime permissions`""
for ($i = 0; $i -lt 12; $i++) {
  Start-Sleep 10
  $r = & gcloud @script:G logging read $filter '--limit=1' '--format=json(jsonPayload)'
  if (($r -join '').Trim() -notin '', '[]') { break }
}
(($r -join "`n").Replace("`r`n", "`n")) | Set-Content -Encoding utf8 -NoNewline $Out
$p = (($r -join "`n") | ConvertFrom-Json)[0].jsonPayload
"identity=$($p.identity) severity=$($p.severity)"
"secrets with versions.access: " + (($p.secrets.PSObject.Properties | Where-Object { $_.Value.granted -contains 'secretmanager.versions.access' } | ForEach-Object Name) -join ', ')
"other grants: " + (@(foreach ($k in 'service_accounts', 'jobs', 'buckets', 'objects') { $p.$k.PSObject.Properties | Where-Object { $_.Value.granted.Count } | ForEach-Object { "$k/$($_.Name)=$($_.Value.granted -join '+')" } }) -join '; ')
"http statuses (objects): " + (($p.objects.PSObject.Properties.Value.http | Group-Object | ForEach-Object { "$($_.Name)x$($_.Count)" }) -join ' ')
