#!/bin/sh
# Staging VM maintenance only. Never call from Blackwall production.
set -eu
[ "$(id -u)" -eq 0 ] || { echo "Run as root on staging VM" >&2; exit 2; }
[ "$(cat /etc/engram-staging-only 2>/dev/null)" = "ENGRAM_STAGING_VM=1" ] || {
  echo "Not a staging VM" >&2; exit 2;
}
root=/srv/engram-staging/Engram
[ "$(readlink -f "$root")" = "$root" ] && [ -f "$root/ops/staging/images.yml" ] || {
  echo "Staging checkout not found" >&2; exit 2;
}
cd "$root"
unset COMPOSE_PROFILES
ENGRAM_RELEASE_SHA="$(cat /var/lib/engram-staging/current-sha 2>/dev/null || printf '%040d' 0)"
export ENGRAM_RELEASE_SHA
printf '%s' "$ENGRAM_RELEASE_SHA" | grep -Eq '^[0-9a-f]{40}$' || exit 2
case "${1:-}" in
  --prune-old-images)
    # Removes unused dangling images only, never running image tags or volumes.
    docker image prune --force --filter until=336h
    ;;
  --reset-stage-volumes)
    if [ "${ENGRAM_STAGING_CONFIRM_RESET:-}" != "delete-staging-only" ]; then
      echo "Set ENGRAM_STAGING_CONFIRM_RESET=delete-staging-only to destroy ONLY staging volumes" >&2
      exit 2
    fi
    docker compose -p engram-staging -f docker-compose.yml -f ops/staging/images.yml down --volumes --remove-orphans
    rm -f /var/lib/engram-staging/current-sha /var/lib/engram-staging/verified-at
    echo "Destroyed stage-only Compose volumes; production untouched."
    ;;
  *)
    echo "Usage: sudo sh ops/staging/cleanup.sh --prune-old-images" >&2
    echo "or: sudo ENGRAM_STAGING_CONFIRM_RESET=delete-staging-only sh ops/staging/cleanup.sh --reset-stage-volumes" >&2
    exit 2
    ;;
esac
