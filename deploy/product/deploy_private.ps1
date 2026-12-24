# ScholarLens product: deploy one private Cloud Run revision with the runtime configuration the
# owner accepted (D1 R2, 19/12/2026; D2 readiness). No traffic moves, IAM is not touched:
#   pwsh deploy/product/deploy_private.ps1 -Service api -Image <AR>/api@sha256:... -Commit abc1234 -Suffix d2-abc1234 -Tag t-d2
# Then verify on the tag URL and move traffic with update-traffic (docs/SCHOLARLENS_PRODUCT_RUNTIME_RUNBOOK.md).
# Every value here is non-secret; secrets are referenced by name and pinned version only.
param(
  [Parameter(Mandatory)][ValidateSet("api", "web")][string]$Service,
  [Parameter(Mandatory)][ValidatePattern("@sha256:[0-9a-f]{64}$")][string]$Image,
  [Parameter(Mandatory)][ValidatePattern("^[0-9a-f]{7,40}$")][string]$Commit,
  [Parameter(Mandatory)][ValidatePattern("^[a-z0-9-]{1,30}$")][string]$Suffix,
  [Parameter(Mandatory)][ValidatePattern("^[a-z][a-z0-9-]{0,40}$")][string]$Tag
)
$ErrorActionPreference = "Stop"
$Project = "scholarlens-dev"; $Region = "asia-southeast1"
$Sql = "scholarlens-dev:asia-southeast1:sl-dev-pg"
$ApiUrl = "https://scholarlens-api-799956999127.asia-southeast1.run.app"
$WebUrl = "https://scholarlens-web-799956999127.asia-southeast1.run.app"
# Index and its database: scholarlens_r2 holds only the product index (rag schema, read-only for the API). Accounts,
# threads, saved programmes, quotas and the replay store stay in the main database. The previous index
# (sl-product-hust-strict79-bgem3-v1) is in the main database: secret api-database-url.
$Index = "sl-product-hust-rolling92-bgem3-v1"
$IndexIdentity = "6279fd4829f9471eb7ce05ef0e38a4053c3f41b4473edf023213b31fb6173eea"
# Every index served before (<index>@<identity>=<env name of its database URL>), so answers stored under it
# can still be shown. Confirmation only, never retrieval (src/sarag/app/history_indexes.py). At the next
# corpus update append the index above to this list (and its secret to $secrets below); remove none.
$HistoryIndexes = @(
  "sl-product-hust-strict79-bgem3-v1@5f81f7edccf68cf6896dc6ec9257a1b7756738d4967b506ab9e5a04803863378=SARAG_RAG_HISTORY_DATABASE_URL_MAIN"
) -join ","
$G = @("--project=$Project", "--region=$Region")

if ($Service -eq "api") {
  $vars = @(
    "SARAG_ENV=gcp-product", "SARAG_DEMO_ENABLED=true", "SARAG_RAG_BACKEND=postgres",
    "SARAG_RAG_INDEX_ID=$Index", "SARAG_RAG_PUBLICATION_APPROVED_INDEX=$Index@$IndexIdentity",
    "SARAG_RAG_HISTORY_INDEXES=$HistoryIndexes",
    "SARAG_RAG_PIPELINE=/opt/sl/pipeline.json", "SARAG_RAG_PRELOAD=1",
    # OpenAI (paid, Standard tier) answers; hard USD caps in replay.llm_spend, reserved before each
    # call. A web revision that signs "gemini" gets Gemini only, never OpenAI.
    "SARAG_GENERATION_PROVIDER=openai", "OPENAI_ENABLED=true", "OPENAI_MODEL=gpt-6-luna",
    "OPENAI_REASONING_EFFORT=none", "OPENAI_DAILY_USD_CAP=0.05", "OPENAI_TOTAL_USD_CAP=1.50",
    # Gemini Free Tier: only when OpenAI is not available or a cap is reached.
    "SARAG_GENERATION_FALLBACK_PROVIDER=gemini", "GEMINI_MODEL=gemini-3.5-flash-lite", "GEMINI_FREE_TIER_VERIFIED=1",
    "SARAG_GENERATION_MAX_OUTPUT_TOKENS=1024", "SARAG_GENERATION_TIMEOUT_S=25",
    "SARAG_RATE_PER_MINUTE=30", "SARAG_TESTERS=chat@bff.internal", "SARAG_GIT_COMMIT=$Commit"
  )
  $secrets = "SARAG_RAG_DATABASE_URL=r2-api-database-url:1;SARAG_RAG_HISTORY_DATABASE_URL_MAIN=api-database-url:1;SARAG_REPLAY_DATABASE_URL=api-replay-database-url:1;SARAG_API_ASSERTION_KEY=api-assertion-key:1;GEMINI_API_KEY=gemini-api-key:2;OPENAI_API_KEY=openai-api-key:2"
  $flags = @(
    "--service-account=sl-api-run@$Project.iam.gserviceaccount.com",
    # API only. On the web service gcloud would remove the allUsers invoker binding of the public
    # beta at once (IAM is per service, not per revision), even for a revision without traffic.
    "--no-allow-unauthenticated",
    # 1 vCPU / 4 GiB (BGE-M3 mmapped: ~2.1 GB RSS peak), gen2, CPU only during requests and
    # start-up (boosted), scale to zero, one instance.
    "--cpu=1", "--memory=4Gi", "--execution-environment=gen2", "--cpu-throttling", "--cpu-boost",
    "--min-instances=0", "--max-instances=1", "--concurrency=10", "--timeout=60",
    # /ready answers 200 only once the index is open and the encoder loaded (90 x 2 s window).
    "--startup-probe=httpGet.path=/ready,httpGet.port=8080,periodSeconds=2,timeoutSeconds=1,failureThreshold=90"
  )
} else {
  $vars = @(
    "NEXTAUTH_URL=$WebUrl", "CHAT_PROVIDER=rag", "SARAG_CLIENT_IP_MODE=auto", "SARAG_SHOW_DIAGNOSTICS=0",
    "SARAG_API_URL=$ApiUrl", "SARAG_API_IAM_AUDIENCE=$ApiUrl",
    "GOOGLE_CLIENT_ID=799956999127-r53sbvpa4e3g3nin5qjq264eqno4q616.apps.googleusercontent.com",
    "CHAT_USER_PER_MINUTE=4", "CHAT_USER_PER_DAY=20", "CHAT_GUEST_PER_MINUTE=4", "CHAT_GUEST_PER_DAY=30",
    "CHAT_GUEST_GLOBAL_PER_DAY=50", "CHAT_GLOBAL_INFLIGHT=2", "CHAT_DAILY_TOKEN_BUDGET=150000",
    # The product pipeline sends up to 8 x 1200-character chunks: ~5300 tokens of evidence.
    "CHAT_RAG_CONTEXT_TOKENS=5600", "CHAT_MAX_OUTPUT_TOKENS=1024",
    "SARAG_RAG_PRINCIPAL=chat@bff.internal", "SARAG_RAG_GENERATION_LABEL=openai", "SARAG_GIT_COMMIT=$Commit"
  )
  $secrets = "SARAG_DATABASE_URL=web-database-url:1;NEXTAUTH_SECRET=nextauth-secret:1;SARAG_API_ASSERTION_KEY=api-assertion-key:1;GOOGLE_CLIENT_SECRET=google-client-secret:3"
  $flags = @(
    "--service-account=sl-web-run@$Project.iam.gserviceaccount.com",
    "--cpu=1", "--memory=512Mi", "--cpu-throttling", "--cpu-boost",
    "--min-instances=0", "--max-instances=2", "--concurrency=20", "--timeout=90",
    "--startup-probe=httpGet.path=/api/health,httpGet.port=8080,periodSeconds=1,timeoutSeconds=1,failureThreshold=60"
  )
}

gcloud run deploy "scholarlens-$Service" @G "--image=$Image" "--revision-suffix=$Suffix" `
  "--no-traffic" "--tag=$Tag" "--ingress=all" "--port=8080" `
  "--add-cloudsql-instances=$Sql" "--set-env-vars=^;^$($vars -join ';')" "--set-secrets=^;^$secrets" @flags
if ($LASTEXITCODE -ne 0) { throw "deploy failed" }
