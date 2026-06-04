import os
import time
from server.config import get_workspace_client, WAREHOUSE_ID, UC_CATALOG, UC_SCHEMA
from databricks.sdk.service.sql import StatementState

w = get_workspace_client()


def execute_sql(statement: str, catalog: str = UC_CATALOG, schema: str = UC_SCHEMA):
    resp = w.statement_execution.execute_statement(
        statement=statement,
        warehouse_id=WAREHOUSE_ID,
        catalog=catalog,
        schema=schema,
        wait_timeout="30s",
    )
    statement_id = resp.statement_id
    state = resp.status.state if resp.status else None

    deadline = time.time() + 60
    while state in (StatementState.PENDING, StatementState.RUNNING) and time.time() < deadline:
        time.sleep(0.5)
        resp = w.statement_execution.get_statement(statement_id)
        state = resp.status.state if resp.status else None

    if state != StatementState.SUCCEEDED:
        err = resp.status.error.message if resp.status and resp.status.error else f"state={state}"
        raise RuntimeError(f"SQL failed: {err}")
    return resp


def rows_from(resp):
    if not resp.result or not resp.result.data_array:
        return []
    cols = [c.name for c in resp.manifest.schema.columns] if resp.manifest and resp.manifest.schema else []
    return [dict(zip(cols, r)) for r in resp.result.data_array]


def list_tables():
    resp = execute_sql(f"SHOW TABLES IN `{UC_CATALOG}`.`{UC_SCHEMA}`")
    excluded = {"dq_quarantine"}
    return sorted(
        r["tableName"] for r in rows_from(resp)
        if r.get("tableName") and r["tableName"] not in excluded
    )


def describe_table(table_name: str):
    fqn = f"`{UC_CATALOG}`.`{UC_SCHEMA}`.`{table_name}`"
    resp = execute_sql(f"DESCRIBE TABLE {fqn}")
    out = []
    for r in rows_from(resp):
        col = r.get("col_name") or r.get("name")
        if not col or col.startswith("#") or col == "":
            continue
        out.append({
            "column_name": col,
            "data_type": r.get("data_type") or r.get("type"),
            "comment": r.get("comment") or "",
        })
    return out


def alter_column_comment(table_name: str, column_name: str, comment: str):
    fqn = f"`{UC_CATALOG}`.`{UC_SCHEMA}`.`{table_name}`"
    safe = comment.replace("'", "''")
    execute_sql(f"ALTER TABLE {fqn} ALTER COLUMN `{column_name}` COMMENT '{safe}'")


FQN = f"`{UC_CATALOG}`.`{UC_SCHEMA}`"


def list_quarantine_pending():
    resp = execute_sql(f"""
        SELECT q.record_id, q.source_table, q.column_name, q.bad_value, q.failure_reason,
               CAST(q.flagged_at AS STRING) AS flagged_at,
               latest.processing_status AS prev_status
        FROM {FQN}.dq_quarantine q
        LEFT JOIN (
          SELECT record_id, event_id, processing_status,
                 row_number() OVER (PARTITION BY record_id ORDER BY decided_at DESC) rn
          FROM {FQN}.triage_decision_events
        ) latest ON q.record_id = latest.record_id AND latest.rn = 1
        WHERE NOT q.resolved
          AND (latest.event_id IS NULL OR latest.processing_status = 'FAILED')
        ORDER BY q.flagged_at DESC
    """)
    return rows_from(resp)


def quarantine_counts():
    resp = execute_sql(f"""
        SELECT
          count(*) AS total,
          count_if(resolved) AS resolved,
          count_if(NOT resolved) AS unresolved,
          count_if(decision = 'CORRECTED') AS corrected,
          count_if(decision = 'REJECTED')  AS rejected,
          count_if(decision = 'ESCALATED') AS escalated
        FROM {FQN}.dq_quarantine
    """)
    rows = rows_from(resp)
    return rows[0] if rows else {}


def in_flight_count():
    resp = execute_sql(f"""
        SELECT count(*) FROM (
          SELECT record_id, processing_status,
                 row_number() OVER (PARTITION BY record_id ORDER BY decided_at DESC) rn
          FROM {FQN}.triage_decision_events
        ) WHERE rn = 1 AND processing_status IS NULL
    """)
    rows = resp.result.data_array if resp.result else [[0]]
    return int(rows[0][0]) if rows else 0


def append_decision_event(event_id, record_id, decision, new_value, notes, decided_by):
    safe_value = (new_value or "").replace("'", "''")
    safe_notes = (notes or "").replace("'", "''")
    new_value_sql = "NULL" if new_value is None else f"'{safe_value}'"
    notes_sql = "NULL" if notes is None else f"'{safe_notes}'"
    execute_sql(f"""
        INSERT INTO {FQN}.triage_decision_events
        (event_id, record_id, decision, new_value, notes, decided_by, decided_at,
         processed_at, processing_status, processing_notes)
        VALUES ('{event_id}', '{record_id}', '{decision}', {new_value_sql}, {notes_sql},
                '{decided_by.replace("'", "''")}', current_timestamp(),
                NULL, NULL, NULL)
    """)


def pipeline_status():
    resp = execute_sql(f"""
        WITH latest AS (
          SELECT max(processed_at) AS last_run FROM {FQN}.triage_decision_events
        )
        SELECT
          count(*) AS total_events,
          count_if(processed_at IS NULL) AS pending,
          count_if(processing_status = 'OK') AS ok,
          count_if(processing_status = 'FAILED'
                   AND processed_at >= (SELECT last_run FROM latest) - INTERVAL 1 MINUTE) AS failed,
          CAST((SELECT last_run FROM latest) AS STRING) AS last_run_at
        FROM {FQN}.triage_decision_events
    """)
    rows = rows_from(resp)
    return rows[0] if rows else {}


DISPATCHER_JOB_NAME = os.environ.get("DISPATCHER_JOB_NAME", "dqm-triage-dispatcher")
_cached_job_id = None


def _find_dispatcher_job_id():
    global _cached_job_id
    if _cached_job_id:
        return _cached_job_id
    for j in w.jobs.list():
        nm = j.settings.name if j.settings else None
        if nm and (nm == DISPATCHER_JOB_NAME or nm.endswith(DISPATCHER_JOB_NAME)):
            _cached_job_id = j.job_id
            return _cached_job_id
    return None


def run_dispatcher_job():
    job_id = _find_dispatcher_job_id()
    if not job_id:
        raise RuntimeError(f"job '{DISPATCHER_JOB_NAME}' not found in workspace")
    return w.jobs.run_now(job_id=int(job_id))
