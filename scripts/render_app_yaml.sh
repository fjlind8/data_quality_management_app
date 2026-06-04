#!/usr/bin/env bash
# Render app.yaml from app.yaml.template using values from .env.
# Run after editing .env, before `databricks bundle deploy`.
source "$(dirname "${BASH_SOURCE[0]}")/_env.sh"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="$REPO_ROOT/app.yaml.template"
OUT="$REPO_ROOT/app.yaml"

if [ ! -f "$TEMPLATE" ]; then
  echo "ERROR: $TEMPLATE not found." >&2
  exit 1
fi

sed \
  -e "s|\${LAKEBASE_INSTANCE}|${LAKEBASE_INSTANCE}|g" \
  -e "s|\${DBSQL_WAREHOUSE_ID}|${DBSQL_WAREHOUSE_ID}|g" \
  -e "s|\${UC_CATALOG}|${UC_CATALOG}|g" \
  -e "s|\${UC_SCHEMA}|${UC_SCHEMA}|g" \
  "$TEMPLATE" > "$OUT"
echo "Wrote $OUT"
