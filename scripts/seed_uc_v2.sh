#!/usr/bin/env bash
# v2: extend dq_quarantine with resolution columns + original_row_json,
# create triage_decision_events + slack_outbox audit tables.
source "$(dirname "${BASH_SOURCE[0]}")/_env.sh"

PROFILE="$DATABRICKS_PROFILE"
WAREHOUSE_ID="$DBSQL_WAREHOUSE_ID"
CATALOG="$UC_CATALOG"
SCHEMA="$UC_SCHEMA"
FQN="${CATALOG}.${SCHEMA}"

run_sql() {
  local sql="$1"
  echo "  -> ${sql:0:120}"
  payload=$(jq -n --arg wh "$WAREHOUSE_ID" --arg s "$sql" \
    '{warehouse_id:$wh, statement:$s, wait_timeout:"50s"}')
  resp=$(databricks api post /api/2.0/sql/statements --json "$payload" -p "$PROFILE")
  state=$(echo "$resp" | jq -r '.status.state'); sid=$(echo "$resp" | jq -r '.statement_id')
  while [ "$state" = "PENDING" ] || [ "$state" = "RUNNING" ]; do
    sleep 2
    resp=$(databricks api get "/api/2.0/sql/statements/${sid}" -p "$PROFILE")
    state=$(echo "$resp" | jq -r '.status.state')
  done
  if [ "$state" != "SUCCEEDED" ]; then
    echo "FAILED ($state):" >&2; echo "$resp" | jq '.status' >&2; exit 1
  fi
}

echo "Extending dq_quarantine..."
run_sql "ALTER TABLE ${FQN}.dq_quarantine ADD COLUMNS (
  resolved BOOLEAN,
  decision STRING,
  resolved_at TIMESTAMP,
  resolved_by STRING,
  resolution_notes STRING,
  new_value STRING,
  original_row_json STRING
)" || true

run_sql "UPDATE ${FQN}.dq_quarantine SET resolved = false WHERE resolved IS NULL"

echo "Backfilling original_row_json (50 rows)..."
run_sql "UPDATE ${FQN}.dq_quarantine SET original_row_json = CASE
  WHEN source_table LIKE '%.events' AND column_name = 'zip_code' THEN to_json(named_struct(
    'event_id',    concat('e-', record_id),
    'event_type',  'click',
    'user_id',     concat('u-', cast(abs(hash(record_id)) % 1000 as string)),
    'zip_code',    bad_value,
    'occurred_at', cast(flagged_at as string)
  ))
  WHEN source_table LIKE '%.events' AND column_name = 'event_type' THEN to_json(named_struct(
    'event_id',    concat('e-', record_id),
    'event_type',  bad_value,
    'user_id',     concat('u-', cast(abs(hash(record_id)) % 1000 as string)),
    'zip_code',    lpad(cast(abs(hash(record_id)) % 100000 as string), 5, '0'),
    'occurred_at', cast(flagged_at as string)
  ))
  WHEN source_table LIKE '%.events' AND column_name = 'user_id' THEN to_json(named_struct(
    'event_id',    concat('e-', record_id),
    'event_type',  'view',
    'user_id',     cast(NULL AS STRING),
    'zip_code',    lpad(cast(abs(hash(record_id)) % 100000 as string), 5, '0'),
    'occurred_at', cast(flagged_at as string)
  ))
  WHEN source_table LIKE '%.customers' AND column_name = 'country_code' THEN to_json(named_struct(
    'customer_id',  concat('c-', record_id),
    'name',         element_at(array('Anna Schmidt','Marc Dubois','Yuki Tanaka','Liam OConnor','Priya Patel'),
                              cast(abs(hash(record_id)) % 5 + 1 as int)),
    'email',        concat(lower(replace(record_id, '-', '')), '@example.com'),
    'signup_date',  cast(date_sub(current_date(), abs(hash(record_id)) % 365) as string),
    'country_code', bad_value
  ))
  WHEN source_table LIKE '%.customers' AND column_name = 'email' THEN to_json(named_struct(
    'customer_id',  concat('c-', record_id),
    'name',         element_at(array('Anna Schmidt','Marc Dubois','Yuki Tanaka','Liam OConnor','Priya Patel'),
                              cast(abs(hash(record_id)) % 5 + 1 as int)),
    'email',        bad_value,
    'signup_date',  cast(date_sub(current_date(), abs(hash(record_id)) % 365) as string),
    'country_code', 'US'
  ))
  ELSE to_json(named_struct('record_id', record_id, 'bad_value', bad_value))
END"

echo "Creating triage_decision_events..."
run_sql "CREATE TABLE IF NOT EXISTS ${FQN}.triage_decision_events (
  event_id          STRING    COMMENT 'Unique event id (uuid)',
  record_id         STRING    COMMENT 'Refs dq_quarantine.record_id',
  decision          STRING    COMMENT 'CORRECTED | REJECTED | ESCALATED',
  new_value         STRING    COMMENT 'Corrected value (null unless CORRECTED)',
  notes             STRING    COMMENT 'Free-text from steward',
  decided_by        STRING    COMMENT 'Steward display name',
  decided_at        TIMESTAMP COMMENT 'When decision was made',
  processed_at      TIMESTAMP COMMENT 'When dispatcher processed it (null = pending)',
  processing_status STRING    COMMENT 'OK | FAILED',
  processing_notes  STRING    COMMENT 'Dispatcher output / error'
) USING DELTA TBLPROPERTIES ('delta.enableChangeDataFeed'='true')
COMMENT 'Triage decision event log. Dispatcher pipeline reads this and fans out actions.'"

echo "Creating slack_outbox..."
run_sql "CREATE TABLE IF NOT EXISTS ${FQN}.slack_outbox (
  outbox_id   STRING    COMMENT 'uuid',
  event_id    STRING    COMMENT 'Refs triage_decision_events.event_id',
  channel     STRING    COMMENT 'Slack channel target',
  message     STRING    COMMENT 'Message body',
  sent_at     TIMESTAMP COMMENT 'When the dispatcher posted to Slack (null = pending)',
  http_status INT       COMMENT 'Webhook HTTP status',
  error       STRING    COMMENT 'Error message (null = ok)'
) USING DELTA
COMMENT 'Audit trail of Slack messages sent by the dispatcher'"

echo "Verifying..."
run_sql "SELECT count(*) FROM ${FQN}.dq_quarantine WHERE original_row_json IS NOT NULL"
echo "Done."
