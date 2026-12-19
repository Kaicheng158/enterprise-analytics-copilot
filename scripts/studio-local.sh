#!/usr/bin/env bash
# Allocate a fresh, loopback-only database. Never target a running UAT.
set -euo pipefail
cd "$(dirname "$0")/.."
python=analytics-agent-env/bin/python
test -x "$python"
mode=${1:-serve}
case "$mode" in
  serve|verify|verify-auth|baseline) ;;
  *) echo 'Usage: bash scripts/studio-local.sh [serve|verify|verify-auth]' >&2; exit 2 ;;
esac
if lsof -nP -iTCP:8816 -sTCP:LISTEN >/dev/null; then
  echo 'Port 8816 is busy. No service was stopped.' >&2
  exit 1
fi
image=$(awk '$1=="image:" && $2~/^pgvector\/pgvector:.*@sha256:/{print $2}' compose.yaml)
test -n "$image"
docker image inspect "$image" >/dev/null
export POSTGRES_HOST=127.0.0.1 POSTGRES_DB=postgres POSTGRES_USER=postgres
read -r POSTGRES_PASSWORD < <(openssl rand -hex 32)
export POSTGRES_PASSWORD
nonce=$(openssl rand -hex 16)
cid=$(docker run --rm -d --pull=never --label "eac.studio=$nonce" \
  -p 127.0.0.1::5432 -e POSTGRES_PASSWORD "$image")
cleanup() {
  if [[ "$(docker inspect -f '{{index .Config.Labels "eac.studio"}}' "$cid")" == "$nonce" ]]; then
    docker stop "$cid" >/dev/null
  fi
}
trap cleanup EXIT
endpoint=$(docker port "$cid" 5432/tcp)
[[ "$endpoint" =~ ^127\.0\.0\.1:([0-9]+)$ ]]
export POSTGRES_PORT="${BASH_REMATCH[1]}"
test "$POSTGRES_PORT" -gt 15432
for _ in {1..60}; do
  if docker exec "$cid" pg_isready -h 127.0.0.1 -U postgres >/dev/null; then break; fi
  sleep 1
done
docker exec "$cid" pg_isready -h 127.0.0.1 -U postgres >/dev/null
if [[ "$mode" == serve ]]; then
  "$python" -B -m scripts.studio_demo --serve-synthetic
elif [[ "$mode" == verify-auth || "$mode" == baseline ]]; then
  dir=$(mktemp -d)
  echo "A1 verification logs: $dir"
  "$python" -B -m scripts.verify_studio "${mode#verify-}" "$dir/auth.jsonl"
else
  dir=$(mktemp -d)
  echo "D1 verification logs: $dir"
  "$python" -B -m unittest tests.test_studio_focus
  node --test frontend/studio/tests/*.mjs
  "$python" -B -m scripts.verify_studio db "$dir/database.jsonl"
  "$python" -B -m scripts.verify_studio chrome "$dir/chrome.jsonl"
fi
