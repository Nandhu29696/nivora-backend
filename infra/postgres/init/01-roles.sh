#!/bin/bash
# Runs once, when the PostgreSQL data volume is first created.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<EOSQL
CREATE ROLE personal_ai_agent_app LOGIN PASSWORD '${PERSONAL_AI_AGENT_APP_PASSWORD}';
CREATE DATABASE personal_ai_agent_test OWNER personal_ai_agent_admin;
GRANT CONNECT ON DATABASE personal_ai_agent_db, personal_ai_agent_test TO personal_ai_agent_app;
EOSQL

for db in personal_ai_agent_db personal_ai_agent_test; do
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" <<EOSQL
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
GRANT USAGE ON SCHEMA public TO personal_ai_agent_app;
ALTER DEFAULT PRIVILEGES FOR ROLE personal_ai_agent_admin IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO personal_ai_agent_app;
ALTER DEFAULT PRIVILEGES FOR ROLE personal_ai_agent_admin IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO personal_ai_agent_app;
EOSQL
done
