#!/bin/bash
# Runs inside the `backup` container: one compressed dump a day at BACKUP_HOUR_UTC,
# kept for BACKUP_KEEP_DAYS days. Copy deploy/backups off the server too (see docs/deploy.md).
set -uo pipefail

backup_now() {
  local file="/backups/personal-ai-agent-$(date -u +%Y%m%d-%H%M%S).dump"
  if pg_dump -Fc -f "$file.partial"; then
    mv "$file.partial" "$file"
    echo "backup ok: $(basename "$file") ($(du -h "$file" | cut -f1))"
  else
    rm -f "$file.partial"
    echo "backup FAILED" >&2
  fi
  find /backups -name 'personal-ai-agent-*.dump' -mtime +"${BACKUP_KEEP_DAYS:-14}" -delete
}

if [ "${1:-}" = "--once" ]; then
  backup_now
  exit 0
fi

while true; do
  now=$(date -u +%s)
  next=$(date -u -d "today ${BACKUP_HOUR_UTC:-3}:00" +%s)
  [ "$next" -le "$now" ] && next=$(date -u -d "tomorrow ${BACKUP_HOUR_UTC:-3}:00" +%s)
  sleep $((next - now))
  backup_now
done
