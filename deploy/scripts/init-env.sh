#!/bin/bash
# Create deploy/.env.production with fresh random secrets. Run once, from the repository root:
#   deploy/scripts/init-env.sh api.example.com
# Refuses to overwrite an existing file: losing TOKEN_ENCRYPTION_KEY or the database
# passwords would lock you out of existing data.
set -euo pipefail

domain="${1:?usage: deploy/scripts/init-env.sh <domain>}"
target=deploy/.env.production

[ -e "$target" ] && { echo "$target already exists; not overwriting." >&2; exit 1; }
[[ "$domain" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "Domain looks wrong: $domain" >&2; exit 1; }

hex() { openssl rand -hex "$1"; }
key32() { openssl rand -base64 32 | tr '+/' '-_'; }

umask 077
sed -e "s|__DOMAIN__|$domain|g" \
    -e "s|__POSTGRES_PASSWORD__|$(hex 24)|g" \
    -e "s|__PERSONAL_AI_AGENT_APP_PASSWORD__|$(hex 24)|g" \
    -e "s|__JWT_SIGNING_KEY__|$(hex 48)|g" \
    -e "s|__TOKEN_ENCRYPTION_KEY__|$(key32)|g" \
    deploy/.env.production.example > "$target"

echo "Wrote $target (readable only by you)."
echo "Next: fill in SMTP_*, and GOOGLE_* if you use Google, then start the stack (docs/deploy.md)."
echo "Back up this file somewhere safe: without TOKEN_ENCRYPTION_KEY, stored Google access can't be read."
