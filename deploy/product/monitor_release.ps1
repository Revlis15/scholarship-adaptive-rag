# Read-only health summary for the public web and the private API (first 48 h after release).
# Usage: pwsh deploy/product/monitor_release.ps1 [-Since 2026-12-19T14:51:00Z]
# Prints counts and latencies only: no question text, no identity, no secrets. Changes nothing.
param([string]$Since = (Get-Date).ToUniversalTime().AddHours(-6).ToString("yyyy-MM-ddTHH:mm:ssZ"))
$ErrorActionPreference = "Stop"
$P = "scholarlens-dev"

function Read-Log([string]$filter, [int]$limit = 2000) {
  $json = gcloud logging read "$filter AND timestamp>=`"$Since`"" --project=$P --limit=$limit --format=json
  if (-not $json) { return @() }
  return @($json | ConvertFrom-Json)
}
function Get-Pct([double[]]$xs, [double]$p) {
  if (-not $xs.Count) { return $null }
  $s = $xs | Sort-Object
  return $s[[Math]::Min($s.Count - 1, [Math]::Floor($p * $s.Count))]
}

"Window: since $Since"

# 1. HTTP status of the web, by class (request logs written by Cloud Run).
$req = Read-Log 'resource.type="cloud_run_revision" AND resource.labels.service_name="scholarlens-web" AND httpRequest.status>=100' 5000
$byClass = $req | Group-Object { [Math]::Floor([int]$_.httpRequest.status / 100) } | Sort-Object Name
"web requests: $($req.Count)  " + (($byClass | ForEach-Object { "$($_.Name)xx=$($_.Count)" }) -join "  ")
$req | Where-Object { [int]$_.httpRequest.status -ge 500 } | Group-Object { ([uri]$_.httpRequest.requestUrl).AbsolutePath } |
  ForEach-Object { "  5xx $($_.Name): $($_.Count)" }
$limited = $req | Where-Object { [int]$_.httpRequest.status -eq 429 }
"web 429 (rate limit / busy / budget): $($limited.Count)"

# 2. Chat turns: provider latency and tokens (BFF event chat_provider; no content).
$chat = Read-Log 'resource.type="cloud_run_revision" AND resource.labels.service_name="scholarlens-web" AND jsonPayload.event="chat_provider"'
$ok = $chat | Where-Object { $_.jsonPayload.status -eq 200 }
$lat = [double[]]@($ok | ForEach-Object { [double]$_.jsonPayload.latencyMs })
$tok = ($ok | ForEach-Object { [int]$_.jsonPayload.inputTokens + [int]$_.jsonPayload.outputTokens } | Measure-Object -Sum).Sum
"chat turns: $($chat.Count) (ok $($ok.Count))  latency p50=$(Get-Pct $lat 0.5) ms p95=$(Get-Pct $lat 0.95) ms  tokens in+out=$tok"
$chat | Where-Object { $_.jsonPayload.code } | Group-Object { $_.jsonPayload.code } | ForEach-Object { "  provider error $($_.Name): $($_.Count)" }

# 3. API: generation outcomes, provider quota errors, preload, memory.
$api = Read-Log 'resource.type="cloud_run_revision" AND resource.labels.service_name="scholarlens-api" AND (textPayload:"timings" OR textPayload:"429" OR textPayload:"RESOURCE_EXHAUSTED" OR textPayload:"UPSTREAM_QUOTA_EXHAUSTED" OR textPayload:"preload" OR textPayload:"DEADLINE_TOO_SHORT" OR severity>=ERROR)'
"api answers: " + @($api | Where-Object { $_.textPayload -match 'timings' }).Count +
  "  quota(429/RESOURCE_EXHAUSTED): " + @($api | Where-Object { $_.textPayload -match 'RESOURCE_EXHAUSTED|UPSTREAM_QUOTA_EXHAUSTED|\b429\b' }).Count +
  "  errors: " + @($api | Where-Object { $_.severity -in 'ERROR', 'CRITICAL' }).Count +
  "  preload ready: " + @($api | Where-Object { $_.textPayload -match 'preload ready' }).Count +
  "  preload failed: " + @($api | Where-Object { $_.textPayload -match 'preload failed' }).Count
$oom = Read-Log 'resource.type="cloud_run_revision" AND textPayload:"Memory limit"' 50
"memory-limit events: $($oom.Count)"
# Instance starts (cold starts and restarts) from Cloud Run's system log.
$sys = Read-Log 'resource.type="cloud_run_revision" AND logName:"run.googleapis.com%2Fvarlog%2Fsystem" AND textPayload:"Starting new instance"' 200
($sys | Group-Object { $_.resource.labels.service_name } | ForEach-Object { "instance starts $($_.Name): $($_.Count)" }) -join "  "
# Requests the private API refused before the app (no invoker): 401/403 in its request log, by path.
$apiReq = Read-Log 'resource.type="cloud_run_revision" AND resource.labels.service_name="scholarlens-api" AND httpRequest.status>=100' 2000
"api requests: $($apiReq.Count)  refused (401/403): " + @($apiReq | Where-Object { [int]$_.httpRequest.status -in 401, 403 }).Count
$apiReq | Where-Object { [int]$_.httpRequest.status -in 401, 403 } | Group-Object { ([uri]$_.httpRequest.requestUrl).AbsolutePath } |
  ForEach-Object { "  refused $($_.Name): $($_.Count)" }

# 4. Access: the API must stay private, the web public.
foreach ($s in "scholarlens-api", "scholarlens-web") {
  $pol = gcloud run services get-iam-policy $s --project=$P --region=asia-southeast1 --format=json | ConvertFrom-Json
  $members = @($pol.bindings | Where-Object role -eq "roles/run.invoker" | ForEach-Object { $_.members })
  "$s invokers: " + ($members -join ", ")
}
"Cost: Billing > Reports, project $P, group by service (budget 800.000 VND/month, alerts 50/80/100 %)."
