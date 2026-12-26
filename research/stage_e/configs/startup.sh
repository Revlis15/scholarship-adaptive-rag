#!/bin/bash
# SL26-RP1-STAGEC-CPU-PILOT-VM-V1 (COS startup script). Autonomous, no inbound access: reads its plan from instance
# metadata, pulls the pinned vLLM CPU image through the Artifact Registry Docker Hub proxy (Private Google Access),
# runs the harness in containers, uploads every log/receipt to GCS (create-only) and powers the VM off. The VM is also
# created with --max-run-duration + DELETE, so it cannot outlive its budget even if this script hangs.
set -u
T0=$(date +%s)
MD=http://metadata.google.internal/computeMetadata/v1
attr() { curl -sf -H Metadata-Flavor:Google "$MD/instance/attributes/$1"; }
W=/mnt/stateful_partition/stagec
mkdir -p "$W/logs" "$W/runs" "$W/models"
LOG="$W/logs/orchestrator.log"
exec > >(tee -a "$LOG") 2>&1
say() { echo "STAGEC $(date -u +%FT%TZ) +$(( $(date +%s) - T0 ))s $*"; }
BUCKET=scholarlens-dev-research-sl26
PREFIX=$(attr stagec-run-prefix)
IMAGE=$(attr stagec-image)
PLAN=$(attr stagec-plan)
SOFT_MIN=$(attr stagec-soft-minutes)
DEADLINE=$(( T0 + SOFT_MIN * 60 ))
tok() { curl -sf -H Metadata-Flavor:Google "$MD/instance/service-accounts/default/token" | sed -E 's/.*"access_token":"([^"]+)".*/\1/'; }
put() {  # put <local file> <object name relative to PREFIX>; create-only
  local name; name=$(printf %s "$PREFIX$2" | sed 's|/|%2F|g')
  local code; code=$(curl -s -o /dev/null -w "%{http_code}" -X POST -H "Authorization: Bearer $(tok)" \
    -H "Content-Type: application/octet-stream" --data-binary @"$1" \
    "https://storage.googleapis.com/upload/storage/v1/b/$BUCKET/o?uploadType=media&ifGenerationMatch=0&name=$name")
  say "upload $2 http=$code"
}
left() { echo $(( DEADLINE - $(date +%s) )); }
finish() {
  say "FINISH $1"
  kill "$MEMPID" 2>/dev/null
  tar czf "$W/logs/runs.tgz" -C "$W" runs logs/mem.tsv 2>/dev/null
  put "$W/logs/runs.tgz" "vm/runs.$1.$T0.tgz"
  put "$W/logs/mem.tsv" "vm/mem.$T0.tsv"
  put "$LOG" "vm/orchestrator.$1.$T0.log"
  sync
  poweroff
  exit 0
}
say "start plan=[$PLAN] soft_minutes=$SOFT_MIN prefix=$PREFIX"

# host memory / disk every 5 s: epoch used_MiB available_MiB stateful_used_MiB
( while true; do echo "$(date +%s) $(free -m | awk '/Mem:/{print $3, $7}') $(df -m /mnt/stateful_partition | awk 'NR==2{print $3}')"; sleep 5; done ) > "$W/logs/mem.tsv" &
MEMPID=$!

# 1. bundle (scripts + configs), exact generation, SHA-256 checked
B_OBJ=$(attr stagec-bundle-object); B_GEN=$(attr stagec-bundle-generation); B_SHA=$(attr stagec-bundle-sha256)
curl -sf -H "Authorization: Bearer $(tok)" -o "$W/bundle.tgz" \
  "https://storage.googleapis.com/storage/v1/b/$BUCKET/o/$(printf %s "$B_OBJ" | sed 's|/|%2F|g')?alt=media&generation=$B_GEN" || finish BUNDLE_DOWNLOAD_FAILED
[ "$(sha256sum "$W/bundle.tgz" | cut -d' ' -f1)" = "$B_SHA" ] || finish BUNDLE_SHA_MISMATCH
mkdir -p "$W/bundle" && tar xzf "$W/bundle.tgz" -C "$W/bundle" || finish BUNDLE_EXTRACT_FAILED
say "bundle ok sha=$B_SHA"

# 2. image through the Artifact Registry Docker Hub proxy over Private Google Access. dockerd cannot reach the registry
#    from this VPC (no public egress), so the manifest and every blob are fetched with curl via the PGA VIP, each checked
#    against its SHA-256 (manifest digest = pinned digest), then assembled into a docker-load archive.
grep -q "docker.pkg.dev" /etc/hosts || echo "199.36.153.8 asia-southeast1-docker.pkg.dev" >> /etc/hosts
REG="https://asia-southeast1-docker.pkg.dev/v2/scholarlens-dev/dockerhub-proxy/vllm/vllm-openai-cpu"
DG=${IMAGE##*@}
IMG_LOCAL="stagec/vllm-openai-cpu:v0.34.0"
pull_manual() {
  local D="$W/img"; rm -rf "$D"; mkdir -p "$D"
  curl -sf -H "Authorization: Bearer $(tok)" -H "Accept: application/vnd.docker.distribution.manifest.v2+json" \
    "$REG/manifests/$DG" -o "$D/manifest.raw" || { say "manifest download failed"; return 1; }
  [ "sha256:$(sha256sum "$D/manifest.raw" | cut -d' ' -f1)" = "$DG" ] || { say "manifest digest mismatch"; return 1; }
  local ds cfg layers L="" d h
  ds=$(grep -o 'sha256:[0-9a-f]\{64\}' "$D/manifest.raw"); cfg=$(echo "$ds" | head -1); layers=$(echo "$ds" | tail -n +2)
  for d in $ds; do
    h=${d#sha256:}
    curl -sfL -H "Authorization: Bearer $(tok)" "$REG/blobs/$d" -o "$D/$h.blob" || { say "blob $h download failed"; return 1; }
    [ "$(sha256sum "$D/$h.blob" | cut -d' ' -f1)" = "$h" ] || { say "blob $h sha256 mismatch"; return 1; }
  done
  mv "$D/${cfg#sha256:}.blob" "$D/${cfg#sha256:}.json"
  for d in $layers; do L="$L\"${d#sha256:}.blob\","; done
  echo "[{\"Config\":\"${cfg#sha256:}.json\",\"RepoTags\":[\"$IMG_LOCAL\"],\"Layers\":[${L%,}]}]" > "$D/manifest.json"
  say "manifest ok, $(echo "$layers" | wc -l) layers verified, $(du -sm "$D" | cut -f1) MiB"
  (cd "$D" && tar cf - manifest.json "${cfg#sha256:}.json" *.blob) | docker load | sed 's/^/docker-load: /'
  docker image inspect "$IMG_LOCAL" >/dev/null 2>&1 || { say "image not present after load"; return 1; }
  [ "$(docker image inspect --format '{{.Id}}' "$IMG_LOCAL")" = "$cfg" ] || return 1
  say "loaded id=$(docker image inspect --format '{{.Id}}' "$IMG_LOCAL") config=$cfg (blobs verified individually)"
  rm -rf "$D"
}
TP=$(date +%s)
pull_manual || finish IMAGE_FETCH_FAILED
say "image $DG loaded as $IMG_LOCAL in $(( $(date +%s) - TP ))s"
{
  grep -m1 "model name" /proc/cpuinfo; echo "flags: $(grep -m1 '^flags' /proc/cpuinfo | tr ' ' '\n' | grep -E '^(avx512|amx|avx2)' | sort | tr '\n' ' ')"
  echo "nproc=$(nproc)"; free -m; df -m /mnt/stateful_partition; uname -a
  echo "image_ref=$IMAGE"; docker image inspect --format 'local={{index .RepoTags 0}} id={{.Id}} created={{.Created}} size={{.Size}}' "$IMG_LOCAL"
  curl -sf -H Metadata-Flavor:Google "$MD/instance/machine-type"; echo; curl -sf -H Metadata-Flavor:Google "$MD/instance/zone"; echo
} > "$W/logs/vm_env.txt" 2>&1
put "$W/logs/vm_env.txt" "vm/vm_env.$T0.txt"

cfgsha() { grep " $1.json\$" "$W/bundle/configs/CONFIG_SHA256SUMS.txt" | cut -d' ' -f1; }

start_c() {  # start_c <name> <arm> <script> <args...>   (detached container)
  local name=$1 arm=$2 script=$3; shift 3
  docker rm -f "sc-$name" >/dev/null 2>&1
  docker run -d --name "sc-$name" --network host --shm-size 16g --cap-add SYS_NICE --security-opt seccomp=unconfined \
    -v "$W:/work" -e CONFIG_PATH="/work/bundle/configs/$arm.json" -e CONFIG_SHA256="$(cfgsha "$arm")" \
    -e STAGEC_WORK="/work/models/$arm" -e RUN_DIR="/work/runs/$arm" -e DEADLINE_EPOCH="$DEADLINE" -e IMAGE_REF="$IMAGE" \
    -e VLLM_CPU_KVCACHE_SPACE=8 -e VLLM_CPU_OMP_THREADS_BIND=auto -e HF_HUB_OFFLINE=1 -e TRANSFORMERS_OFFLINE=1 \
    -e VLLM_NO_USAGE_STATS=1 -e DO_NOT_TRACK=1 -e VLLM_ALLOW_INSECURE_SERIALIZATION=1 -e PYTHONUNBUFFERED=1 \
    -e PYTHONPATH=/work/bundle/scripts \
    --entrypoint python3 "$IMG_LOCAL" "/work/bundle/scripts/$script" "$@" >/dev/null
}
end_c() {  # end_c <name>: collect logs, remove, upload; echo exit code
  local name=$1 rc
  rc=$(docker inspect --format '{{.State.ExitCode}}' "sc-$name" 2>/dev/null || echo 255)
  docker logs "sc-$name" > "$W/logs/$name.log" 2>&1
  docker rm -f "sc-$name" >/dev/null 2>&1
  put "$W/logs/$name.log" "logs/$name.log" >/dev/null
  echo "$rc"
}
run_c() {  # run_c <name> <cap_seconds> <arm> <script> <args...>; waits, kills at cap or soft deadline
  local name=$1 cap=$2; shift 2
  local l; l=$(left); [ "$l" -lt "$cap" ] && cap=$l
  if [ "$cap" -lt 60 ]; then say "$name SKIPPED_DEADLINE"; return 124; fi
  local ts; ts=$(date +%s)
  start_c "$name" "$@" || return 125
  say "$name started after $(( $(date +%s) - ts ))s"
  (while docker top "sc-$name" -eo pid,rss,comm >> "$W/logs/mem.tsv" 2>/dev/null; do echo "sample $(date +%s)" >> "$W/logs/mem.tsv"; sleep 15; done) &
  if ! timeout "$cap" docker wait "sc-$name" >/dev/null; then docker kill "sc-$name" >/dev/null 2>&1; say "$name KILLED_AT_CAP ${cap}s"; fi
  local rc; rc=$(end_c "$name")
  say "$name rc=$rc wall=$(( $(date +%s) - ts ))s"
  return "$rc"
}

for arm in $PLAN; do
  case "$arm" in E-G021|E-G023|E-G024|E-G001|E-G002|E-G003|E-G005) ;; *) finish INVALID_ARM ;; esac
  [ "$(left)" -gt 900 ] || finish DEADLINE
  # Same pinned weights for every arm: move them once, the stage step re-hashes every file.
  mkdir -p "$W/models/$arm"
  for prev in "$W"/models/E-*; do [ "$prev" != "$W/models/$arm" ] && [ -d "$prev/model" ] && mv "$prev/model" "$W/models/$arm/model"; done
  run_c "stage-$arm-$T0" 900 "$arm" stage_e_gen.py stage || finish STAGE_FAILED
  run_c "run-$arm-$T0" "$(left)" "$arm" stage_e_gen.py run || finish GENERATION_FAILED
  [ "$(free -m | awk '/Mem:/{print $7}')" -gt 48000 ] || finish MEMORY_NOT_RECOVERED
  say "$arm complete, $(left)s remaining, est USD $(awk -v s=$(( $(date +%s) - T0 )) 'BEGIN{print s*0.676/3600}')"
done
finish COMPLETE
