import os
import uuid
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from server.db import pool
from server import uc

router = APIRouter()


class TriageDecision(BaseModel):
    record_id: str
    decision: str
    new_value: Optional[str] = None
    notes: Optional[str] = None
    decided_by: str


@router.get("/triage/queue")
def get_queue():
    pending = uc.list_quarantine_pending()
    counts = uc.quarantine_counts()
    return {
        "pending": pending,
        "counts": {
            "total":      int(counts.get("total", 0) or 0),
            "resolved":   int(counts.get("resolved", 0) or 0),
            "unresolved": int(counts.get("unresolved", 0) or 0),
            "corrected":  int(counts.get("corrected", 0) or 0),
            "rejected":   int(counts.get("rejected", 0) or 0),
            "escalated":  int(counts.get("escalated", 0) or 0),
            "pending":    len(pending),
            "in_flight":  int(counts.get("unresolved", 0) or 0) - len(pending),
        },
    }


@router.post("/triage/decisions")
def create_decision(d: TriageDecision):
    if d.decision not in ("CORRECTED", "REJECTED", "ESCALATED"):
        raise HTTPException(400, "invalid decision")

    event_id = str(uuid.uuid4())
    try:
        uc.append_decision_event(event_id, d.record_id, d.decision, d.new_value, d.notes, d.decided_by)
    except Exception as e:
        raise HTTPException(500, f"UC append failed: {e}")

    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO dq_triage_decisions (record_id, decision, new_value, notes, decided_by)
                       VALUES (%s, %s, %s, %s, %s)
                       ON CONFLICT (record_id) DO UPDATE SET
                         decision=EXCLUDED.decision, new_value=EXCLUDED.new_value,
                         notes=EXCLUDED.notes, decided_by=EXCLUDED.decided_by, decided_at=now()""",
                    (d.record_id, d.decision, d.new_value, d.notes, d.decided_by),
                )
            conn.commit()
    except Exception as e:
        print(f"Lakebase mirror write failed (non-fatal): {e}")

    return {"ok": True, "event_id": event_id}


@router.get("/triage/status")
def get_pipeline_status():
    s = uc.pipeline_status()
    return {
        "total_events":  int(s.get("total_events", 0) or 0),
        "pending":       int(s.get("pending", 0) or 0),
        "ok":            int(s.get("ok", 0) or 0),
        "failed":        int(s.get("failed", 0) or 0),
        "last_run_at":   s.get("last_run_at"),
    }


@router.post("/triage/run-now")
def run_now():
    try:
        run = uc.run_dispatcher_job()
        return {"ok": True, "run_id": run.run_id}
    except Exception as e:
        raise HTTPException(500, f"job trigger failed: {e}")


@router.get("/triage/decisions")
def list_decisions():
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT record_id, decision, new_value, notes, decided_by, decided_at
                   FROM dq_triage_decisions ORDER BY decided_at DESC LIMIT 200"""
            )
            rows = cur.fetchall()
    return {
        "decisions": [
            {
                "record_id": r[0], "decision": r[1], "new_value": r[2],
                "notes": r[3], "decided_by": r[4], "decided_at": r[5].isoformat(),
            } for r in rows
        ]
    }
