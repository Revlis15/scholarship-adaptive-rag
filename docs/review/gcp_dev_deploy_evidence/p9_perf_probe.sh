#!/usr/bin/env bash
# Phase 9 light performance probe of the private web service (no load test): sequential latency of
# the home page and the health route, and one burst of 10 concurrent home requests. The caller's
# Google identity token goes in a header only and is never printed.
# usage: p9_perf_probe.sh <label>
LABEL=${1:-run}
URL=https://scholarlens-web-799956999127.asia-southeast1.run.app
TOKEN=$(gcloud --account=nguyenxnghia151@gmail.com auth print-identity-token 2>/dev/null)
H="Authorization: Bearer $TOKEN"
pct() { sort -n | awk -v p="$1" '{a[NR]=$1} END {i=int(NR*p+0.999); if(i<1)i=1; printf "%.0f", a[i]*1000}'; }
first=$(curl -s -o /dev/null -w '%{http_code} %{time_total}' -H "$H" "$URL/")
echo "{\"label\":\"$LABEL\",\"first_home\":\"$first\"}"
for path in / /api/health; do
  t=$(for i in $(seq 1 20); do curl -s -o /dev/null -w '%{time_total}\n' -H "$H" "$URL$path"; done)
  echo "{\"label\":\"$LABEL\",\"path\":\"$path\",\"n\":20,\"p50_ms\":$(echo "$t" | pct 0.5),\"p95_ms\":$(echo "$t" | pct 0.95),\"max_ms\":$(echo "$t" | pct 1.0)}"
done
start=$(date +%s%3N)
codes=$(for i in $(seq 1 10); do curl -s -o /dev/null -w '%{http_code}\n' -H "$H" "$URL/" & done; wait)
end=$(date +%s%3N)
echo "{\"label\":\"$LABEL\",\"concurrent\":10,\"wall_ms\":$((end-start)),\"codes\":\"$(echo $codes | tr ' ' ',')\"}"
