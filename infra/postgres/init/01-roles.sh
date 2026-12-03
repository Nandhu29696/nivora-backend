#!/bin/bash
# Runs once, when the PostgreSQL data volume is first created.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v db_user="$POSTGRES_USER" -v db_name="$POSTGRES_DB" \
  -v app_password="$PERSONAL_AI_AGENT_APP_PASSWORD" <<'EOSQL'
CREATE ROLE personal_ai_agent_app LOGIN PASSWORD :'app_password';
CREATE DATABASE personal_ai_agent_test OWNER :"db_user";
GRANT CONNECT ON DATABASE :"db_name", personal_ai_agent_test TO personal_ai_agent_app;
EOSQL

for db in "$POSTGRES_DB" personal_ai_agent_test; do
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" \
  -v db_user="$POSTGRES_USER" <<'EOSQL'
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
GRANT USAGE ON SCHEMA public TO personal_ai_agent_app;
ALTER DEFAULT PRIVILEGES FOR ROLE :"db_user" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO personal_ai_agent_app;
ALTER DEFAULT PRIVILEGES FOR ROLE :"db_user" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO personal_ai_agent_app;
EOSQL
done
