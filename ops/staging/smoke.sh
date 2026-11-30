#!/bin/sh
# Run inside the isolated staging VM, never against public production.
set -eu
BASE="${ENGRAM_STAGING_URL:-http://127.0.0.1:8080}"
case "$BASE" in
  http://127.0.0.1:*|http://localhost:*) ;;
  *) echo "Refusing non-loopback staging URL: use the staging VM's local gateway" >&2; exit 2 ;;
esac
BASE="${BASE%/}"

health="$(curl --fail --silent --show-error --max-time 15 "$BASE/health")"
printf '%s' "$health" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"' || {
  echo "Staging API health response was not OK" >&2
  exit 1
}
status="$(curl --silent --show-error --max-time 15 --output /dev/null --write-out '%{http_code}' "$BASE/")"
[ "$status" = 200 ] || { echo "Staging web returned HTTP $status" >&2; exit 1; }

echo "Staging smoke checks passed: API healthy, web HTTP 200"
