# ScholarLens GCP dev: the DEFAULT (HUST-pending) web and API revisions, reproducibly.
# The configuration is that of the verified baselines scholarlens-web-b66e1d0 and
# scholarlens-api-00001-wdn (same env and secret versions), with the Phase 9 optimisations:
# standalone web image, startup probe every 1 s, web 512 MiB. Every variable and secret is SET
# (not merged), so nothing from a synthetic revision can carry over. Both services stay private.
#
#   . .\scripts\gcp\scholarlens-default.ps1
#   Deploy-DefaultApi -ApiImage <api@sha256:...> -Suffix <s> -Commit <full sha>
#   Deploy-DefaultWeb -WebImage <web@sha256:...> -Suffix <s>      # image built with the hust profile
#   Restore-Default   (scripts/gcp/scholarlens-synthetic.ps1)      # traffic back to the pf-1b62122 pair

$ErrorActionPreference = 'Stop'
# Account, project, region, URLs and the OAuth client ID: scripts/gcp/config.ps1 (config.local.ps1).
. (Join-Path $PSScriptRoot 'config.ps1')
$script:ClientId = $script:SlOAuthClientId

function Invoke-G { param([Parameter(ValueFromRemainingArguments)] $Rest)
  & gcloud @script:G @Rest
  if ($LASTEXITCODE -ne 0) { throw "gcloud failed: $($Rest[0..2] -join ' ')" }
}

function Deploy-DefaultApi { param([Parameter(Mandatory)] $ApiImage, [Parameter(Mandatory)] $Suffix, [Parameter(Mandatory)] $Commit)
  # Health-only API (SARAG_DEMO_ENABLED=false): no Cloud SQL, no secrets, as 00001-wdn.
  Invoke-G run deploy scholarlens-api $script:Region "--image=$ApiImage" '--no-allow-unauthenticated' "--revision-suffix=$Suffix" `
    "--service-account=$(SA 'sl-api-run')" '--clear-cloudsql-instances' `
    '--memory=512Mi' '--cpu=1' '--concurrency=10' '--max-instances=1' '--timeout=60' '--cpu-boost' `
    '--startup-probe=httpGet.path=/health,httpGet.port=8080,periodSeconds=1,timeoutSeconds=1,failureThreshold=60' `
    "--set-env-vars=SARAG_ENV=gcp-dev,SARAG_DEMO_ENABLED=false,SARAG_GIT_COMMIT=$Commit" '--clear-secrets' '--format=none'
  Invoke-G run services update-traffic scholarlens-api $script:Region "--to-revisions=scholarlens-api-$Suffix=100" '--format=none'
}

function Deploy-DefaultWeb { param([Parameter(Mandatory)] $WebImage, [Parameter(Mandatory)] $Suffix)
  $vars = @("NEXTAUTH_URL=$script:WebUrl", 'CHAT_PROVIDER=gemini', 'SARAG_CLIENT_IP_MODE=auto',
            "SARAG_API_URL=$script:ApiUrl", "SARAG_API_IAM_AUDIENCE=$script:ApiUrl",
            'CHAT_GUEST_PER_MINUTE=2', 'CHAT_GUEST_PER_DAY=10', 'CHAT_USER_PER_MINUTE=4', 'CHAT_USER_PER_DAY=20',
            'CHAT_GUEST_GLOBAL_PER_DAY=20', 'CHAT_DAILY_TOKEN_BUDGET=20000', 'CHAT_GLOBAL_INFLIGHT=2',
            'SARAG_SHOW_DIAGNOSTICS=0', "GOOGLE_CLIENT_ID=$script:ClientId")
  Invoke-G run deploy scholarlens-web $script:Region "--image=$WebImage" '--no-allow-unauthenticated' "--revision-suffix=$Suffix" `
    "--service-account=$(SA 'sl-web-run')" "--set-cloudsql-instances=$script:Sql" `
    '--memory=512Mi' '--cpu=1' '--concurrency=20' '--max-instances=2' '--timeout=60' '--cpu-boost' `
    '--startup-probe=httpGet.path=/api/health,httpGet.port=8080,periodSeconds=1,timeoutSeconds=1,failureThreshold=60' `
    "--set-env-vars=^;^$($vars -join ';')" `
    '--set-secrets=NEXTAUTH_SECRET=nextauth-secret:1,SARAG_DATABASE_URL=web-database-url:1,GOOGLE_CLIENT_SECRET=google-client-secret:3' '--format=none'
  Invoke-G run services update-traffic scholarlens-web $script:Region "--to-revisions=scholarlens-web-$Suffix=100" '--format=none'
}
