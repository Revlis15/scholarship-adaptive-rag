# Phase 7 on GCP dev, reproducible. Dot-source, then call the steps in order:
#   . .\phase7_gcp.ps1
#   Set-Phase7Iam                                   # secret accessors, run.invoker, cloudsql.client
#   Set-Phase7Jobs -WebImage <digest ref> -ApiImage <digest ref>
#   Invoke-Phase7DbSetup                            # web migrate, rag migrate, runtime roles
#   Publish-Phase7Raw                               # synthetic RAW + ELT manifest to the artifacts bucket
#   Invoke-Phase7Elt
#   Deploy-Phase7Api -ApiImage <digest ref>         # private API, synthetic Postgres RAG backend
#   Deploy-Phase7Web -WebImage <digest ref>         # synthetic web on the main URL (temporary)
#   Invoke-Phase7Functional [-Budget]
#   Restore-Phase7                                  # web -> scholarlens-web-b66e1d0, API -> 00001-wdn, private
# Secrets are referenced by name only (phase7_make_secrets.py creates them); no value appears here.
# Every gcloud call names the account and project explicitly. PowerShell, not Git Bash: Git Bash
# rewrites "/app/..." arguments into Windows paths.

$ErrorActionPreference = 'Stop'
$script:G = @('--account=nguyenxnghia151@gmail.com', '--project=scholarlens-dev')
$script:Region = '--region=asia-southeast1'
$script:Sql = 'scholarlens-dev:asia-southeast1:sl-dev-pg'
$script:WebUrl = 'https://scholarlens-web-799956999127.asia-southeast1.run.app'
$script:ApiUrl = 'https://scholarlens-api-799956999127.asia-southeast1.run.app'
$script:Bucket = 'gs://scholarlens-dev-799956999127-artifacts'
$script:Testers = 'syn-tester-1@example.invalid'
function SA($name) { "$name@scholarlens-dev.iam.gserviceaccount.com" }

function Invoke-G { param([Parameter(ValueFromRemainingArguments)] $Rest)
  & gcloud @script:G @Rest
  if ($LASTEXITCODE -ne 0) { throw "gcloud failed: $($Rest[0..2] -join ' ')" }
}

function Set-Phase7Iam {
  $grants = @{
    'sl-migrator' = @('synth-migrate-database-url', 'synth-app-password', 'synth-rag-password', 'synth-reader-password')
    'sl-web-run'  = @('synth-web-database-url', 'synth-nextauth-secret', 'synth-api-assertion-key')
    'sl-elt-job'  = @('synth-rag-database-url')
    'sl-api-run'  = @('synth-api-database-url', 'synth-api-assertion-key')
  }
  foreach ($sa in $grants.Keys) { foreach ($secret in $grants[$sa]) {
    Invoke-G secrets add-iam-policy-binding $secret "--member=serviceAccount:$(SA $sa)" '--role=roles/secretmanager.secretAccessor' '--format=none'
  } }
  # The API reads the synthetic index over the Cloud SQL connector.
  Invoke-G projects add-iam-policy-binding scholarlens-dev "--member=serviceAccount:$(SA 'sl-api-run')" '--role=roles/cloudsql.client' '--condition=None' '--format=none'
  # The functional-test job calls the private web service with its own identity.
  Invoke-G run services add-iam-policy-binding scholarlens-web $script:Region "--member=serviceAccount:$(SA 'sl-web-run')" '--role=roles/run.invoker' '--format=none'
}

function Set-Job { param($Name, $Image, $Sa, [string[]]$Command, [string[]]$JobArgs, [string]$Env = '', [string]$Secrets = '', [int]$Timeout = 600)
  $verb = if ((& gcloud @script:G run jobs list $script:Region "--filter=metadata.name=$Name" '--format=value(metadata.name)') -eq $Name) { 'update' } else { 'create' }
  $opts = @("--image=$Image", "--service-account=$(SA $Sa)", "--set-cloudsql-instances=$script:Sql", '--max-retries=0',
            '--tasks=1', "--task-timeout=$Timeout", '--cpu=1', '--memory=1Gi', '--labels=app=scholarlens,phase=phase7',
            "--command=$($Command -join ',')", "--args=$($JobArgs -join ',')")
  if ($Env) { $opts += "--set-env-vars=$Env" }
  if ($Secrets) { $opts += "--set-secrets=$Secrets" }
  Invoke-G run jobs $verb $Name $script:Region @opts '--format=none'
}

function Set-Phase7Jobs { param([Parameter(Mandatory)] $WebImage, [Parameter(Mandatory)] $ApiImage)
  Set-Job scholarlens-synth-web-migrate $WebImage sl-migrator @('node') @('scripts/migrate.mjs') -Secrets 'SARAG_DATABASE_URL=synth-migrate-database-url:1'
  Set-Job scholarlens-synth-rag-migrate $ApiImage sl-migrator @('/app/.venv/bin/sarag-job') @('migrate') -Secrets 'SARAG_RAG_DATABASE_URL=synth-migrate-database-url:1'
  Set-Job scholarlens-synth-db-roles $ApiImage sl-migrator @('/app/.venv/bin/sarag-job') @('bootstrap-roles') `
    -Env 'SARAG_APP_ROLE=sl_synth_app,SARAG_RAG_ROLE=sl_synth_rag,SARAG_READER_ROLE=sl_synth_reader,SARAG_RESTRICT_CONNECT=1' `
    -Secrets 'SARAG_RAG_DATABASE_URL=synth-migrate-database-url:1,APP_PW=synth-app-password:1,RAG_PW=synth-rag-password:1,READER_PW=synth-reader-password:1'
  Set-Job scholarlens-synth-elt $ApiImage sl-elt-job @('/app/.venv/bin/sarag-job') @('elt', '--manifest', 'raw/manifests/dev-synthetic-phase7.json', '--pipeline', 'smoke-hashing', '--index-id', 'dev-synthetic-phase7') `
    -Env "SARAG_ARTIFACT_STORE=$script:Bucket" -Secrets 'SARAG_RAG_DATABASE_URL=synth-rag-database-url:1' -Timeout 1800
  Set-Job scholarlens-synth-functional $WebImage sl-web-run @('node') @('scripts/phase7-functional.mjs') `
    -Env "PHASE7_BASE=$script:WebUrl,PHASE7_IAM=1,PHASE7_ASK=1,PHASE7_USER_PER_MINUTE=4" `
    -Secrets 'SARAG_DATABASE_URL=synth-web-database-url:1,NEXTAUTH_SECRET=synth-nextauth-secret:1' -Timeout 900
}

function Invoke-Job($Name, [string[]]$Extra = @()) { Invoke-G run jobs execute $Name $script:Region '--wait' @Extra '--format=value(metadata.name)' }

function Invoke-Phase7DbSetup {
  # Both migrations as sl_migrator, then the runtime roles and their grants (idempotent; it needs
  # the migration ledgers and rag.chunk_embeddings to exist).
  Invoke-Job scholarlens-synth-web-migrate
  Invoke-Job scholarlens-synth-rag-migrate
  Invoke-Job scholarlens-synth-db-roles
}

function Publish-Phase7Raw { param($Repo = (Resolve-Path "$PSScriptRoot\..\..\..").Path)
  # Write-once: an object that already exists is not replaced.
  Invoke-G storage cp --no-clobber "$Repo\fixtures\dev_synthetic\html\*.html" "$script:Bucket/raw/dev-synthetic-phase7/"
  Invoke-G storage cp --no-clobber "$Repo\fixtures\dev_synthetic\elt_manifest.json" "$script:Bucket/raw/manifests/dev-synthetic-phase7.json"
}

function Invoke-Phase7Elt { Invoke-Job scholarlens-synth-elt }

function Deploy-Phase7Api { param([Parameter(Mandatory)] $ApiImage)
  Invoke-G run deploy scholarlens-api $script:Region "--image=$ApiImage" '--no-allow-unauthenticated' '--revision-suffix=phase7-synth' `
    "--set-cloudsql-instances=$script:Sql" `
    "--update-env-vars=SARAG_DEMO_ENABLED=true,SARAG_RAG_BACKEND=postgres,SARAG_RAG_INDEX_ID=dev-synthetic-phase7,SARAG_RAG_PIPELINE=smoke-hashing,SARAG_TESTERS=$script:Testers,SARAG_ENV=gcp-dev-phase7-synthetic" `
    '--update-secrets=SARAG_RAG_DATABASE_URL=synth-api-database-url:1,SARAG_API_ASSERTION_KEY=synth-api-assertion-key:1' '--format=none'
}

function Deploy-Phase7Web { param([Parameter(Mandatory)] $WebImage, [string]$ExtraTesters = '')
  $allowed = if ($ExtraTesters) { "$script:Testers;$ExtraTesters" } else { $script:Testers }
  # SARAG_ALLOWED_EMAILS is comma separated in the app; gcloud needs a custom delimiter for it.
  Invoke-G run deploy scholarlens-web $script:Region "--image=$WebImage" '--no-allow-unauthenticated' '--revision-suffix=phase7-synth' `
    "--update-env-vars=^;^CHAT_PROVIDER=synthetic-double;CHAT_USER_PER_MINUTE=4;CHAT_USER_PER_DAY=40;CHAT_GUEST_PER_MINUTE=4;CHAT_GUEST_PER_DAY=40;CHAT_GUEST_GLOBAL_PER_DAY=100;CHAT_GLOBAL_INFLIGHT=2;CHAT_DAILY_TOKEN_BUDGET=20000;SARAG_ALLOWED_EMAILS=$($allowed -replace ';', ',')" `
    '--update-secrets=SARAG_DATABASE_URL=synth-web-database-url:1,NEXTAUTH_SECRET=synth-nextauth-secret:1,SARAG_API_ASSERTION_KEY=synth-api-assertion-key:1,GOOGLE_CLIENT_SECRET=google-client-secret:3' '--format=none'
}

function Invoke-Phase7Functional { param([switch]$Budget)
  $extra = if ($Budget) { @("--update-env-vars=PHASE7_BUDGET=1") } else { @() }
  Invoke-Job scholarlens-synth-functional $extra
}

function Restore-Phase7 {
  Invoke-G run services update-traffic scholarlens-web $script:Region '--to-revisions=scholarlens-web-b66e1d0=100' '--format=none'
  Invoke-G run services update-traffic scholarlens-api $script:Region '--to-revisions=scholarlens-api-00001-wdn=100' '--format=none'
  & gcloud @script:G run services remove-iam-policy-binding scholarlens-web $script:Region '--member=allUsers' '--role=roles/run.invoker' '--format=none' 2>$null
}
