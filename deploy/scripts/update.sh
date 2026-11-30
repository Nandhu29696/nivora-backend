#!/bin/bash
# Deploy the latest code. Run from the repository root on the server:
#   deploy/scripts/update.sh
# Takes a backup first, rebuilds the image, runs migrations, then restarts the API and worker.
set -euo pipefail

compose=(docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production)

git pull --ff-only
"${compose[@]}" exec -T backup bash /backup-loop.sh --once
"${compose[@]}" build
"${compose[@]}" up -d
"${compose[@]}" ps
