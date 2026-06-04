#!/usr/bin/env bash
# Sourced by all scripts in this directory. Loads .env from the repo root
# and validates that required variables are set.
set -euo pipefail

# Resolve repo root relative to this script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

if [ -f "$REPO_ROOT/.env" ]; then
  # shellcheck disable=SC1091
  source "$REPO_ROOT/.env"
else
  echo "ERROR: $REPO_ROOT/.env not found. Copy .env.example to .env and fill it in." >&2
  exit 1
fi

require() {
  local var="$1"
  if [ -z "${!var:-}" ]; then
    echo "ERROR: $var is not set in .env" >&2
    exit 1
  fi
}

require DATABRICKS_PROFILE
require UC_CATALOG
require UC_SCHEMA
require DBSQL_WAREHOUSE_ID
