#!/bin/bash
# Runs once, when the PostgreSQL data volume is first created.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<EOSQL
CREATE ROLE nivora_app LOGIN PASSWORD '${NIVORA_APP_PASSWORD}';
CREATE DATABASE nivora_test OWNER nivora_admin;
GRANT CONNECT ON DATABASE nivora_db, nivora_test TO nivora_app;
EOSQL

for db in nivora_db nivora_test; do
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" <<EOSQL
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
GRANT USAGE ON SCHEMA public TO nivora_app;
ALTER DEFAULT PRIVILEGES FOR ROLE nivora_admin IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO nivora_app;
ALTER DEFAULT PRIVILEGES FOR ROLE nivora_admin IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO nivora_app;
EOSQL
done
