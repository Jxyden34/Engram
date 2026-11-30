#!/bin/sh
# Read-only stage health checks. Must be run on the dedicated staging VM.
set -eu
: "${ENGRAM_RELEASE_SHA:?Set exact SHA}"
printf '%s' "$ENGRAM_RELEASE_SHA" | grep -Eq '^[a-f0-9]{40}$' || { echo "Invalid staging SHA" >&2; exit 2; }
[ "$(cat /etc/engram-staging-only 2>/dev/null)" = "ENGRAM_STAGING_VM=1" ] || {
  echo "Refusing: no dedicated staging VM marker" >&2; exit 2;
}
base="${ENGRAM_STAGING_URL:-http://127.0.0.1:8080}"
[ "$base" = "http://127.0.0.1:8080" ] || {
  echo "Refusing non-local staging health URL" >&2; exit 2;
}
for service in api web worker; do
  name="engram-staging-$service-1"
  image="$(docker inspect --format '{{.Config.Image}}' "$name")" || exit 1
  running="$(docker inspect --format '{{.State.Running}}' "$name")" || exit 1
  [ "$running" = "true" ] || { echo "Staging $service stopped" >&2; exit 1; }
  case "$image" in
    git.hindley.tech/jxyden34/engram-*:forge-"$ENGRAM_RELEASE_SHA") ;;
    *) echo "Staging $service running wrong image" >&2; exit 1 ;;
  esac
done
for disabled in connector-scheduler db-backup object-backup dr-monitor; do
  name="engram-staging-$disabled-1"
  if docker inspect --format '{{.State.Running}}' "$name" 2>/dev/null | grep -qx true; then
    echo "Unsafe staging component is running: $disabled" >&2
    exit 1
  fi
done

# Validate scheduler code can import without running its outbound polling loop.
docker exec engram-staging-api-1 python -c \
  'from app.connector_scheduler import main; assert callable(main)' >/dev/null || {
  echo "Staging scheduler module failed import smoke" >&2
  exit 1
}
for component in db redis minio; do
  container="engram-staging-$component-1"
  state="$(docker inspect --format '{{.State.Health.Status}}' "$container")" || exit 1
  [ "$state" = healthy ] || {
    echo "Staging dependency not healthy: $component" >&2
    exit 1
  }
done

health="$(curl --fail --silent --show-error --max-time 10 "$base/health")"
printf '%s' "$health" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"' || {
  echo "Staging API not healthy" >&2; exit 1;
}
status="$(curl --silent --show-error --max-time 10 --output /dev/null --write-out '%{http_code}' "$base/")"
[ "$status" = "200" ] || { echo "Staging web HTTP $status" >&2; exit 1; }
api_health="$(docker inspect --format '{{.State.Health.Status}}' engram-staging-api-1)" || exit 1
[ "$api_health" = "healthy" ] || { echo "Stage API container not healthy" >&2; exit 1; }
echo "Staging smoke PASS: exact SHA, API, web and unsafe-service isolation"
