# Databricks notebook source
# MAGIC %md
# MAGIC # Triage Dispatcher
# MAGIC
# MAGIC Reads unprocessed rows from `triage_decision_events`, fans out actions based on
# MAGIC the steward's decision:
# MAGIC
# MAGIC - **CORRECTED** → INSERT the corrected row into the source table; mark quarantine resolved.
# MAGIC - **REJECTED**  → mark quarantine resolved (drop the bad row).
# MAGIC - **ESCALATED** → POST to Slack webhook + log to `slack_outbox`; mark resolved.
# MAGIC
# MAGIC Idempotent: only processes events where `processed_at IS NULL`. After processing,
# MAGIC stamps `processed_at` + `processing_status`.

# COMMAND ----------

import json
import os
import uuid

from databricks.sdk import WorkspaceClient

dbutils.widgets.text("escalation_job_name", "dqm-escalation-email",
                     "Name of the per-escalation notification job")
dbutils.widgets.text("app_url", "",
                     "DQM app URL (passed to the notification job)")
dbutils.widgets.text("catalog", "", "UC catalog containing dq_quarantine")
dbutils.widgets.text("schema", "", "UC schema containing dq_quarantine")

APP_URL = dbutils.widgets.get("app_url")
ESCALATION_JOB_NAME = dbutils.widgets.get("escalation_job_name")
CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
if not CATALOG or not SCHEMA:
    raise ValueError("catalog and schema widgets must be set (provided via job base_parameters)")
FQN = f"`{CATALOG}`.`{SCHEMA}`"

w = WorkspaceClient()

def _find_job_id(name):
    for j in w.jobs.list():
        nm = j.settings.name if j.settings else None
        if nm and (nm == name or nm.endswith(name)):
            return j.job_id
    return None

ESCALATION_JOB_ID = _find_job_id(ESCALATION_JOB_NAME)
print(f"Escalation notification job: {ESCALATION_JOB_NAME} -> id={ESCALATION_JOB_ID}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 1 — claim unprocessed events

# COMMAND ----------

events_df = spark.sql(f"""
  SELECT e.event_id, e.record_id, e.decision, e.new_value, e.notes, e.decided_by,
         e.decided_at, q.source_table, q.column_name, q.bad_value, q.failure_reason,
         q.original_row_json
  FROM {FQN}.triage_decision_events e
  JOIN {FQN}.dq_quarantine q ON e.record_id = q.record_id
  WHERE e.processed_at IS NULL
  ORDER BY e.decided_at
""")

events = events_df.collect()
print(f"Found {len(events)} unprocessed events")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 2 — dispatch actions

# COMMAND ----------

def _ascii(s):
    if not s:
        return ""
    return (s.replace("—", "-").replace("–", "-")
             .replace("‘", "'").replace("’", "'")
             .replace("“", '"').replace("”", '"')
             .encode("ascii", errors="replace").decode("ascii"))


def trigger_escalation_email(row) -> tuple[int, str]:
    if not ESCALATION_JOB_ID:
        return (0, f"escalation job '{ESCALATION_JOB_NAME}' not found")
    try:
        run = w.jobs.run_now(job_id=int(ESCALATION_JOB_ID), notebook_params={
            "record_id":      _ascii(row.record_id),
            "source_table":   _ascii(row.source_table),
            "column_name":    _ascii(row.column_name),
            "bad_value":      _ascii(row.bad_value),
            "failure_reason": _ascii(row.failure_reason),
            "decided_by":     _ascii(row.decided_by),
            "notes":          _ascii(row.notes),
            "app_url":        APP_URL,
        })
        return (200, str(run.run_id))
    except Exception as e:
        return (-1, str(e))


def sql_str(s):
    if s is None:
        return "NULL"
    return "'" + str(s).replace("'", "''") + "'"


def apply_correction(row):
    """Parse original_row_json, swap in the new value for the bad column, INSERT into source table."""
    original = json.loads(row.original_row_json or "{}")
    if not original:
        raise RuntimeError("original_row_json missing")
    original[row.column_name] = row.new_value
    src_fqn = row.source_table
    src_table_short = src_fqn.split(".")[-1]

    if src_table_short == "events":
        cols = ["event_id", "event_type", "user_id", "zip_code", "occurred_at"]
        vals = [
            sql_str(original.get("event_id")),
            sql_str(original.get("event_type")),
            sql_str(original.get("user_id")),
            sql_str(original.get("zip_code")),
            f"CAST({sql_str(original.get('occurred_at'))} AS TIMESTAMP)",
        ]
    elif src_table_short == "customers":
        cols = ["customer_id", "name", "email", "signup_date", "country_code"]
        vals = [
            sql_str(original.get("customer_id")),
            sql_str(original.get("name")),
            sql_str(original.get("email")),
            f"CAST({sql_str(original.get('signup_date'))} AS DATE)",
            sql_str(original.get("country_code")),
        ]
    else:
        raise RuntimeError(f"unknown source table: {src_fqn}")

    spark.sql(f"INSERT INTO {src_fqn} ({', '.join(cols)}) VALUES ({', '.join(vals)})")


def mark_resolved(record_id, decision, decided_by, new_value, notes):
    spark.sql(f"""
        UPDATE {FQN}.dq_quarantine
        SET resolved = true,
            decision = '{decision}',
            resolved_at = current_timestamp(),
            resolved_by = {sql_str(decided_by)},
            new_value = {sql_str(new_value)},
            resolution_notes = {sql_str(notes)}
        WHERE record_id = '{record_id}'
    """)


def stamp_event(event_id, status, notes):
    spark.sql(f"""
        UPDATE {FQN}.triage_decision_events
        SET processed_at = current_timestamp(),
            processing_status = '{status}',
            processing_notes = {sql_str(notes)}
        WHERE event_id = '{event_id}'
    """)


def log_notification(event_id, channel, summary, http_status, error):
    spark.sql(f"""
        INSERT INTO {FQN}.slack_outbox
        (outbox_id, event_id, channel, message, sent_at, http_status, error)
        VALUES ('{uuid.uuid4()}', '{event_id}', {sql_str(channel)}, {sql_str(summary)},
                current_timestamp(), {http_status}, {sql_str(error)})
    """)


def build_summary(row) -> str:
    notes_part = f" — notes: {row.notes}" if row.notes else ""
    return (
        f"DQ escalation by {row.decided_by}: "
        f"{row.source_table}.{row.column_name} bad_value='{row.bad_value}' "
        f"({row.failure_reason}) record_id={row.record_id}{notes_part}"
    )


# COMMAND ----------

results = {"OK": 0, "FAILED": 0, "CORRECTED": 0, "REJECTED": 0, "ESCALATED": 0}

for r in events:
    print(f"Processing {r.event_id} ({r.decision} on {r.record_id})")
    try:
        if r.decision == "CORRECTED":
            apply_correction(r)
            mark_resolved(r.record_id, r.decision, r.decided_by, r.new_value, r.notes)
            results["CORRECTED"] += 1
        elif r.decision == "REJECTED":
            mark_resolved(r.record_id, r.decision, r.decided_by, None, r.notes)
            results["REJECTED"] += 1
        elif r.decision == "ESCALATED":
            summary = build_summary(r)
            status, run_or_err = trigger_escalation_email(r)
            err = "" if status == 200 else run_or_err
            log_notification(r.event_id, "email-job", summary, status, err if err else None)
            if status != 200:
                raise RuntimeError(f"escalation job trigger failed: {run_or_err}")
            mark_resolved(r.record_id, r.decision, r.decided_by, None, r.notes)
            results["ESCALATED"] += 1
        else:
            raise RuntimeError(f"unknown decision: {r.decision}")
        stamp_event(r.event_id, "OK", f"Applied {r.decision}")
        results["OK"] += 1
    except Exception as e:
        err = str(e)[:500]
        stamp_event(r.event_id, "FAILED", err)
        results["FAILED"] += 1
        print(f"  FAILED: {err}")

print(json.dumps(results, indent=2))

# COMMAND ----------

dbutils.notebook.exit(json.dumps(results))
