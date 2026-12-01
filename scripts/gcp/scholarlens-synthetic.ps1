# ScholarLens synthetic environment on GCP dev: the reference deploy / test / rollback script
# (Phase 9; supersedes docs/review/gcp_dev_deploy_evidence/phase7_gcp.ps1, kept as the Phase 7
# record). PowerShell, not Git Bash (Git Bash rewrites "/app/..." arguments into Windows paths).
#
#   . .\scripts\gcp\scholarlens-synthetic.ps1
#   Set-SynthJobs   -WebImage <web@sha256:...> -ApiImage <api@sha256:...>
#   Invoke-SynthDbSetup                       # once per new database: migrations + runtime roles
#   Publish-SynthRaw ; Invoke-SynthElt        # synthetic RAW -> index dev-synthetic-phase7
#   Deploy-SynthApi -ApiImage <...> -Suffix <s>                       # private, Postgres RAG
#   Deploy-SynthWeb -WebImage <...> -Suffix <s> [-ChatProvider rag]   # main URL, private
#   Invoke-SynthFunctional [-Rag] [-Budget]   # Cloud Run Job harness (Budget last: closes chat for the UTC day)
#   Restore-Baseline                          # web -> scholarlens-web-b66e1d0, API -> 00001-wdn, private
#
# Secrets are referenced by name only (docs/review/gcp_dev_deploy_evidence/phase7_make_secrets.py
# created them); no value appears here. Every gcloud call names the account and the project.

$ErrorActionPreference = 'Stop'
# Account, project, region, URLs, bucket and SA(): scripts/gcp/config.ps1 (config.local.ps1).
. (Join-Path $PSScriptRoot 'config.ps1')
$script:Testers = 'syn-tester-1@example.invalid'
# The BFF's own principal for the unified chat path (CHAT_PROVIDER=rag); on the API's SARAG_TESTERS.
$script:RagPrincipal = 'chat@bff.internal'
$script:Baseline = @{ web = 'scholarlens-web-b66e1d0'; api = 'scholarlens-api-00001-wdn' }

function Invoke-G { param([Parameter(ValueFromRemainingArguments)] $Rest)
  & gcloud @script:G @Rest
  if ($LASTEXITCODE -ne 0) { throw "gcloud failed: $($Rest[0..2] -join ' ')" }
}

function Set-Job { param($Name, $Image, $Sa, [string[]]$Command, [string[]]$JobArgs, [string]$Env = '', [string]$Secrets = '', [int]$Timeout = 600, [string]$Memory = '1Gi')
  $verb = if ((& gcloud @script:G run jobs list $script:Region "--filter=metadata.name=$Name" '--format=value(metadata.name)') -eq $Name) { 'update' } else { 'create' }
  $opts = @("--image=$Image", "--service-account=$(SA $Sa)", "--set-cloudsql-instances=$script:Sql", '--max-retries=0',
            '--tasks=1', "--task-timeout=$Timeout", '--cpu=1', "--memory=$Memory", '--labels=app=scholarlens,phase=synthetic',
            "--command=$($Command -join ',')", "--args=$($JobArgs -join ',')")
  if ($Env) { $opts += "--set-env-vars=$Env" }
  if ($Secrets) { $opts += "--set-secrets=$Secrets" }
  Invoke-G run jobs $verb $Name $script:Region @opts '--format=none'
}

function Set-SynthJobs { param([Parameter(Mandatory)] $WebImage, [Parameter(Mandatory)] $ApiImage)
  Set-Job scholarlens-synth-web-migrate $WebImage sl-migrator @('node') @('scripts/migrate.mjs') -Secrets 'SARAG_DATABASE_URL=synth-migrate-database-url:1' -Memory 512Mi
  Set-Job scholarlens-synth-rag-migrate $ApiImage sl-migrator @('/app/.venv/bin/sarag-job') @('migrate') -Secrets 'SARAG_RAG_DATABASE_URL=synth-migrate-database-url:1' -Memory 512Mi
  # Phase 9C C2: the API's replay role. Operator prerequisite (not created by this script): the
  # secrets synth-replay-password and synth-api-replay-database-url (URL of sl_synth_replay).
  Set-Job scholarlens-synth-db-roles $ApiImage sl-migrator @('/app/.venv/bin/sarag-job') @('bootstrap-roles') -Memory 512Mi `
    -Env 'SARAG_APP_ROLE=sl_synth_app,SARAG_RAG_ROLE=sl_synth_rag,SARAG_READER_ROLE=sl_synth_reader,SARAG_REPLAY_ROLE=sl_synth_replay,SARAG_RESTRICT_CONNECT=1' `
    -Secrets 'SARAG_RAG_DATABASE_URL=synth-migrate-database-url:1,APP_PW=synth-app-password:1,RAG_PW=synth-rag-password:1,READER_PW=synth-reader-password:1,REPLAY_PW=synth-replay-password:1'
  # SEC9C-04: the job indexes only what the owner-signed allowlist approves. SL_ELT_TRUSTED_KEYS is
  # the owner's public key (key_id=<base64url>, from sarag-job keygen); the private key never
  # leaves the owner's machine.
  $trusted = Get-SlSetting 'SL_ELT_TRUSTED_KEYS'
  Set-Job scholarlens-synth-elt $ApiImage sl-elt-job @('/app/.venv/bin/sarag-job') @('elt', '--manifest', 'raw/manifests/dev-synthetic-phase7.json', '--allowlist', 'raw/manifests/dev-synthetic-phase7.allowlist.json', '--pipeline', 'smoke-hashing', '--index-id', 'dev-synthetic-phase7') `
    -Env "SARAG_ARTIFACT_STORE=$script:Bucket,SARAG_ELT_TRUSTED_KEYS=$trusted" -Secrets 'SARAG_RAG_DATABASE_URL=synth-rag-database-url:1' -Timeout 1800
  Set-Job scholarlens-synth-functional $WebImage sl-web-run @('node') @('scripts/phase7-functional.mjs') -Memory 512Mi `
    -Env "PHASE7_BASE=$script:WebUrl,PHASE7_IAM=1,PHASE7_ASK=1,PHASE7_USER_PER_MINUTE=4" `
    -Secrets 'SARAG_DATABASE_URL=synth-web-database-url:1,NEXTAUTH_SECRET=synth-nextauth-secret:1' -Timeout 900
}

function Invoke-Job($Name, [string[]]$Extra = @()) { Invoke-G run jobs execute $Name $script:Region '--wait' @Extra '--format=value(metadata.name)' }
function Invoke-SynthDbSetup { Invoke-Job scholarlens-synth-web-migrate; Invoke-Job scholarlens-synth-rag-migrate; Invoke-Job scholarlens-synth-db-roles }

function Publish-SynthRaw { param($Repo = (Resolve-Path "$PSScriptRoot\..\..").Path)
  Invoke-G storage cp --no-clobber "$Repo\fixtures\dev_synthetic\html\*.html" "$script:Bucket/raw/dev-synthetic-phase7/"
  Invoke-G storage cp --no-clobber "$Repo\fixtures\dev_synthetic\elt_manifest.json" "$script:Bucket/raw/manifests/dev-synthetic-phase7.json"
}
function Invoke-SynthElt { Invoke-Job scholarlens-synth-elt }

function Set-Traffic($Service, $Revision) {
  # Traffic on these services is pinned to named revisions, so a deploy alone does not move it.
  Invoke-G run services update-traffic $Service $script:Region "--to-revisions=$Revision=100" '--format=none'
}

function Deploy-SynthApi { param([Parameter(Mandatory)] $ApiImage, [Parameter(Mandatory)] $Suffix)
  # The per-principal API limit also applies to the BFF's shared chat principal: the BFF's own
  # per-user limits come first, this one only caps the total.
  $vars = @('SARAG_DEMO_ENABLED=true', 'SARAG_RAG_BACKEND=postgres', 'SARAG_RAG_INDEX_ID=dev-synthetic-phase7', 'SARAG_RAG_PIPELINE=smoke-hashing',
            'SARAG_GENERATION_PROVIDER=test-double', 'SARAG_RAG_PRELOAD=1', 'SARAG_RATE_PER_MINUTE=60',
            "SARAG_TESTERS=$script:Testers,$script:RagPrincipal", 'SARAG_ENV=gcp-dev-synthetic')
  Invoke-G run deploy scholarlens-api $script:Region "--image=$ApiImage" '--no-allow-unauthenticated' "--revision-suffix=$Suffix" `
    "--set-cloudsql-instances=$script:Sql" '--memory=512Mi' '--cpu=1' '--concurrency=10' '--max-instances=1' `
    '--startup-probe=httpGet.path=/health,httpGet.port=8080,periodSeconds=1,timeoutSeconds=1,failureThreshold=60' `
    "--update-env-vars=^;^$($vars -join ';')" `
    '--update-secrets=SARAG_RAG_DATABASE_URL=synth-api-database-url:1,SARAG_API_ASSERTION_KEY=synth-api-assertion-key:1,SARAG_REPLAY_DATABASE_URL=synth-api-replay-database-url:1' '--format=none'
  Set-Traffic scholarlens-api "scholarlens-api-$Suffix"
}

function Deploy-SynthWeb { param([Parameter(Mandatory)] $WebImage, [Parameter(Mandatory)] $Suffix, [ValidateSet('rag', 'synthetic-double')] $ChatProvider = 'rag', [string]$Memory = '512Mi')
  # SARAG_ALLOWED_EMAILS and SARAG_TESTERS are comma lists: a custom gcloud delimiter (^;^) keeps them whole.
  $vars = @("CHAT_PROVIDER=$ChatProvider", 'CHAT_USER_PER_MINUTE=4', 'CHAT_USER_PER_DAY=40', 'CHAT_GUEST_PER_MINUTE=4', 'CHAT_GUEST_PER_DAY=40',
            'CHAT_GUEST_GLOBAL_PER_DAY=100', 'CHAT_GLOBAL_INFLIGHT=2', 'CHAT_DAILY_TOKEN_BUDGET=60000',
            "SARAG_ALLOWED_EMAILS=$script:Testers", "SARAG_RAG_PRINCIPAL=$script:RagPrincipal", 'SARAG_RAG_GENERATION_LABEL=test-double')
  Invoke-G run deploy scholarlens-web $script:Region "--image=$WebImage" '--no-allow-unauthenticated' "--revision-suffix=$Suffix" `
    "--memory=$Memory" '--cpu=1' '--concurrency=20' '--max-instances=2' "--update-env-vars=^;^$($vars -join ';')" `
    '--startup-probe=httpGet.path=/api/health,httpGet.port=8080,periodSeconds=1,timeoutSeconds=1,failureThreshold=60' `
    '--update-secrets=SARAG_DATABASE_URL=synth-web-database-url:1,NEXTAUTH_SECRET=synth-nextauth-secret:1,SARAG_API_ASSERTION_KEY=synth-api-assertion-key:1,GOOGLE_CLIENT_SECRET=google-client-secret:3' '--format=none'
  Set-Traffic scholarlens-web "scholarlens-web-$Suffix"
}

function Invoke-SynthFunctional { param([switch]$Rag, [switch]$Budget)
  $vars = @()
  if ($Rag) { $vars += 'PHASE8_RAG=1' }
  if ($Budget) { $vars += 'PHASE7_BUDGET=1' }
  $extra = if ($vars) { @("--update-env-vars=$($vars -join ',')") } else { @() }
  Invoke-Job scholarlens-synth-functional $extra
}

function Restore-Baseline {
  Set-Traffic scholarlens-web $script:Baseline.web
  Set-Traffic scholarlens-api $script:Baseline.api
  & gcloud @script:G run services remove-iam-policy-binding scholarlens-web $script:Region '--member=allUsers' '--role=roles/run.invoker' '--format=none' 2>$null
}
