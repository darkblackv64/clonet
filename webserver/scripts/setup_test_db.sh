#!/usr/bin/env bash
# Build a throwaway Postgres schema for the database-backed tests.
#
# Usage:  scripts/setup_test_db.sh postgresql://postgres:test@localhost:54329/clonet_test
#
# Supabase provides the `auth` schema and the `authenticated`/`anon` roles that the
# migrations reference; plain Postgres does not, so this creates minimal stand-ins,
# then applies every migration in order. Safe to re-run: it drops and recreates the
# `public` and `auth` schemas first, so ONLY point it at a disposable database.
set -euo pipefail

URL="${1:?usage: setup_test_db.sh <postgres-url>}"
case "$URL" in
  *localhost*|*127.0.0.1*|*postgres:5432*) ;;
  *) echo "refusing to reset a non-local database: $URL" >&2; exit 1 ;;
esac

# PSQL_CMD can wrap psql, e.g. PSQL_CMD="docker exec -i my-container psql"
read -r -a PSQL <<<"${PSQL_CMD:-psql}"
PSQL+=("$URL" -v ON_ERROR_STOP=1 -q)

"${PSQL[@]}" <<'SQL'
DROP SCHEMA IF EXISTS public CASCADE;
DROP SCHEMA IF EXISTS auth CASCADE;
CREATE SCHEMA public;
CREATE SCHEMA auth;
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN CREATE ROLE anon NOLOGIN; END IF;
END $$;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TABLE auth.users (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), email text);
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
SQL

for f in "$(dirname "$0")"/../migrations/*.sql; do
  echo "applying $(basename "$f")"
  "${PSQL[@]}" < "$f"
done
echo "test database ready"
