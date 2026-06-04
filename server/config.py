import os
from databricks.sdk import WorkspaceClient

IS_DATABRICKS_APP = bool(os.environ.get("DATABRICKS_APP_NAME"))


def _require(var: str) -> str:
    val = os.environ.get(var)
    if not val:
        raise RuntimeError(
            f"{var} is not set. In production it's injected via app.yaml; "
            "for local dev, `source .env` first."
        )
    return val


UC_CATALOG = _require("UC_CATALOG")
UC_SCHEMA = _require("UC_SCHEMA")
WAREHOUSE_ID = _require("DBSQL_WAREHOUSE_ID")


def get_workspace_client() -> WorkspaceClient:
    if IS_DATABRICKS_APP:
        return WorkspaceClient()
    return WorkspaceClient(profile=_require("DATABRICKS_PROFILE"))
