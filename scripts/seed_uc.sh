#!/usr/bin/env bash
# Provision UC schema, source tables (with column comments), and a mocked
# DQ quarantine table. Uses `databricks api post` so no Python SDK is needed.
source "$(dirname "${BASH_SOURCE[0]}")/_env.sh"

PROFILE="$DATABRICKS_PROFILE"
WAREHOUSE_ID="$DBSQL_WAREHOUSE_ID"
CATALOG="$UC_CATALOG"
SCHEMA="$UC_SCHEMA"
FQN="${CATALOG}.${SCHEMA}"

run_sql() {
  local sql="$1"
  local label="${2:-${sql:0:80}}"
  echo "  -> ${label}"
  local payload
  payload=$(jq -n --arg wh "$WAREHOUSE_ID" --arg s "$sql" \
    '{warehouse_id:$wh, statement:$s, wait_timeout:"50s"}')
  local resp
  resp=$(databricks api post /api/2.0/sql/statements --json "$payload" -p "$PROFILE")
  local state
  state=$(echo "$resp" | jq -r '.status.state')
  local sid
  sid=$(echo "$resp" | jq -r '.statement_id')
  while [ "$state" = "PENDING" ] || [ "$state" = "RUNNING" ]; do
    sleep 2
    resp=$(databricks api get "/api/2.0/sql/statements/${sid}" -p "$PROFILE")
    state=$(echo "$resp" | jq -r '.status.state')
  done
  if [ "$state" != "SUCCEEDED" ]; then
    echo "FAILED ($state):" >&2
    echo "$resp" | jq '.status' >&2
    echo "SQL: ${sql:0:300}" >&2
    exit 1
  fi
}

echo "Creating schema ${FQN}..."
run_sql "CREATE SCHEMA IF NOT EXISTS ${FQN} COMMENT 'Demo schema for the data-quality-management app'"

echo "Creating events table..."
run_sql "DROP TABLE IF EXISTS ${FQN}.events"
run_sql "CREATE TABLE ${FQN}.events (
  event_id     STRING  COMMENT 'Unique event identifier (UUID)',
  event_type   STRING  COMMENT 'Type of event - expected one of: click, view, purchase, signup',
  user_id      STRING  COMMENT 'Identifier of the user who triggered the event',
  zip_code     STRING  COMMENT 'US ZIP code (5 digits)',
  occurred_at  TIMESTAMP COMMENT 'When the event occurred (UTC)'
) USING DELTA COMMENT 'Raw user-interaction events powering the customer dashboard'"

run_sql "INSERT INTO ${FQN}.events VALUES
  ('e-001','click','u-100','94107',current_timestamp()),
  ('e-002','view','u-101','02139',current_timestamp()),
  ('e-003','purchase','u-102','60601',current_timestamp()),
  ('e-004','signup','u-103','10001',current_timestamp())"

echo "Creating customers table..."
run_sql "DROP TABLE IF EXISTS ${FQN}.customers"
run_sql "CREATE TABLE ${FQN}.customers (
  customer_id   STRING COMMENT 'Internal customer identifier',
  name          STRING COMMENT 'Customer display name',
  email         STRING COMMENT 'Primary contact email address',
  signup_date   DATE   COMMENT 'Date the customer signed up',
  country_code  STRING COMMENT 'ISO 3166-1 alpha-2 country code (2 letters)'
) USING DELTA COMMENT 'Customer master table'"

run_sql "INSERT INTO ${FQN}.customers VALUES
  ('c-100','Ada Lovelace','ada@example.com',DATE'2024-03-12','US'),
  ('c-101','Linus Torvalds','linus@example.com',DATE'2023-11-04','FI'),
  ('c-102','Grace Hopper','grace@example.com',DATE'2024-07-29','US')"

echo "Creating dq_quarantine table..."
run_sql "DROP TABLE IF EXISTS ${FQN}.dq_quarantine"
run_sql "CREATE TABLE ${FQN}.dq_quarantine (
  record_id       STRING    COMMENT 'Unique quarantine record id',
  source_table    STRING    COMMENT 'Fully-qualified source table the record came from',
  column_name     STRING    COMMENT 'Column that failed the expectation',
  bad_value       STRING    COMMENT 'Offending value, stringified',
  failure_reason  STRING    COMMENT 'Human-readable description of the failure',
  flagged_at      TIMESTAMP COMMENT 'When the pipeline flagged the record'
) USING DELTA COMMENT 'Records that failed Lakeflow Declarative Pipeline expectations'"

echo "Seeding 50 quarantine records..."
run_sql "INSERT INTO ${FQN}.dq_quarantine VALUES
  ('q-zip-000','${FQN}.events','zip_code','9410','ZIP code must be exactly 5 digits',current_timestamp()-INTERVAL 0 HOURS),
  ('q-zip-001','${FQN}.events','zip_code','941073','ZIP code must be exactly 5 digits',current_timestamp()-INTERVAL 1 HOURS),
  ('q-zip-002','${FQN}.events','zip_code','ABCDE','ZIP code must be numeric',current_timestamp()-INTERVAL 2 HOURS),
  ('q-zip-003','${FQN}.events','zip_code','','ZIP code is required',current_timestamp()-INTERVAL 3 HOURS),
  ('q-zip-004','${FQN}.events','zip_code','0000','ZIP code must be exactly 5 digits',current_timestamp()-INTERVAL 4 HOURS),
  ('q-zip-005','${FQN}.events','zip_code','123','ZIP code must be exactly 5 digits',current_timestamp()-INTERVAL 5 HOURS),
  ('q-zip-006','${FQN}.events','zip_code','9999999','ZIP code must be exactly 5 digits',current_timestamp()-INTERVAL 6 HOURS),
  ('q-zip-007','${FQN}.events','zip_code','12 34','ZIP code must be numeric',current_timestamp()-INTERVAL 7 HOURS),
  ('q-zip-008','${FQN}.events','zip_code','9410A','ZIP code must be numeric',current_timestamp()-INTERVAL 8 HOURS),
  ('q-zip-009','${FQN}.events','zip_code','0210','ZIP code must be exactly 5 digits',current_timestamp()-INTERVAL 9 HOURS),
  ('q-zip-010','${FQN}.events','zip_code','606010','ZIP code must be exactly 5 digits',current_timestamp()-INTERVAL 10 HOURS),
  ('q-zip-011','${FQN}.events','zip_code','100','ZIP code must be exactly 5 digits',current_timestamp()-INTERVAL 11 HOURS),
  ('q-zip-012','${FQN}.events','zip_code','zip','ZIP code must be numeric',current_timestamp()-INTERVAL 12 HOURS),
  ('q-zip-013','${FQN}.events','zip_code','1','ZIP code must be exactly 5 digits',current_timestamp()-INTERVAL 13 HOURS),
  ('q-zip-014','${FQN}.events','zip_code','123456','ZIP code must be exactly 5 digits',current_timestamp()-INTERVAL 14 HOURS),
  ('q-evt-000','${FQN}.events','event_type','clik','event_type clik not in (click, view, purchase, signup)',current_timestamp()-INTERVAL 15 HOURS),
  ('q-evt-001','${FQN}.events','event_type','clicked','event_type clicked not in allowed set',current_timestamp()-INTERVAL 16 HOURS),
  ('q-evt-002','${FQN}.events','event_type','VIEW','event_type VIEW - case mismatch (expected lowercase)',current_timestamp()-INTERVAL 17 HOURS),
  ('q-evt-003','${FQN}.events','event_type','buy','event_type buy not in allowed set',current_timestamp()-INTERVAL 18 HOURS),
  ('q-evt-004','${FQN}.events','event_type','register','event_type register not in allowed set',current_timestamp()-INTERVAL 19 HOURS),
  ('q-evt-005','${FQN}.events','event_type','scroll','event_type scroll not in allowed set',current_timestamp()-INTERVAL 20 HOURS),
  ('q-evt-006','${FQN}.events','event_type','hover','event_type hover not in allowed set',current_timestamp()-INTERVAL 21 HOURS),
  ('q-evt-007','${FQN}.events','event_type','','event_type is required',current_timestamp()-INTERVAL 22 HOURS),
  ('q-evt-008','${FQN}.events','event_type','clcik','event_type clcik not in allowed set',current_timestamp()-INTERVAL 23 HOURS),
  ('q-evt-009','${FQN}.events','event_type','PURCHASE','event_type PURCHASE - case mismatch',current_timestamp()-INTERVAL 0 HOURS),
  ('q-evt-010','${FQN}.events','event_type','signin','event_type signin not in allowed set',current_timestamp()-INTERVAL 1 HOURS),
  ('q-evt-011','${FQN}.events','event_type','checkout','event_type checkout not in allowed set',current_timestamp()-INTERVAL 2 HOURS),
  ('q-evt-012','${FQN}.events','event_type','view-page','event_type view-page not in allowed set',current_timestamp()-INTERVAL 3 HOURS),
  ('q-evt-013','${FQN}.events','event_type','page_view','event_type page_view not in allowed set',current_timestamp()-INTERVAL 4 HOURS),
  ('q-evt-014','${FQN}.events','event_type','sign_up','event_type sign_up not in allowed set',current_timestamp()-INTERVAL 5 HOURS),
  ('q-uid-000','${FQN}.events','user_id','NULL','user_id is required and was null',current_timestamp()-INTERVAL 6 HOURS),
  ('q-uid-001','${FQN}.events','user_id','NULL','user_id is required and was null',current_timestamp()-INTERVAL 7 HOURS),
  ('q-uid-002','${FQN}.events','user_id','NULL','user_id is required and was null',current_timestamp()-INTERVAL 8 HOURS),
  ('q-uid-003','${FQN}.events','user_id','NULL','user_id is required and was null',current_timestamp()-INTERVAL 9 HOURS),
  ('q-uid-004','${FQN}.events','user_id','NULL','user_id is required and was null',current_timestamp()-INTERVAL 10 HOURS),
  ('q-ctry-000','${FQN}.customers','country_code','USA','country_code must be 2 letters (got 3)',current_timestamp()-INTERVAL 11 HOURS),
  ('q-ctry-001','${FQN}.customers','country_code','U','country_code must be 2 letters (got 1)',current_timestamp()-INTERVAL 12 HOURS),
  ('q-ctry-002','${FQN}.customers','country_code','123','country_code must be alphabetic',current_timestamp()-INTERVAL 13 HOURS),
  ('q-ctry-003','${FQN}.customers','country_code','us','country_code must be uppercase',current_timestamp()-INTERVAL 14 HOURS),
  ('q-ctry-004','${FQN}.customers','country_code','England','country_code must be 2 letters',current_timestamp()-INTERVAL 15 HOURS),
  ('q-ctry-005','${FQN}.customers','country_code','','country_code is required',current_timestamp()-INTERVAL 16 HOURS),
  ('q-ctry-006','${FQN}.customers','country_code','USAA','country_code must be 2 letters',current_timestamp()-INTERVAL 17 HOURS),
  ('q-ctry-007','${FQN}.customers','country_code','XX','country_code XX not a valid ISO 3166-1 alpha-2 code',current_timestamp()-INTERVAL 18 HOURS),
  ('q-ctry-008','${FQN}.customers','country_code','ZZ','country_code ZZ not a valid ISO 3166-1 alpha-2 code',current_timestamp()-INTERVAL 19 HOURS),
  ('q-ctry-009','${FQN}.customers','country_code','u.s','country_code must be alphabetic',current_timestamp()-INTERVAL 20 HOURS),
  ('q-eml-000','${FQN}.customers','email','notanemail','email is not a valid format',current_timestamp()-INTERVAL 21 HOURS),
  ('q-eml-001','${FQN}.customers','email','missing@','email is not a valid format',current_timestamp()-INTERVAL 22 HOURS),
  ('q-eml-002','${FQN}.customers','email','@nodomain.com','email is not a valid format',current_timestamp()-INTERVAL 23 HOURS),
  ('q-eml-003','${FQN}.customers','email','two@@signs.com','email is not a valid format',current_timestamp()-INTERVAL 0 HOURS),
  ('q-eml-004','${FQN}.customers','email','spaces here@example.com','email contains whitespace',current_timestamp()-INTERVAL 1 HOURS)"

echo ""
echo "Verifying..."
verify_payload=$(jq -n --arg wh "$WAREHOUSE_ID" \
  --arg s "SELECT count(*) AS n FROM ${FQN}.dq_quarantine" \
  '{warehouse_id:$wh, statement:$s, wait_timeout:"30s"}')
verify_resp=$(databricks api post /api/2.0/sql/statements --json "$verify_payload" -p "$PROFILE")
n=$(echo "$verify_resp" | jq -r '.result.data_array[0][0]')
echo "  dq_quarantine rows: $n"
echo ""
echo "Done."
