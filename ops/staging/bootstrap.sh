#!/bin/sh
# Run ONCE on a newly provisioned dedicated staging VM, not Blackwall/production.
# Needs root, Docker Compose, Git, curl, python3, flock and OpenSSH server.
set -eu
root=/srv/engram-staging/Engram
if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root inside a new staging VM" >&2; exit 2
fi
if [ "${ENGRAM_STAGING_CONFIRM_ISOLATED_VM:-}" != "yes" ]; then
  echo "Refusing: set ENGRAM_STAGING_CONFIRM_ISOLATED_VM=yes only after verifying this is a separate VM." >&2
  exit 2
fi
if [ "$(readlink -f "$PWD")" != "$root" ] || [ ! -d .git ] || [ ! -f .env.example ]; then
  echo "Clone Engram into $root before running this command" >&2; exit 2
fi
if [ -e .env ]; then
  echo "Existing .env detected; refusing to replace possibly sensitive credentials" >&2; exit 2
fi
if [ -d secrets ] && [ -n "$(find secrets -type f -print -quit)" ]; then
  echo "Nonempty secrets/ directory; stage must start with no copied credentials" >&2; exit 2
fi
for cmd in docker git curl python3 flock; do
  command -v "$cmd" >/dev/null || { echo "Missing $cmd" >&2; exit 2; }
done
docker compose version >/dev/null || exit 2
install -d -m 700 secrets /var/lib/engram-staging /etc/engram-staging
python3 - <<'PY'
from pathlib import Path
from secrets import token_hex

example = Path(".env.example")
items = {}
for line in example.read_text().splitlines():
    if line and not line.lstrip().startswith("#") and "=" in line:
        key, value = line.split("=", 1)
        items[key] = value
pg = token_hex(32)
redis = token_hex(32)
minio = token_hex(32)
items.update({
    "PUBLIC_HOST": "localhost",
    "PUBLIC_ORIGIN": "http://127.0.0.1:8080",
    "COOKIE_SECURE": "false",
    "TRUSTED_PROXY_CIDRS": "",
    "POSTGRES_DB": "engram_stage",
    "POSTGRES_USER": "engram_stage",
    "POSTGRES_PASSWORD": pg,
    "DATABASE_URL": f"postgresql://engram_stage:{pg}@db:5432/engram_stage",
    "REDIS_PASSWORD": redis,
    "REDIS_URL": f"redis://:{redis}@redis:6379/0",
    "MINIO_ROOT_USER": "engram_stage",
    "MINIO_ROOT_PASSWORD": minio,
    "MINIO_ACCESS_KEY": "engram_stage",
    "MINIO_SECRET_KEY": minio,
    "MINIO_BUCKET": "engram_stage",
    "BACKUP_ENCRYPTION_PASSWORD": token_hex(32),
    "DR_OFFSITE_REMOTE": "",
    "DR_RESTORE_TEST_ENABLED": "false",
    "OAUTH_DCR_ENABLED": "false",
    "GITHUB_APP_ID": "",
    "GITHUB_WEBHOOK_SECRET": "",
    "GOOGLE_OAUTH_CLIENT_ID": "",
    "GOOGLE_OAUTH_CLIENT_SECRET": "",
    "GOOGLE_CALENDAR_CLIENT_ID": "",
    "GOOGLE_CALENDAR_CLIENT_SECRET": "",
    "GOOGLE_TOKEN_ENCRYPTION_KEY": "",
    "TELEGRAM_BOT_TOKEN": "",
})
with Path(".env").open("x") as f:
    f.write("# STAGING ONLY. Never copy production credentials or data here.\n")
    for key, value in items.items():
        f.write(f"{key}={value}\n")
Path(".env").chmod(0o600)
PY
printf 'ENGRAM_STAGING_VM=1\n' > /etc/engram-staging-only
chmod 600 /etc/engram-staging-only
install -o root -g root -m 0755 ops/staging/deploy.sh /usr/local/sbin/engram-staging-deploy
install -o root -g root -m 0755 ops/staging/ssh-gateway.sh /usr/local/sbin/engram-staging-ssh-gateway
if ! id engram-stage-deploy >/dev/null 2>&1; then
  useradd --create-home --shell /bin/sh engram-stage-deploy
fi
install -d -o engram-stage-deploy -g engram-stage-deploy -m 0700 /home/engram-stage-deploy/.ssh
# Privileged script validates exact SHA, staging-only marker and protected paths.
printf '%s\n' 'engram-stage-deploy ALL=(root) NOPASSWD: /usr/local/sbin/engram-staging-deploy *' > /etc/sudoers.d/engram-staging
chmod 440 /etc/sudoers.d/engram-staging
visudo -c -f /etc/sudoers.d/engram-staging >/dev/null
echo "Staging credentials created and scripts installed."
echo "Next: create an independent read-only Forgejo registry credential in /etc/engram-staging/registry.env,"
echo "and install the dedicated Calisto public SSH key as a restricted authorized_keys entry."
