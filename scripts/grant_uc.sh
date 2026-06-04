#!/usr/bin/env bash
# Grant UC privileges to the app's service principal.
source "$(dirname "${BASH_SOURCE[0]}")/_env.sh"

PROFILE="$DATABRICKS_PROFILE"
WAREHOUSE_ID="$DBSQL_WAREHOUSE_ID"
APP_NAME="data-quality-management"
CATALOG="$UC_CATALOG"
SCHEMA="$UC_SCHEMA"

SP_ID=$(databricks apps get "$APP_NAME" -p "$PROFILE" --output json \
  | jq -r '.service_principal_client_id // .app.service_principal_client_id // empty')

if [ -z "$SP_ID" ]; then
  echo "Could not find service_principal_client_id. Inspect with:" >&2
  echo "  databricks apps get $APP_NAME -p $PROFILE --output json | jq" >&2
  exit 1
fi
echo "App SP client_id: $SP_ID"

run_sql() {
  local sql="$1"
  echo "  -> ${sql:0:100}"
  payload=$(jq -n --arg wh "$WAREHOUSE_ID" --arg s "$sql" \
    '{warehouse_id:$wh, statement:$s, wait_timeout:"30s"}')
  resp=$(databricks api post /api/2.0/sql/statements --json "$payload" -p "$PROFILE")
  state=$(echo "$resp" | jq -r '.status.state')
  if [ "$state" != "SUCCEEDED" ]; then
    echo "FAILED: $resp" >&2
    return 1
  fi
}

run_sql "GRANT USE CATALOG ON CATALOG \`$CATALOG\` TO \`$SP_ID\`"
run_sql "GRANT USE SCHEMA ON SCHEMA \`$CATALOG\`.\`$SCHEMA\` TO \`$SP_ID\`"
# SELECT on source tables + the v2 triage tables the app reads
for tbl in events customers dq_quarantine triage_decision_events slack_outbox; do
  run_sql "GRANT SELECT ON TABLE \`$CATALOG\`.\`$SCHEMA\`.\`$tbl\` TO \`$SP_ID\`"
done
# MODIFY where the app writes: ALTER on source tables on approval, and the
# triage event log the app appends decisions to (run scripts/seed_uc_v2.sh first)
for tbl in events customers triage_decision_events; do
  run_sql "GRANT MODIFY ON TABLE \`$CATALOG\`.\`$SCHEMA\`.\`$tbl\` TO \`$SP_ID\`"
done
# Also need access to system.information_schema for the table listing
run_sql "GRANT USE CATALOG ON CATALOG system TO \`$SP_ID\`" || true
run_sql "GRANT USE SCHEMA ON SCHEMA system.information_schema TO \`$SP_ID\`" || true
run_sql "GRANT SELECT ON TABLE system.information_schema.tables TO \`$SP_ID\`" || true

echo "Done."
