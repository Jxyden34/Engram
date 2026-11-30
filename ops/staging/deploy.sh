#!/bin/bash
# Only for the dedicated staging VM. Installed root-owned outside the repo.
set -Eeuo pipefail
umask 077
sha="${1:-}"
[[ "$#" -eq 1 && "$sha" =~ ^[a-f0-9]{40}$ ]] || { echo "Invalid SHA" >&2; exit 2; }
[[ "$(id -u)" -eq 0 ]] || { echo "Must run as root" >&2; exit 2; }
[[ "$(cat /etc/engram-staging-only 2>/dev/null || :)" == "ENGRAM_STAGING_VM=1" ]] || {
  echo "Not an approved dedicated staging VM" >&2; exit 2;
}
repo=/srv/engram-staging/Engram
[[ -d "$repo/.git" && "$(readlink -f "$repo")" == "$repo" ]] || {
  echo "Wrong staging checkout" >&2; exit 2;
}
cd "$repo"
[[ ! -L .env && -f .env && "$(stat -c %a .env)" == "600" ]] || {
  echo "Missing secure staging .env" >&2; exit 2;
}
[[ "$(git remote get-url origin)" == "https://github.com/Jxyden34/Engram.git" ]] || {
  echo "Unexpected Git origin" >&2; exit 2;
}
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || {
  echo "Staging checkout contains modified tracked files" >&2; exit 2;
}
# Refuse accidental credential reuse or off-site/connector side effects.
if grep -Eq '^(TELEGRAM_BOT_TOKEN|GITHUB_APP_ID|GITHUB_WEBHOOK_SECRET|GOOGLE_OAUTH_CLIENT_ID|GOOGLE_OAUTH_CLIENT_SECRET|GOOGLE_CALENDAR_CLIENT_ID|GOOGLE_CALENDAR_CLIENT_SECRET|DR_OFFSITE_REMOTE)=[^[:space:]]' .env; then
  echo "Stage has forbidden external integrations configured" >&2; exit 2
fi
[[ -f /etc/engram-staging/registry.env && ! -L /etc/engram-staging/registry.env ]] || {
  echo "Dedicated registry credential missing" >&2; exit 2
}
[[ "$(stat -c %a /etc/engram-staging/registry.env)" == 600 ]] || {
  echo "Registry credential permissions must be 600" >&2; exit 2;
}
# This file must be root-owned, never part of the repo.
[[ "$(stat -c %u /etc/engram-staging/registry.env)" == 0 ]] || exit 2
# shellcheck disable=SC1091
source /etc/engram-staging/registry.env
[[ -n "${STAGING_REGISTRY_USER:-}" && -n "${STAGING_REGISTRY_TOKEN:-}" ]] || exit 2
export DOCKER_CONFIG=/var/lib/engram-staging/docker-config
install -d -m 700 "$DOCKER_CONFIG"
install -d -m 700 /var/lib/engram-staging
exec 9>/var/lib/engram-staging/deploy.lock
flock -n 9 || { echo "Another staging deployment is running" >&2; exit 1; }

# Exact commit must be in the public upstream main history.
git fetch --quiet --no-tags origin main
git cat-file -e "$sha^{commit}"
git merge-base --is-ancestor "$sha" origin/main || {
  echo "Refusing non-main staging commit" >&2; exit 2;
}
previous=""
if [[ -f /var/lib/engram-staging/current-sha ]]; then
  previous="$(cat /var/lib/engram-staging/current-sha)"
fi
if [[ -n "$previous" && "$previous" != "$sha" ]]; then
  [[ "$previous" =~ ^[a-f0-9]{40}$ ]] || { echo "Invalid saved staging state" >&2; exit 2; }
  if ! git diff --quiet "$previous" "$sha" -- db/init.sql db/migrations; then
    echo "Database migration changed. Manual staging migration review required before rollout." >&2
    exit 1
  fi
fi

printf '%s' "$STAGING_REGISTRY_TOKEN" | docker login git.hindley.tech \
  --username "$STAGING_REGISTRY_USER" --password-stdin >/dev/null
unset STAGING_REGISTRY_TOKEN
unset COMPOSE_PROFILES
export ENGRAM_RELEASE_SHA="$sha"
compose=(docker compose -p engram-staging -f docker-compose.yml -f ops/staging/images.yml)
git checkout --quiet --detach "$sha"
[[ -f ops/staging/smoke.sh && -f ops/staging/images.yml ]] || {
  echo "Commit lacks staging manifests" >&2; exit 2;
}

# First deploy builds staging-only helper, never copies data from Blackwall.
"${compose[@]}" config --quiet
"${compose[@]}" build minio-init
"${compose[@]}" pull api web worker
"${compose[@]}" up -d --no-build --remove-orphans --wait --wait-timeout 180
sh ops/staging/smoke.sh
printf '%s\n' "$sha" > /var/lib/engram-staging/current-sha.tmp
mv /var/lib/engram-staging/current-sha.tmp /var/lib/engram-staging/current-sha
date -u '+%Y-%m-%dT%H:%M:%SZ' > /var/lib/engram-staging/verified-at
echo "STAGING VERIFIED $sha"
