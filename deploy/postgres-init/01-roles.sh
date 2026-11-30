#!/bin/bash
# Runs once, when the production data volume is first created.
# nivora_admin owns the schema and runs migrations; nivora_app (API and worker) can only
# read and write rows.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<EOSQL
CREATE ROLE nivora_app LOGIN PASSWORD '${NIVORA_APP_PASSWORD}';
GRANT CONNECT ON DATABASE nivora_db TO nivora_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
GRANT USAGE ON SCHEMA public TO nivora_app;
ALTER DEFAULT PRIVILEGES FOR ROLE nivora_admin IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO nivora_app;
ALTER DEFAULT PRIVILEGES FOR ROLE nivora_admin IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO nivora_app;
EOSQL
