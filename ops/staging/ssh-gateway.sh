#!/bin/sh
# AuthorizedKeys forced command. No interactive shell, tunnels or arbitrary commands.
set -efu
command="${SSH_ORIGINAL_COMMAND:-}"
# Deliberate splitting of a two-word, tightly validated SSH_ORIGINAL_COMMAND.
# shellcheck disable=SC2086
set -- $command
[ "$#" -eq 2 ] && [ "$1" = deploy ] || {
  echo "Only deploy <40-hex-SHA> is allowed" >&2; exit 2;
}
printf '%s' "$2" | grep -Eq '^[a-f0-9]{40}$' || {
  echo "Invalid deployment SHA" >&2; exit 2;
}
exec sudo -n /usr/local/sbin/engram-staging-deploy "$2"
