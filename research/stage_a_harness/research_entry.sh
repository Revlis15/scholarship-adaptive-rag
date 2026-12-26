#!/bin/bash
# GCP_RESEARCH_RP1 entry point (research profile only; the official /opt/entry.sh is unchanged).
# Usage: research_entry.sh <smoke|main>   (job env: RP_CONFIG_OBJECT, RP_CONFIG_GENERATION, RP_CONFIG_SHA256)
set -euo pipefail
PHASE="${1:?phase}"
case "$PHASE" in smoke|main) ;; *) echo "unknown phase $PHASE" >&2; exit 2 ;; esac
export WORK=/work
mkdir -p "$WORK"
chown -R research "$WORK"
install -d -o postgres -m 700 "$WORK/pgdata" "$WORK/pglog"
pw="$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
install -o postgres -m 600 /dev/null "$WORK/.pgpw"; printf '%s' "$pw" > "$WORK/.pgpw"
gosu postgres initdb -D "$WORK/pgdata" -U postgres -E UTF8 --locale=en_US.utf8 \
  --auth-local=scram-sha-256 --auth-host=scram-sha-256 --pwfile="$WORK/.pgpw" > "$WORK/initdb.log"
rm -f "$WORK/.pgpw"
gosu postgres pg_ctl -D "$WORK/pgdata" -w -l "$WORK/pglog/pg.log" -o "-c listen_addresses=127.0.0.1 -c port=5432" start > /dev/null
trap 'gosu postgres pg_ctl -D "$WORK/pgdata" -m fast stop > /dev/null 2>&1 || true' EXIT
gosu research env RP_PHASE="$PHASE" WORK="$WORK" PATH="$PATH" \
  SARAG_TEST_RAG_ADMIN_URL="postgresql://postgres:${pw}@127.0.0.1:5432/postgres" PGPASSWORD="$pw" \
  /app/.venv/bin/python /opt/harness/research_rp.py job
