#!/bin/sh
# One-time database bootstrap, run as the Postgres superuser.
#
# Docker runs this from /docker-entrypoint-initdb.d the first time the data volume
# is created (never again afterwards). CI runs it directly against its service
# container. It is the only thing that uses the superuser: it creates
#   safedocs_owner  owns the database and runs migrations
#   safedocs_app    used by the API; all access goes through RLS
# (neither is a superuser or has BYPASSRLS) and enables pgvector, which only a
# superuser may do.
#
# Needs: POSTGRES_USER, POSTGRES_DB, POSTGRES_OWNER_PASSWORD, POSTGRES_APP_PASSWORD;
# optional POSTGRES_TEST_DB, a second database set up the same way for tests.
# psql reads PGHOST/PGPASSWORD from the environment when not on the local socket.
set -e

: "${POSTGRES_USER:?}" "${POSTGRES_DB:?}" "${POSTGRES_OWNER_PASSWORD:?}" "${POSTGRES_APP_PASSWORD:?}"

psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v owner_password="$POSTGRES_OWNER_PASSWORD" \
  -v app_password="$POSTGRES_APP_PASSWORD" <<'SQL'
SELECT format(
  'CREATE ROLE safedocs_owner LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD %L',
  :'owner_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'safedocs_owner') \gexec

SELECT format(
  'CREATE ROLE safedocs_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD %L',
  :'app_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'safedocs_app') \gexec
SQL

for db in "$POSTGRES_DB" ${POSTGRES_TEST_DB:-}; do
  psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v dbname="$db" <<'SQL'
SELECT format('CREATE DATABASE %I OWNER safedocs_owner', :'dbname')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'dbname') \gexec

ALTER DATABASE :"dbname" OWNER TO safedocs_owner;
REVOKE ALL ON DATABASE :"dbname" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"dbname" TO safedocs_app;

\connect :"dbname"
CREATE EXTENSION IF NOT EXISTS vector;
SQL
done
