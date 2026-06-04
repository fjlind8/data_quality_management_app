from fastapi import APIRouter, HTTPException
from server import uc

router = APIRouter()


@router.get("/tables")
def list_tables():
    return {"tables": uc.list_tables()}


@router.get("/tables/{table_name}/columns")
def get_columns(table_name: str):
    try:
        return {"columns": uc.describe_table(table_name)}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.get("/quarantine")
def get_quarantine():
    try:
        return {"rows": uc.list_quarantine_pending()}
    except Exception as e:
        raise HTTPException(500, str(e))
