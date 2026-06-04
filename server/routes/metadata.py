from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from server.db import pool
from server import uc

router = APIRouter()


class CreateRequest(BaseModel):
    table_name: str
    column_name: str
    current_comment: Optional[str] = ""
    proposed_comment: str
    rationale: Optional[str] = ""
    requested_by: str


class RejectRequest(BaseModel):
    reviewer: str
    rejection_reason: str


class ApproveRequest(BaseModel):
    reviewer: str


@router.post("/metadata-requests")
def create(req: CreateRequest):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO metadata_change_requests
                (table_name, column_name, current_comment, proposed_comment, rationale, requested_by)
                VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, created_at""",
                (req.table_name, req.column_name, req.current_comment, req.proposed_comment, req.rationale, req.requested_by),
            )
            row = cur.fetchone()
        conn.commit()
    return {"id": row[0], "created_at": row[1].isoformat()}


@router.get("/metadata-requests")
def list_requests(requested_by: Optional[str] = None, status: Optional[str] = None):
    sql = """SELECT id, table_name, column_name, current_comment, proposed_comment, rationale,
             requested_by, status, reviewer, decision_at, rejection_reason, created_at
             FROM metadata_change_requests WHERE 1=1"""
    params = []
    if requested_by:
        sql += " AND requested_by = %s"
        params.append(requested_by)
    if status:
        sql += " AND status = %s"
        params.append(status)
    sql += " ORDER BY created_at DESC"

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    return {
        "requests": [
            {
                "id": r[0], "table_name": r[1], "column_name": r[2],
                "current_comment": r[3], "proposed_comment": r[4], "rationale": r[5],
                "requested_by": r[6], "status": r[7], "reviewer": r[8],
                "decision_at": r[9].isoformat() if r[9] else None,
                "rejection_reason": r[10],
                "created_at": r[11].isoformat(),
            } for r in rows
        ]
    }


@router.post("/metadata-requests/{req_id}/approve")
def approve(req_id: int, body: ApproveRequest):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT table_name, column_name, proposed_comment, status FROM metadata_change_requests WHERE id = %s",
                (req_id,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(404, "request not found")
            if row[3] != "PENDING":
                raise HTTPException(400, f"request already {row[3]}")
            table_name, column_name, proposed_comment = row[0], row[1], row[2]

    try:
        uc.alter_column_comment(table_name, column_name, proposed_comment)
    except Exception as e:
        raise HTTPException(500, f"UC alter failed: {e}")

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE metadata_change_requests SET status='APPROVED', reviewer=%s, decision_at=now()
                   WHERE id = %s""",
                (body.reviewer, req_id),
            )
        conn.commit()
    return {"ok": True}


@router.post("/metadata-requests/{req_id}/reject")
def reject(req_id: int, body: RejectRequest):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE metadata_change_requests SET status='REJECTED', reviewer=%s,
                   decision_at=now(), rejection_reason=%s
                   WHERE id = %s AND status = 'PENDING'""",
                (body.reviewer, body.rejection_reason, req_id),
            )
            if cur.rowcount == 0:
                raise HTTPException(400, "request not pending or not found")
        conn.commit()
    return {"ok": True}
