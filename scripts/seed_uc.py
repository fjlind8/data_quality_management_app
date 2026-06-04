"""Provision the UC schema, source tables (with column comments), and a mocked
DQ quarantine table for the data-quality-management demo app.

Run: uv run python scripts/seed_uc.py
"""
import os
import time
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementState

def _require(var: str) -> str:
    val = os.environ.get(var)
    if not val:
        raise SystemExit(f"ERROR: {var} not set. Source .env first: `source .env`")
    return val

PROFILE = _require("DATABRICKS_PROFILE")
CATALOG = _require("UC_CATALOG")
SCHEMA = _require("UC_SCHEMA")
WAREHOUSE_ID = _require("DBSQL_WAREHOUSE_ID")

w = WorkspaceClient(profile=PROFILE)


def run(sql: str, label: str | None = None):
    label = label or sql.splitlines()[0][:80]
    print(f"  -> {label}")
    resp = w.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID,
        statement=sql,
        wait_timeout="50s",
    )
    sid = resp.statement_id
    state = resp.status.state
    while state in (StatementState.PENDING, StatementState.RUNNING):
        time.sleep(2)
        resp = w.statement_execution.get_statement(sid)
        state = resp.status.state
    if state != StatementState.SUCCEEDED:
        err = resp.status.error.message if resp.status.error else "unknown"
        raise RuntimeError(f"SQL failed ({state}): {err}\nSQL: {sql[:300]}")


print(f"Creating schema {CATALOG}.{SCHEMA} ...")
run(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA} COMMENT 'Demo schema for the data-quality-management app'")

print("Creating source table: events")
run(f"DROP TABLE IF EXISTS {CATALOG}.{SCHEMA}.events")
run(f"""
CREATE TABLE {CATALOG}.{SCHEMA}.events (
  event_id     STRING  COMMENT 'Unique event identifier (UUID)',
  event_type   STRING  COMMENT 'Type of event - expected one of: click, view, purchase, signup',
  user_id      STRING  COMMENT 'Identifier of the user who triggered the event',
  zip_code     STRING  COMMENT 'US ZIP code (5 digits)',
  occurred_at  TIMESTAMP COMMENT 'When the event occurred (UTC)'
)
USING DELTA
COMMENT 'Raw user-interaction events powering the customer dashboard'
""")

run(f"""
INSERT INTO {CATALOG}.{SCHEMA}.events VALUES
  ('e-001', 'click',    'u-100', '94107', current_timestamp()),
  ('e-002', 'view',     'u-101', '02139', current_timestamp()),
  ('e-003', 'purchase', 'u-102', '60601', current_timestamp()),
  ('e-004', 'signup',   'u-103', '10001', current_timestamp())
""")

print("Creating source table: customers")
run(f"DROP TABLE IF EXISTS {CATALOG}.{SCHEMA}.customers")
run(f"""
CREATE TABLE {CATALOG}.{SCHEMA}.customers (
  customer_id   STRING COMMENT 'Internal customer identifier',
  name          STRING COMMENT 'Customer display name',
  email         STRING COMMENT 'Primary contact email address',
  signup_date   DATE   COMMENT 'Date the customer signed up',
  country_code  STRING COMMENT 'ISO 3166-1 alpha-2 country code (2 letters)'
)
USING DELTA
COMMENT 'Customer master table'
""")

run(f"""
INSERT INTO {CATALOG}.{SCHEMA}.customers VALUES
  ('c-100', 'Ada Lovelace',   'ada@example.com',   DATE'2024-03-12', 'US'),
  ('c-101', 'Linus Torvalds', 'linus@example.com', DATE'2023-11-04', 'FI'),
  ('c-102', 'Grace Hopper',   'grace@example.com', DATE'2024-07-29', 'US')
""")

print("Creating dq_quarantine table")
run(f"DROP TABLE IF EXISTS {CATALOG}.{SCHEMA}.dq_quarantine")
run(f"""
CREATE TABLE {CATALOG}.{SCHEMA}.dq_quarantine (
  record_id       STRING    COMMENT 'Unique quarantine record id',
  source_table    STRING    COMMENT 'Fully-qualified source table the record came from',
  column_name     STRING    COMMENT 'Column that failed the expectation',
  bad_value       STRING    COMMENT 'Offending value, stringified',
  failure_reason  STRING    COMMENT 'Human-readable description of the failure',
  flagged_at      TIMESTAMP COMMENT 'When the pipeline flagged the record'
)
USING DELTA
COMMENT 'Records that failed Lakeflow Declarative Pipeline expectations'
""")

# Build ~50 synthetic bad records: invalid zip lengths, invalid event_type values,
# null required fields, bad country codes.
rows = []

# Bad zip codes (wrong length) - 15 rows
bad_zips = [("9410", "ZIP code must be exactly 5 digits"),
            ("941073", "ZIP code must be exactly 5 digits"),
            ("ABCDE", "ZIP code must be numeric"),
            ("", "ZIP code is required"),
            ("0000", "ZIP code must be exactly 5 digits"),
            ("123", "ZIP code must be exactly 5 digits"),
            ("9999999", "ZIP code must be exactly 5 digits"),
            ("12 34", "ZIP code must be numeric"),
            ("9410A", "ZIP code must be numeric"),
            ("0210", "ZIP code must be exactly 5 digits"),
            ("606010", "ZIP code must be exactly 5 digits"),
            ("100", "ZIP code must be exactly 5 digits"),
            ("zip!!", "ZIP code must be numeric"),
            ("1", "ZIP code must be exactly 5 digits"),
            ("123456", "ZIP code must be exactly 5 digits")]
for i, (val, reason) in enumerate(bad_zips):
    rows.append((f"q-zip-{i:03d}", f"{CATALOG}.{SCHEMA}.events", "zip_code", val, reason))

# Bad event_type values - 15 rows
bad_events = [("clik", "event_type 'clik' not in (click, view, purchase, signup)"),
              ("clicked", "event_type 'clicked' not in (click, view, purchase, signup)"),
              ("VIEW", "event_type 'VIEW' not in (click, view, purchase, signup) - case mismatch"),
              ("buy", "event_type 'buy' not in (click, view, purchase, signup)"),
              ("register", "event_type 'register' not in (click, view, purchase, signup)"),
              ("scroll", "event_type 'scroll' not in (click, view, purchase, signup)"),
              ("hover", "event_type 'hover' not in (click, view, purchase, signup)"),
              ("", "event_type is required"),
              ("clcik", "event_type 'clcik' not in (click, view, purchase, signup)"),
              ("PURCHASE", "event_type 'PURCHASE' not in (click, view, purchase, signup) - case mismatch"),
              ("signin", "event_type 'signin' not in (click, view, purchase, signup)"),
              ("checkout", "event_type 'checkout' not in (click, view, purchase, signup)"),
              ("view-page", "event_type 'view-page' not in (click, view, purchase, signup)"),
              ("page_view", "event_type 'page_view' not in (click, view, purchase, signup)"),
              ("sign_up", "event_type 'sign_up' not in (click, view, purchase, signup)")]
for i, (val, reason) in enumerate(bad_events):
    rows.append((f"q-evt-{i:03d}", f"{CATALOG}.{SCHEMA}.events", "event_type", val, reason))

# Null required user_id - 5 rows
for i in range(5):
    rows.append((f"q-uid-{i:03d}", f"{CATALOG}.{SCHEMA}.events", "user_id",
                 "NULL", "user_id is required and was null"))

# Bad country codes - 10 rows
bad_countries = [("USA", "country_code must be 2 letters (got 3)"),
                 ("U", "country_code must be 2 letters (got 1)"),
                 ("123", "country_code must be alphabetic"),
                 ("us", "country_code must be uppercase"),
                 ("England", "country_code must be 2 letters"),
                 ("", "country_code is required"),
                 ("USAA", "country_code must be 2 letters"),
                 ("XX", "country_code 'XX' not a valid ISO 3166-1 alpha-2 code"),
                 ("ZZ", "country_code 'ZZ' not a valid ISO 3166-1 alpha-2 code"),
                 ("u.s", "country_code must be alphabetic")]
for i, (val, reason) in enumerate(bad_countries):
    rows.append((f"q-ctry-{i:03d}", f"{CATALOG}.{SCHEMA}.customers", "country_code", val, reason))

# Bad emails - 5 rows
bad_emails = [("notanemail", "email is not a valid format"),
              ("missing@", "email is not a valid format"),
              ("@nodomain.com", "email is not a valid format"),
              ("two@@signs.com", "email is not a valid format"),
              ("spaces here@example.com", "email contains whitespace")]
for i, (val, reason) in enumerate(bad_emails):
    rows.append((f"q-eml-{i:03d}", f"{CATALOG}.{SCHEMA}.customers", "email", val, reason))

print(f"  Inserting {len(rows)} quarantine records...")

# Build a multi-row VALUES clause. SQL-escape single quotes in the values.
def esc(s: str) -> str:
    return s.replace("'", "''")

values_clauses = ",\n  ".join(
    f"('{esc(r[0])}', '{esc(r[1])}', '{esc(r[2])}', '{esc(r[3])}', '{esc(r[4])}', current_timestamp() - INTERVAL {i % 24} HOURS)"
    for i, r in enumerate(rows)
)
run(f"INSERT INTO {CATALOG}.{SCHEMA}.dq_quarantine VALUES\n  {values_clauses}")

print("\nVerifying...")
resp = w.statement_execution.execute_statement(
    warehouse_id=WAREHOUSE_ID,
    statement=f"SELECT count(*) AS n FROM {CATALOG}.{SCHEMA}.dq_quarantine",
    wait_timeout="20s",
)
while resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
    time.sleep(1)
    resp = w.statement_execution.get_statement(resp.statement_id)
n = resp.result.data_array[0][0]
print(f"  dq_quarantine row count: {n}")
print("\nDone.")
