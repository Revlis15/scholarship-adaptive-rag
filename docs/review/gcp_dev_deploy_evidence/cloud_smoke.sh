#!/usr/bin/env bash
# Cloud smoke of the private dev services. The caller's identity token (owner, roles/run.invoker via
# owner) goes in X-Serverless-Authorization; it is held in a variable and never printed.
set -u
G="gcloud --account=nguyenxnghia151@gmail.com --project=scholarlens-dev --quiet"
WEB=https://scholarlens-web-799956999127.asia-southeast1.run.app
API=https://scholarlens-api-799956999127.asia-southeast1.run.app
TOK=$($G auth print-identity-token 2>/dev/null)
AUTH="X-Serverless-Authorization: Bearer $TOK"
check() { # name, want, curl args...
  local name=$1 want=$2; shift 2
  local out code body t
  out=$(curl -s -w '\n%{http_code} %{time_total}' "$@"); t=${out##* }; out=${out% *}; code=${out##*$'\n'}; body=${out%$'\n'*}
  printf '%-52s %s (want %s) %-4s %5.0f ms  %s\n' "$name" "$code" "$want" "$( [ "$code" = "$want" ] && echo PASS || echo FAIL)" "$(awk -v t="$t" 'BEGIN{print t*1000}')" "$(printf '%s' "$body" | tr -d '\n' | head -c 110)"
}
J='-H content-type:application/json'
echo "== private ingress (no token)"
check "web GET /api/health without token" 403 $WEB/api/health
check "api GET /health without token" 403 $API/health
echo "== web (token)"
check "web GET /api/health" 200 -H "$AUTH" $WEB/api/health
check "web GET /api/health (warm)" 200 -H "$AUTH" $WEB/api/health
check "web GET / guest: publication gate page" 200 -H "$AUTH" $WEB/
curl -s -H "$AUTH" $WEB/ | grep -q "Bản công khai đang chờ phê duyệt" && echo "  gate text present: PASS" || echo "  gate text present: FAIL"
curl -s -D - -o /dev/null -H "$AUTH" $WEB/ | tr -d '\r' | grep -iE '^(content-security-policy|x-frame-options|x-content-type-options|strict-transport-security):' | cut -c1-90 | sed 's/^/  /'
curl -s -D - -o /dev/null -H "$AUTH" $WEB/ | tr -d '\r' | grep -qi '^x-powered-by' && echo "  x-powered-by: FAIL" || echo "  no x-powered-by: PASS"
check "web GET /api/auth/providers" 200 -H "$AUTH" $WEB/api/auth/providers
check "web POST /api/chat guest (no Gemini key yet)" 503 -H "$AUTH" -X POST -H "Origin: $WEB" $J -d '{"message":"Học bổng Nhật Bản?"}' $WEB/api/chat
check "web POST /api/chat cross-origin" 403 -H "$AUTH" -X POST -H "Origin: https://evil.example" $J -d '{"message":"x"}' $WEB/api/chat
check "web POST /api/chat extra field" 422 -H "$AUTH" -X POST -H "Origin: $WEB" $J -d '{"message":"x","model":"other"}' $WEB/api/chat
check "web GET /api/threads anonymous" 401 -H "$AUTH" $WEB/api/threads
check "web GET /api/saved anonymous" 401 -H "$AUTH" $WEB/api/saved
check "web GET /api/account anonymous" 405 -H "$AUTH" $WEB/api/account
check "web POST /api/ask anonymous" 401 -H "$AUTH" -X POST -H "Origin: $WEB" $J -d '{"query":"x"}' $WEB/api/ask
echo "== api (token)"
check "api GET /health" 200 -H "$AUTH" $API/health
check "api GET /ready" 200 -H "$AUTH" $API/ready
check "api GET /healthz (path ending in z)" 404 -H "$AUTH" $API/healthz
check "api POST /api/v1/ask (demo disabled)" 404 -H "$AUTH" -X POST $J -d '{"query":"x"}' $API/api/v1/ask
