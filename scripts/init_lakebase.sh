#!/usr/bin/env bash
# Bootstrap Lakebase schema + tables for the app.
# Must run as a Lakebase superuser (your Databricks identity), not the app SP —
# the SP only gets DML grants on the resulting tables.
#
# Requires: psql in PATH. On macOS: brew install libpq && export PATH="/opt/homebrew/opt/libpq/bin:$PATH"
source "$(dirname "${BASH_SOURCE[0]}")/_env.sh"

PROFILE="$DATABRICKS_PROFILE"
INSTANCE="$LAKEBASE_INSTANCE"
DBNAME="databricks_postgres"
SCHEMA="app_dqm"
APP_NAME="data-quality-management"

# Resolve the Lakebase Postgres endpoint dynamically from the instance metadata
HOST=$(databricks api get "/api/2.0/database/instances/$INSTANCE" -p "$PROFILE" \
  | jq -r '.read_write_dns // .pg_endpoint // empty')
if [ -z "$HOST" ]; then
  echo "ERROR: Could not resolve Postgres endpoint for instance '$INSTANCE'." >&2
  echo "  Inspect: databricks api get /api/2.0/database/instances/$INSTANCE -p $PROFILE" >&2
  exit 1
fi

if ! command -v psql >/dev/null 2>&1; then
  echo "psql not found. Install with: brew install libpq && export PATH=\"/opt/homebrew/opt/libpq/bin:\$PATH\"" >&2
  exit 1
fi

USER_EMAIL=$(databricks current-user me -p "$PROFILE" -o json | jq -r '.emails[] | select(.primary==true) | .value')
SP_ID=$(databricks apps get "$APP_NAME" -p "$PROFILE" --output json | jq -r '.service_principal_client_id')
PGTOKEN=$(databricks api post /api/2.0/database/credentials -p "$PROFILE" \
  --json "{\"request_id\":\"$(uuidgen)\",\"instance_names\":[\"$INSTANCE\"]}" | jq -r '.token')

echo "Connecting as $USER_EMAIL, granting to SP $SP_ID"

PGPASSWORD="$PGTOKEN" psql "host=$HOST port=5432 user=$USER_EMAIL dbname=$DBNAME sslmode=require" <<SQL
\set ON_ERROR_STOP on
CREATE SCHEMA IF NOT EXISTS $SCHEMA;
GRANT USAGE, CREATE ON SCHEMA $SCHEMA TO "$SP_ID";

CREATE TABLE IF NOT EXISTS $SCHEMA.metadata_change_requests (
  id BIGSERIAL PRIMARY KEY,
  table_name TEXT NOT NULL,
  column_name TEXT NOT NULL,
  current_comment TEXT,
  proposed_comment TEXT NOT NULL,
  rationale TEXT,
  requested_by TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'PENDING',
  reviewer TEXT,
  decision_at TIMESTAMPTZ,
  rejection_reason TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS $SCHEMA.dq_triage_decisions (
  id BIGSERIAL PRIMARY KEY,
  record_id TEXT NOT NULL UNIQUE,
  decision TEXT NOT NULL,
  new_value TEXT,
  notes TEXT,
  decided_by TEXT NOT NULL,
  decided_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA $SCHEMA TO "$SP_ID";
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA $SCHEMA TO "$SP_ID";
ALTER DEFAULT PRIVILEGES IN SCHEMA $SCHEMA GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "$SP_ID";
ALTER DEFAULT PRIVILEGES IN SCHEMA $SCHEMA GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO "$SP_ID";
SQL

echo "Done. Tables ready in $SCHEMA."
