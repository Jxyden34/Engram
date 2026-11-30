#!/bin/sh
# Run inside the isolated staging VM, never against public production.
set -eu
BASE="${ENGRAM_STAGING_URL:-http://127.0.0.1:8080}"
case "$BASE" in
  http://127.0.0.1:*|http://localhost:*) ;;
  *) echo "Refusing non-loopback staging URL: use the staging VM's local gateway" >&2; exit 2 ;;
esac
BASE="${BASE%/}"

# Prevent a false-positive against Blackwall's production loopback gateway.
: "${ENGRAM_RELEASE_SHA:?Set the exact validated staging commit SHA}"
printf '%s' "$ENGRAM_RELEASE_SHA" | grep -Eq '^[0-9a-f]{40}health="$(curl --fail --silent --show-error --max-time 15 "$BASE/health")"
printf '%s' "$health" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"' || {
  echo "Staging API health response was not OK" >&2
  exit 1
}
status="$(curl --silent --show-error --max-time 15 --output /dev/null --write-out '%{http_code}' "$BASE/")"
[ "$status" = 200 ] || { echo "Staging web returned HTTP $status" >&2; exit 1; }

echo "Staging smoke checks passed: API healthy, web HTTP 200"
 || {
  echo "Invalid staging release SHA" >&2; exit 2;
}
for service in api web worker connector-scheduler; do
  container="engram-staging-$service-1"
  image="$(docker inspect --format '{{.Config.Image}}' "$container")" || {
    echo "Missing isolated staging container: $container" >&2; exit 1;
  }
  running="$(docker inspect --format '{{.State.Running}}' "$container")"
  [ "$running" = true ] || { echo "Staging $service is not running" >&2; exit 1; }
  case "$image" in
    *:forge-"$ENGRAM_RELEASE_SHA") ;;
    *) echo "Staging $service image does not match release" >&2; exit 1 ;;
  esac
done

health="$(curl --fail --silent --show-error --max-time 15 "$BASE/health")"
printf '%s' "$health" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"' || {
  echo "Staging API health response was not OK" >&2
  exit 1
}
status="$(curl --silent --show-error --max-time 15 --output /dev/null --write-out '%{http_code}' "$BASE/")"
[ "$status" = 200 ] || { echo "Staging web returned HTTP $status" >&2; exit 1; }

echo "Staging smoke checks passed: API healthy, web HTTP 200"
