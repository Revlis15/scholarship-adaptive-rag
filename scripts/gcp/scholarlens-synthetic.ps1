# ScholarLens synthetic environment on GCP dev: the reference deploy / test / rollback script
# (OPS-01, contract of e50dce2: migrations 0001-0008, seal approval authority, run binding).
# PowerShell, not Git Bash (Git Bash rewrites "/app/..." arguments into Windows paths).
#
#   . .\scripts\gcp\scholarlens-synthetic.ps1
#   New-SynthIdentities ; Grant-SynthIdentityIam   # B1: own SAs of the synthetic web/jobs (idempotent)
#   Set-SynthJobs -WebImage <web@sha256:...> -ApiImage <api@sha256:...>
#   Backup-SynthDb                            # on-demand instance backup + export of scholarlens_synth
#   Invoke-SynthDbSetup                       # web + RAG migrations, runtime roles (incl. replay, approver)
#   Invoke-SynthDbCheck [-MarkStale]          # read-only OPS-01 check; -MarkStale: stale RUNNING -> FAILED
#   Publish-SynthAllowlist -Signed <file>     # owner-signed allowlist -> raw/manifests/<index>.allowlist.json
#   Invoke-SynthApprove ; Invoke-SynthElt     # authority first, then ELT (seals the new index)
#   Deploy-SynthApi -ApiImage <...> -Suffix <s> -Commit <sha>   # --no-traffic, tag t-<s>
#   Deploy-SynthWeb -WebImage <...> -Suffix <s> -Commit <sha>   # --no-traffic, tag t-<s>
#   Set-Traffic scholarlens-api scholarlens-api-<s>       # API first (the default web never calls it)
#   Invoke-SynthFunctional -Rag -Base <web tag URL>       # 31 checks on the new web revision, 0 % traffic
#   Set-Traffic scholarlens-web scholarlens-web-<s>       # (or Switch-SynthPair -Suffix <s> for both)
#   Remove-RevisionTag scholarlens-web t-<old>            # no tag may reach a synthetic revision on a legacy SA
#   Invoke-SynthFunctional [-Rag] [-Budget]   # Cloud Run Job harness (Budget last: closes chat for the UTC day)
#   Restore-Default                           # pair -> scholarlens-{web,api}-pf-1b62122 (no synthetic DB), private
#
# Secrets are referenced by name only (scripts/gcp/make_ops01_secrets.py and
# docs/review/gcp_dev_deploy_evidence/phase7_make_secrets.py created them); no value appears here.
# Every gcloud call names the account and the project. Env and secrets of services are SET, never
# merged, so nothing of another revision carries over.

$ErrorActionPreference = 'Stop'
# Account, project, region, URLs, bucket and SA(): scripts/gcp/config.ps1 (config.local.ps1).
. (Join-Path $PSScriptRoot 'config.ps1')
$script:Testers = 'syn-tester-1@example.invalid'
# The BFF's own principal for the unified chat path (CHAT_PROVIDER=rag); on the API's SARAG_TESTERS.
$script:RagPrincipal = 'chat@bff.internal'
# OPS-01: a NEW versioned index ID; the Phase 7 index (dev-synthetic-phase7) is LEGACY after 0002
# and the reader refuses it (INDEX_PROVENANCE_MISSING). Never point the API at it again.
$script:IndexId = 'dev-synthetic-v2-e50dce2'
$script:ManifestKey = 'raw/manifests/dev-synthetic-phase7.json'   # write-once RAW of Phase 7, reused
$script:AllowlistKey = "raw/manifests/$script:IndexId.allowlist.json"
# Secret versions of the reader rotation (make_ops01_secrets.py adds :2; revisions on :1 fail closed).
$script:ReaderVersion = '2'
# Recovery reference: the HUST-pending default pair (health-only API, web on the main database;
# neither uses scholarlens_synth, so it is independent of the synthetic migration). The older
# synthetic revisions (*-p9-*, *-phase7-synth, image 9e3934a) are NOT recovery targets: they read
# the pre-authority index; after the reader rotation they cannot reach the database.
$script:Default = @{ web = 'scholarlens-web-pf-1b62122'; api = 'scholarlens-api-pf-1b62122' }
# B1 (07/12 UTC): synthetic workloads run as their OWN identities. The legacy sl-web-run / sl-elt-job may
# read the main database credentials (web-database-url, rag-database-url) because the rollback web
# pf-1b62122 and the main ELT job need them; a synthetic web revision or job must never use them.
$script:SynthWebSa = 'sl-synth-web-run'   # synthetic web revisions + job scholarlens-synth-functional
$script:SynthEltSa = 'sl-synth-elt-job'   # job scholarlens-synth-elt
# The bucket objects the synthetic ELT may read/create. parsed/ and curated/ are shared with the main
# database's ELT (content-addressed keys), so the grant names the synthetic paths exactly; listed
# from scholarlens_synth by scripts/gcp/ops01_storage_paths.py on 07/12 UTC. A rebuild that produces new
# keys (other documents, other chunking) needs this list and Grant-SynthIdentityIam updated first.
$script:SynthEltPaths = @{
  read     = @('raw/manifests/dev-synthetic-phase7.json', "raw/manifests/$script:IndexId.allowlist.json")
  readDirs = @('raw/dev-synthetic-phase7/')
  docSha   = @('16edd714e8118677bf09d1bf9eac5c58b770a6eb2597213aff4875cbb3415b59', '2667d0e265cd8dd8bbf1e5da95961f2ed7ff344fc4ebfb1dffd818eaf94b8957',
               '4261b9898dd1617a12a96c5c22335c47ef194666b66bf3098acf421115677c77', '6a29d01ae5402b10014b878ceca1beece3ecea27ce6ee2940d2bb6e4219d95bd',
               'ab4e1b0f452488433bbc0e395157488a13312e31e9c1342db854083b2b782b48', 'cfcc18987e390d23bbe8e4e83c61457d1d02e5701719d0bf1fd95cab3d5a122e',
               'e3b36dd7bbd17799262e3ec29b2d337734fae5f30637b93722403503b9e6a730')   # -> parsed/<sha>/
  chunkSet = @('035c6a940e68e656aa0ff583e2999a47f9ae72fc8f7f8cbaf2ae62ce2d615593', '41fe49d137eea43c96f4d149ff9708a6d4873a0d453727aab3c1bb2142f84134',
               'a048ac1d92981837a254ac9f16c4702181bd4162d889607d3634a4f2f2c7ef82', 'c815fbe08377355d4818f390e19b01427b0ab28aa0e644a7f52ea829ab9a3165',
               'd31d0d673d84c2e2c8f099318f231d18e84c0d475a79c1ba662bd4382e3ce8d1')   # -> curated/chunks/<id>.jsonl
}

function Invoke-G { param([Parameter(ValueFromRemainingArguments)] $Rest)
  & gcloud @script:G @Rest
  if ($LASTEXITCODE -ne 0) { throw "gcloud failed: $($Rest[0..2] -join ' ')" }
}

function Set-Job { param($Name, $Image, $Sa, [string[]]$Command, [string[]]$JobArgs, [string[]]$Env = @(), [string]$Secrets = '', [int]$Timeout = 600, [string]$Memory = '1Gi')
  $verb = if ((& gcloud @script:G run jobs list $script:Region "--filter=metadata.name=$Name" '--format=value(metadata.name)') -eq $Name) { 'update' } else { 'create' }
  $opts = @("--image=$Image", "--service-account=$(SA $Sa)", "--set-cloudsql-instances=$script:Sql", '--max-retries=0',
            '--tasks=1', "--task-timeout=$Timeout", '--cpu=1', "--memory=$Memory", '--labels=app=scholarlens,phase=synthetic',
            "--command=$($Command -join ',')", "--args=$($JobArgs -join ',')")
  # ^;^ delimiter: values such as trusted key lists may hold commas.
  if ($Env) { $opts += "--set-env-vars=^;^$($Env -join ';')" } elseif ($verb -eq 'update') { $opts += '--clear-env-vars' }
  if ($Secrets) { $opts += "--set-secrets=$Secrets" } elseif ($verb -eq 'update') { $opts += '--clear-secrets' }
  Invoke-G run jobs $verb $Name $script:Region @opts '--format=none'
}

function Set-SynthJobs { param([Parameter(Mandatory)] $WebImage, [Parameter(Mandatory)] $ApiImage)
  # SEC9C-04 / F1-A: owner public keys (key_id=<base64url>, from sarag-job keygen; the private key
  # never leaves the owner's machine). The authority's list defaults to the ELT list.
  $trusted = Get-SlSetting 'SL_ELT_TRUSTED_KEYS'
  $approverKeys = Get-SlSetting 'SL_APPROVER_TRUSTED_KEYS' $trusted
  $common = @('--manifest', $script:ManifestKey, '--allowlist', $script:AllowlistKey, '--pipeline', 'smoke-hashing', '--index-id', $script:IndexId)
  Set-Job scholarlens-synth-web-migrate $WebImage sl-migrator @('node') @('scripts/migrate.mjs') -Secrets 'SARAG_DATABASE_URL=synth-migrate-database-url:1' -Memory 512Mi
  Set-Job scholarlens-synth-rag-migrate $ApiImage sl-migrator @('/app/.venv/bin/sarag-job') @('migrate') -Secrets 'SARAG_RAG_DATABASE_URL=synth-migrate-database-url:1' -Memory 512Mi
  # Runtime roles: app (web), rag (ELT), reader (API, rotated), replay (API, C2), approver (F1-A).
  Set-Job scholarlens-synth-db-roles $ApiImage sl-migrator @('/app/.venv/bin/sarag-job') @('bootstrap-roles') -Memory 512Mi `
    -Env @('SARAG_APP_ROLE=sl_synth_app', 'SARAG_RAG_ROLE=sl_synth_rag', 'SARAG_READER_ROLE=sl_synth_reader', 'SARAG_REPLAY_ROLE=sl_synth_replay',
           'SARAG_APPROVER_ROLE=sl_synth_approver', 'SARAG_RESTRICT_CONNECT=1') `
    -Secrets "SARAG_RAG_DATABASE_URL=synth-migrate-database-url:1,APP_PW=synth-app-password:1,RAG_PW=synth-rag-password:1,READER_PW=synth-reader-password:$script:ReaderVersion,REPLAY_PW=synth-replay-password:1,APPROVER_PW=synth-approver-password:1"
  # The approval authority: its own DB credential and trusted keys, never given to the ELT job; runs
  # as sl-migrator (outside the ELT trust boundary), reads only raw/manifests/ of the bucket.
  Set-Job scholarlens-synth-approve-seal $ApiImage sl-migrator @('/app/.venv/bin/sarag-job') (@('approve-seal') + $common) -Memory 512Mi `
    -Env @("SARAG_RAW_STORE=$script:Bucket", "SARAG_APPROVER_TRUSTED_KEYS=$approverKeys") -Secrets 'SARAG_APPROVER_DATABASE_URL=synth-approver-database-url:1'
  Set-Job scholarlens-synth-elt $ApiImage $script:SynthEltSa @('/app/.venv/bin/sarag-job') (@('elt') + $common) `
    -Env @("SARAG_ARTIFACT_STORE=$script:Bucket", "SARAG_ELT_TRUSTED_KEYS=$trusted") -Secrets 'SARAG_RAG_DATABASE_URL=synth-rag-database-url:1' -Timeout 1800
  Set-Job scholarlens-synth-functional $WebImage $script:SynthWebSa @('node') @('scripts/phase7-functional.mjs') -Memory 512Mi `
    -Env @("PHASE7_BASE=$script:WebUrl", 'PHASE7_IAM=1', 'PHASE7_ASK=1', 'PHASE7_USER_PER_MINUTE=4') `
    -Secrets 'SARAG_DATABASE_URL=synth-web-database-url:1,NEXTAUTH_SECRET=synth-nextauth-secret:1' -Timeout 900
}

function Grant-Ops01Iam {
  # Least privilege for the OPS-01 secrets (make_ops01_secrets.py) and the approval authority job.
  $grants = @(
    @('synth-replay-password', 'sl-migrator'), @('synth-approver-password', 'sl-migrator'),
    @('synth-approver-database-url', 'sl-migrator'), @('synth-reader-password', 'sl-migrator'),
    @('synth-api-replay-database-url', 'sl-api-run'), @('synth-api-database-url', 'sl-api-run'))
  foreach ($g in $grants) {
    Invoke-G secrets add-iam-policy-binding $g[0] "--member=serviceAccount:$(SA $g[1])" '--role=roles/secretmanager.secretAccessor' '--format=none'
  }
  # approve-seal reads the manifest and the allowlist; nothing else of the bucket, no write.
  $bucket = $script:Bucket.Substring(5)
  Invoke-G storage buckets add-iam-policy-binding $script:Bucket "--member=serviceAccount:$(SA 'sl-migrator')" '--role=roles/storage.objectViewer' `
    "--condition=expression=resource.name.startsWith('projects/_/buckets/$bucket/objects/raw/manifests/'),title=ops01-approver-manifests" '--format=none'
}

function New-SynthIdentities {
  # B1: the synthetic identities. No user-managed key, no IAM policy on the accounts themselves
  # (only the project owner may deploy as them).
  foreach ($s in @(@($script:SynthWebSa, 'ScholarLens synthetic web runtime (no main DB credential)'),
                   @($script:SynthEltSa, 'ScholarLens synthetic ELT job (no main DB credential)'))) {
    $exists = & gcloud @script:G iam service-accounts list "--filter=email=$(SA $s[0])" '--format=value(email)'
    if (-not $exists) { Invoke-G iam service-accounts create $s[0] "--display-name=$($s[1])" '--format=none' }
  }
}

function Grant-SynthIdentityIam {
  # B1 least privilege. Web: Cloud SQL client, the synthetic web secrets, the OAuth client secret the
  # web revision references, invoker on the API (BFF) and on the web (harness job). ELT: Cloud SQL
  # client, the synthetic ELT DSN, and only the synthetic objects of the bucket (exact paths).
  # Nothing here touches the legacy identities.
  $web = "serviceAccount:$(SA $script:SynthWebSa)"; $elt = "serviceAccount:$(SA $script:SynthEltSa)"
  foreach ($m in $web, $elt) {
    Invoke-G projects add-iam-policy-binding $script:SlProject "--member=$m" '--role=roles/cloudsql.client' '--condition=None' '--format=none'
  }
  foreach ($s in 'synth-web-database-url', 'synth-nextauth-secret', 'synth-api-assertion-key', 'google-client-secret') {
    Invoke-G secrets add-iam-policy-binding $s "--member=$web" '--role=roles/secretmanager.secretAccessor' '--format=none'
  }
  Invoke-G secrets add-iam-policy-binding synth-rag-database-url "--member=$elt" '--role=roles/secretmanager.secretAccessor' '--format=none'
  foreach ($svc in 'scholarlens-api', 'scholarlens-web') {
    Invoke-G run services add-iam-policy-binding $svc $script:Region "--member=$web" '--role=roles/run.invoker' '--format=none'
  }
  $o = "projects/_/buckets/$($script:Bucket.Substring(5))/objects/"
  $p = $script:SynthEltPaths
  $created = @($p.docSha | ForEach-Object { "resource.name.startsWith('${o}parsed/$_/')" }) +
             @($p.chunkSet | ForEach-Object { "resource.name == '${o}curated/chunks/$_.jsonl'" })
  $read = @($p.read | ForEach-Object { "resource.name == '$o$_'" }) + @($p.readDirs | ForEach-Object { "resource.name.startsWith('$o$_')" }) + $created
  # IAM allows at most 12 logical operators per condition: same role, several bindings of <= 10 terms.
  foreach ($g in @(@('roles/storage.objectViewer', 'b1-synth-elt-read', $read), @('roles/storage.objectCreator', 'b1-synth-elt-create', $created))) {
    for ($i = 0; $i -lt $g[2].Count; $i += 10) {
      $part = $g[2][$i..([Math]::Min($i + 9, $g[2].Count - 1))]
      $title = "$($g[1])-$([int]($i / 10) + 1)"
      $file = Join-Path ([IO.Path]::GetTempPath()) "sl-cond-$title.json"
      @{ title = $title; description = 'B1: synthetic ELT objects only (scholarlens-synthetic.ps1 SynthEltPaths)'
         expression = ($part -join ' || ') } | ConvertTo-Json | Set-Content -Encoding utf8 $file
      try { Invoke-G storage buckets add-iam-policy-binding $script:Bucket "--member=$elt" "--role=$($g[0])" "--condition-from-file=$file" '--format=none' }
      finally { Remove-Item $file }
    }
  }
}

function Remove-RevisionTag($Service, $Tag) {
  # A tagged revision stays reachable at its tag URL at 0 % traffic (B1: the pre-isolation web).
  Invoke-G run services update-traffic $Service $script:Region "--remove-tags=$Tag" '--format=none'
}

function Invoke-Job($Name, [string[]]$Extra = @()) { Invoke-G run jobs execute $Name $script:Region '--wait' @Extra '--format=value(metadata.name)' }
function Invoke-SynthDbSetup { Invoke-Job scholarlens-synth-web-migrate; Invoke-Job scholarlens-synth-rag-migrate; Invoke-Job scholarlens-synth-db-roles }

function Backup-SynthDb { param([Parameter(Mandatory)] $Label, [switch]$ExportOnly, [int]$PropagationSeconds = 90)
  # 1) On-demand instance backup: disaster recovery only (a restore overwrites EVERY database of
  #    the instance, the main one included). 2) Logical export of scholarlens_synth alone, importable
  #    into a new database without touching the main one. The instance service account may only
  #    CREATE objects (objectCreator: no read, no delete, so no overwrite of the write-once raw/),
  #    and only for the duration of the export. A grant limited by an object-name condition is
  #    refused by the export (HTTP 412, observed 07/12: it checks the bucket), hence bucket scope.
  if (-not $ExportOnly) { Invoke-G sql backups create '--instance=sl-dev-pg' "--description=ops01-$Label" '--format=none' }
  $sa = (& gcloud @script:G sql instances describe sl-dev-pg '--format=value(serviceAccountEmailAddress)')
  $uri = "$script:Bucket/backups/sql/scholarlens_synth-$Label.sql"
  $grant = @($script:Bucket, "--member=serviceAccount:$sa", '--role=roles/storage.objectCreator', '--format=none')
  Invoke-G storage buckets add-iam-policy-binding @grant
  try {
    Start-Sleep -Seconds $PropagationSeconds  # IAM propagation before the export checks the bucket
    Invoke-G sql export sql sl-dev-pg $uri '--database=scholarlens_synth' '--format=none'
  }
  finally { Invoke-G storage buckets remove-iam-policy-binding @grant }
  Invoke-G storage objects describe $uri '--format=value(size,md5_hash,generation)'
}

function Invoke-SynthDbCheck { param([switch]$MarkStale)
  # Through job scholarlens-db-check (migrator identity; the script switches database itself).
  # -MarkStale only after confirming no ELT execution is running (Get-ActiveEltExecutions).
  if ($MarkStale -and (Get-ActiveEltExecutions)) { throw 'an ELT execution is still running: drain it first' }
  $mode = if ($MarkStale) { 'mark-stale' } else { 'check' }
  $code = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'ops01_db_check.py'))
  $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($code))
  $py = "MODE='$mode';INDEX_ID='$script:IndexId';STORE='$script:Bucket';import base64;exec(base64.b64decode('$b64'))"
  $exec = Invoke-Job scholarlens-db-check @("--args=-c,$py")
  Start-Sleep -Seconds 15
  & gcloud @script:G logging read "resource.type=`"cloud_run_job`" AND labels.`"run.googleapis.com/execution_name`"=`"$exec`" AND jsonPayload.message=`"ops01 db check`"" '--limit=20' '--order=asc' '--format=json(jsonPayload)'
}

function Get-ActiveEltExecutions {
  foreach ($j in 'scholarlens-synth-elt', 'scholarlens-elt') {
    # An execution without a completion time is still running.
    & gcloud @script:G run jobs executions list "--job=$j" $script:Region '--limit=20' '--format=csv[no-heading](metadata.name,status.completionTime)' |
      Where-Object { $_ -match '^[^,]+,\s*$' } | ForEach-Object { $_.TrimEnd(',', ' ') }
  }
}

function Publish-SynthAllowlist { param([Parameter(Mandatory)] $Signed, $Repo = (Resolve-Path "$PSScriptRoot\..\..").Path)
  # The allowlist binds the SHA-256 of the manifest bytes in the bucket: they must be the tracked
  # fixture bytes. Write-once: an existing allowlist object is never replaced.
  $tmp = Join-Path ([IO.Path]::GetTempPath()) ("sl-manifest-" + [guid]::NewGuid() + '.json')
  Invoke-G storage cp "$script:Bucket/$script:ManifestKey" $tmp
  $remote = (Get-FileHash $tmp -Algorithm SHA256).Hash; Remove-Item $tmp
  $local = (Get-FileHash "$Repo\fixtures\dev_synthetic\elt_manifest.json" -Algorithm SHA256).Hash
  if ($remote -ne $local) { throw "manifest in the bucket differs from the fixture ($remote / $local)" }
  Invoke-G storage cp --no-clobber $Signed "$script:Bucket/$script:AllowlistKey"
  Invoke-G storage objects describe "$script:Bucket/$script:AllowlistKey" '--format=value(size,md5_hash,generation)'
}
function Publish-SynthRaw { param($Repo = (Resolve-Path "$PSScriptRoot\..\..").Path)
  # Only for a store without the Phase 7 RAW (write-once; present on GCP dev since 24/11).
  Invoke-G storage cp --no-clobber "$Repo\fixtures\dev_synthetic\html\*.html" "$script:Bucket/raw/dev-synthetic-phase7/"
  Invoke-G storage cp --no-clobber "$Repo\fixtures\dev_synthetic\elt_manifest.json" "$script:Bucket/$script:ManifestKey"
}
function Invoke-SynthApprove { Invoke-Job scholarlens-synth-approve-seal }
function Invoke-SynthElt { Invoke-Job scholarlens-synth-elt }

function Set-Traffic($Service, $Revision) {
  # Traffic on these services is pinned to named revisions, so a deploy alone does not move it.
  Invoke-G run services update-traffic $Service $script:Region "--to-revisions=$Revision=100" '--format=none'
}

function Deploy-SynthApi { param([Parameter(Mandatory)] $ApiImage, [Parameter(Mandatory)] $Suffix, [Parameter(Mandatory)] $Commit)
  # The per-principal API limit also applies to the BFF's shared chat principal: the BFF's own
  # per-user limits come first, this one only caps the total.
  $vars = @('SARAG_ENV=gcp-dev-synthetic', 'SARAG_DEMO_ENABLED=true', 'SARAG_RAG_BACKEND=postgres', "SARAG_RAG_INDEX_ID=$script:IndexId",
            'SARAG_RAG_PIPELINE=smoke-hashing', 'SARAG_GENERATION_PROVIDER=test-double', 'SARAG_RAG_PRELOAD=1', 'SARAG_RATE_PER_MINUTE=60',
            "SARAG_TESTERS=$script:Testers,$script:RagPrincipal", "SARAG_GIT_COMMIT=$Commit")
  Invoke-G run deploy scholarlens-api $script:Region "--image=$ApiImage" '--no-allow-unauthenticated' "--revision-suffix=$Suffix" '--no-traffic' "--tag=t-$Suffix" `
    "--service-account=$(SA 'sl-api-run')" "--set-cloudsql-instances=$script:Sql" `
    '--memory=512Mi' '--cpu=1' '--concurrency=10' '--max-instances=1' '--timeout=60' '--cpu-boost' `
    '--startup-probe=httpGet.path=/health,httpGet.port=8080,periodSeconds=1,timeoutSeconds=1,failureThreshold=60' `
    "--set-env-vars=^;^$($vars -join ';')" `
    "--set-secrets=SARAG_RAG_DATABASE_URL=synth-api-database-url:$script:ReaderVersion,SARAG_API_ASSERTION_KEY=synth-api-assertion-key:1,SARAG_REPLAY_DATABASE_URL=synth-api-replay-database-url:1" '--format=none'
}

function Deploy-SynthWeb { param([Parameter(Mandatory)] $WebImage, [Parameter(Mandatory)] $Suffix, [Parameter(Mandatory)] $Commit, [string]$Memory = '512Mi',
                               [int]$DailyTokenBudget = 60000)
  # -DailyTokenBudget: owner-approved test exception only (07/12 UTC: one test revision at 120000 for the B1
  # harness runs); serving revisions keep 60000.
  # CHAT_PROVIDER=rag only (synthetic-double is a test build path); SARAG_RAG_GENERATION_LABEL must
  # equal the API's SARAG_GENERATION_PROVIDER (claim gen), otherwise chat fails closed (503).
  $vars = @("NEXTAUTH_URL=$script:WebUrl", 'CHAT_PROVIDER=rag', 'SARAG_CLIENT_IP_MODE=auto', 'SARAG_SHOW_DIAGNOSTICS=0',
            "SARAG_API_URL=$script:ApiUrl", "SARAG_API_IAM_AUDIENCE=$script:ApiUrl", "GOOGLE_CLIENT_ID=$script:SlOAuthClientId",
            'CHAT_USER_PER_MINUTE=4', 'CHAT_USER_PER_DAY=40', 'CHAT_GUEST_PER_MINUTE=4', 'CHAT_GUEST_PER_DAY=40',
            'CHAT_GUEST_GLOBAL_PER_DAY=100', 'CHAT_GLOBAL_INFLIGHT=2', "CHAT_DAILY_TOKEN_BUDGET=$DailyTokenBudget",
            "SARAG_ALLOWED_EMAILS=$script:Testers", "SARAG_RAG_PRINCIPAL=$script:RagPrincipal", 'SARAG_RAG_GENERATION_LABEL=test-double',
            "SARAG_GIT_COMMIT=$Commit")
  Invoke-G run deploy scholarlens-web $script:Region "--image=$WebImage" '--no-allow-unauthenticated' "--revision-suffix=$Suffix" '--no-traffic' "--tag=t-$Suffix" `
    "--service-account=$(SA $script:SynthWebSa)" "--set-cloudsql-instances=$script:Sql" `
    "--memory=$Memory" '--cpu=1' '--concurrency=20' '--max-instances=2' '--timeout=60' '--cpu-boost' `
    '--startup-probe=httpGet.path=/api/health,httpGet.port=8080,periodSeconds=1,timeoutSeconds=1,failureThreshold=60' `
    "--set-env-vars=^;^$($vars -join ';')" `
    '--set-secrets=SARAG_DATABASE_URL=synth-web-database-url:1,NEXTAUTH_SECRET=synth-nextauth-secret:1,SARAG_API_ASSERTION_KEY=synth-api-assertion-key:1,GOOGLE_CLIENT_SECRET=google-client-secret:3' '--format=none'
}

function Switch-SynthPair { param([Parameter(Mandatory)] $Suffix)
  # API first: the serving default web (pf-1b62122) never calls the API, so the API can move
  # alone; then the web, which needs this API (index_ref, claim gen). Seconds apart, both private.
  Set-Traffic scholarlens-api "scholarlens-api-$Suffix"
  Set-Traffic scholarlens-web "scholarlens-web-$Suffix"
}

function Invoke-SynthFunctional { param([switch]$Rag, [switch]$Budget, [string]$Base = '', [string]$Commit = 'e50dce2',
                                         $Repo = (Resolve-Path "$PSScriptRoot\..\..").Path)
  # The harness runs through functional_shim.js (the e50dce2 web image lacks egress.mjs/body.mjs for
  # the operator scripts). -Base <revision tag URL>: test a revision before it takes traffic; the
  # ID token then names the service URL as audience (PHASE7_AUDIENCE) and Origin stays NEXTAUTH_URL.
  $vars = @()
  if ($Rag) { $vars += 'PHASE8_RAG=1' }
  if ($Budget) { $vars += 'PHASE7_BUDGET=1' }
  if ($Base) { $vars += "PHASE7_BASE=$Base", "PHASE7_ORIGIN=$script:WebUrl", "PHASE7_AUDIENCE=$script:WebUrl" }
  $src = { param($f)  # exact blob bytes of the commit (no console decoding)
    $tmp = [IO.Path]::GetTempFileName()
    try { cmd /c "git -C `"$Repo`" cat-file blob ${Commit}:web/lib/server/$f > `"$tmp`""; [Convert]::ToBase64String([IO.File]::ReadAllBytes($tmp)) }
    finally { Remove-Item $tmp } }
  $js = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'functional_shim.js')).Replace('"EG"', '"' + (& $src 'egress.mjs') + '"').Replace('"BO"', '"' + (& $src 'body.mjs') + '"')
  $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($js))
  $extra = @("--args=^~^-e~eval(Buffer.from('$b64','base64').toString())")
  if ($vars) { $extra += "--update-env-vars=^;^$($vars -join ';')" }
  Invoke-Job scholarlens-synth-functional $extra
}

function Restore-Default {
  # Paired rollback: web first (it is the API's only caller), then the API; both private.
  Set-Traffic scholarlens-web $script:Default.web
  Set-Traffic scholarlens-api $script:Default.api
  & gcloud @script:G run services remove-iam-policy-binding scholarlens-web $script:Region '--member=allUsers' '--role=roles/run.invoker' '--format=none' 2>$null
}
