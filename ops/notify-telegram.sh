#!/bin/sh
# Optional FORGE CI notification. Pass secrets through protected Actions variables.
set -eu

if [ -z "${ENGRAM_TELEGRAM_BOT_TOKEN:-}" ] || [ -z "${ENGRAM_TELEGRAM_CHAT_ID:-}" ]; then
  echo "Telegram notification skipped: configure ENGRAM_TELEGRAM_BOT_TOKEN and ENGRAM_TELEGRAM_CHAT_ID in FORGE secrets"
  exit 0
fi

printf '%s' "$ENGRAM_TELEGRAM_BOT_TOKEN" | grep -Eq '^[0-9]+:[A-Za-z0-9_-]+$' || {
  echo "Telegram bot token has an invalid format (value not shown)" >&2
  exit 1
}
printf '%s' "$ENGRAM_TELEGRAM_CHAT_ID" | grep -Eq '^-?[0-9]{1,20}$' || {
  echo "Telegram chat ID has an invalid format" >&2
  exit 1
}

: "${ENGRAM_RUN_KIND:?Set a public event type}"
: "${ENGRAM_RUN_STATUS:?Set the final job status}"
# Avoid sending untrusted/freeform inputs or secrets in operational messages.
case "$ENGRAM_RUN_STATUS" in
  success|failure|cancelled|skipped) ;;
  *) echo "Invalid job status" >&2; exit 1 ;;
esac
case "${ENGRAM_RELEASE:-}" in
  "") release="n/a" ;;
  *[!a-f0-9]*)
    echo "Invalid release SHA" >&2
    exit 1
    ;;
  *)
    [ "${#ENGRAM_RELEASE}" -eq 40 ] || { echo "Invalid release SHA length" >&2; exit 1; }
    release="$ENGRAM_RELEASE"
    ;;
esac

message="Engram FORGE: $ENGRAM_RUN_KIND
Status: $ENGRAM_RUN_STATUS
Release: $release"
# Link is set by trusted workflow metadata, not by user-supplied PR content.
if [ -n "${ENGRAM_RUN_URL:-}" ]; then
  message="$message
Actions: $ENGRAM_RUN_URL"
fi

# No verbose output and no response body. The bot token is not echoed or written to files.
curl --fail --silent --show-error --connect-timeout 5 --max-time 15 \
  --data-urlencode "chat_id=$ENGRAM_TELEGRAM_CHAT_ID" \
  --data-urlencode "text=$message" \
  --data-urlencode "disable_web_page_preview=true" \
  "https://api.telegram.org/bot$ENGRAM_TELEGRAM_BOT_TOKEN/sendMessage" >/dev/null
echo "Telegram notification request succeeded"
