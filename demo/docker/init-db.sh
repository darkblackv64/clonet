#!/bin/sh
# Runs once, when the demo Postgres volume is first created
# (/docker-entrypoint-initdb.d). Builds the schema from the real migrations
# and loads the invented demo data.
set -eu
PSQL="psql -v ON_ERROR_STOP=1 -q -U $POSTGRES_USER -d $POSTGRES_DB"
$PSQL < /clonet/scripts/auth_standins.sql
for f in /clonet/migrations/*.sql; do
  echo "applying $(basename "$f")"
  $PSQL < "$f"
done
$PSQL < /clonet/seed.sql
echo "demo database ready"
