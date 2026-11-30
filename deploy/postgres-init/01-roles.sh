#!/bin/bash
# Runs once, when the production data volume is first created.
# personal_ai_agent_admin owns the schema and runs migrations; personal_ai_agent_app (API and worker) can only
# read and write rows.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<EOSQL
CREATE ROLE personal_ai_agent_app LOGIN PASSWORD '${PERSONAL_AI_AGENT_APP_PASSWORD}';
GRANT CONNECT ON DATABASE personal_ai_agent_db TO personal_ai_agent_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
GRANT USAGE ON SCHEMA public TO personal_ai_agent_app;
ALTER DEFAULT PRIVILEGES FOR ROLE personal_ai_agent_admin IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO personal_ai_agent_app;
ALTER DEFAULT PRIVILEGES FOR ROLE personal_ai_agent_admin IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO personal_ai_agent_app;
EOSQL
