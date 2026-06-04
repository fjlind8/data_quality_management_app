# Databricks notebook source
# MAGIC %md
# MAGIC # Escalation Email Task
# MAGIC
# MAGIC Triggered once per ESCALATED triage decision. Prints the escalation details
# MAGIC so the Job's `on_success` email notification carries a link to a run page
# MAGIC where the steward (or whoever's on the recipient list) can see the full row.

# COMMAND ----------

dbutils.widgets.text("record_id",     "")
dbutils.widgets.text("source_table",  "")
dbutils.widgets.text("column_name",   "")
dbutils.widgets.text("bad_value",     "")
dbutils.widgets.text("failure_reason","")
dbutils.widgets.text("decided_by",    "")
dbutils.widgets.text("notes",         "")
dbutils.widgets.text("app_url",       "")

# COMMAND ----------

w = lambda k: dbutils.widgets.get(k)

print("=" * 64)
print("DATA QUALITY ESCALATION")
print("=" * 64)
print(f"Record ID         : {w('record_id')}")
print(f"Source table      : {w('source_table')}")
print(f"Column            : {w('column_name')}")
print(f"Bad value         : {w('bad_value')}")
print(f"Failure reason    : {w('failure_reason')}")
print(f"Escalated by      : {w('decided_by')}")
print(f"Steward notes     : {w('notes') or '(none)'}")
print()
print(f"Open the DQM app  : {w('app_url')}")
print("=" * 64)
