# Settings shared by scripts/gcp/*.ps1. Nothing here names a real account or project: the values
# come from scripts/gcp/config.local.ps1 (git-ignored; copy config.example.ps1) or from the
# environment. Every gcloud call still names the account and the project explicitly.
$local = Join-Path $PSScriptRoot 'config.local.ps1'
if (Test-Path -LiteralPath $local) { . $local }

function Get-SlSetting([string]$Name, [string]$Default = '') {
  $v = [Environment]::GetEnvironmentVariable($Name)
  if (-not $v) { $v = $Default }
  if (-not $v) { throw "$Name is not set: copy scripts/gcp/config.example.ps1 to config.local.ps1 or set it in the environment" }
  $v
}

$script:SlAccount = Get-SlSetting 'SL_GCP_ACCOUNT'
$script:SlProject = Get-SlSetting 'SL_GCP_PROJECT'
$script:SlProjectNumber = Get-SlSetting 'SL_GCP_PROJECT_NUMBER'
$script:SlRegion = Get-SlSetting 'SL_GCP_REGION' 'asia-southeast1'
$script:SlOAuthClientId = Get-SlSetting 'SL_OAUTH_CLIENT_ID'
if ($script:SlProjectNumber -notmatch '^\d+$') { throw 'SL_GCP_PROJECT_NUMBER must be the numeric project number' }

$script:G = @("--account=$script:SlAccount", "--project=$script:SlProject")
$script:Region = "--region=$script:SlRegion"
$script:Sql = "${script:SlProject}:${script:SlRegion}:sl-dev-pg"
$script:WebUrl = "https://scholarlens-web-$script:SlProjectNumber.$script:SlRegion.run.app"
$script:ApiUrl = "https://scholarlens-api-$script:SlProjectNumber.$script:SlRegion.run.app"
$script:Bucket = "gs://$script:SlProject-$script:SlProjectNumber-artifacts"
function SA($name) { "$name@$script:SlProject.iam.gserviceaccount.com" }
