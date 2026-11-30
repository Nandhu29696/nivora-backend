#!/bin/bash
# Restore a backup into the production database. Run from the repository root:
#   deploy/scripts/restore.sh deploy/backups/personal-ai-agent-20261130-030000.dump
# Stops the API and worker, replaces every table with the backup, then starts them again.
set -euo pipefail

dump="${1:?usage: deploy/scripts/restore.sh <path to .dump>}"
[ -f "$dump" ] || { echo "No such file: $dump" >&2; exit 1; }
compose=(docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production)

read -r -p "This replaces ALL current data with $(basename "$dump"). Type 'restore' to continue: " ok
[ "$ok" = "restore" ] || { echo "Cancelled."; exit 1; }

"${compose[@]}" stop api worker
"${compose[@]}" exec -T postgres pg_restore -U personal_ai_agent_admin -d personal_ai_agent_db --clean --if-exists \
  --no-owner --role=personal_ai_agent_admin < "$dump"
"${compose[@]}" exec -T postgres psql -U personal_ai_agent_admin -d personal_ai_agent_db -v ON_ERROR_STOP=1 -c \
  "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO personal_ai_agent_app;
   GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO personal_ai_agent_app;"
"${compose[@]}" start api worker
echo "Restored $(basename "$dump")."
