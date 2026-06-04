import os
import psycopg
from psycopg_pool import ConnectionPool
from server.config import get_workspace_client

w = get_workspace_client()

PG_SCHEMA = os.environ.get("PG_SCHEMA", "app_dqm")


class OAuthConnection(psycopg.Connection):
    @classmethod
    def connect(cls, conninfo="", **kwargs):
        endpoint_name = os.environ["ENDPOINT_NAME"]
        credential = w.database.generate_database_credential(
            request_id=os.urandom(8).hex(),
            instance_names=[endpoint_name],
        )
        kwargs["password"] = credential.token
        conn = super().connect(conninfo, **kwargs)
        with conn.cursor() as cur:
            cur.execute(f'SET search_path TO "{PG_SCHEMA}"')
        conn.commit()
        return conn


username = os.environ.get("PGUSER", "")
host = os.environ.get("PGHOST", "")
port = os.environ.get("PGPORT", "5432")
database = os.environ.get("PGDATABASE", "databricks_postgres")
sslmode = os.environ.get("PGSSLMODE", "require")

pool = ConnectionPool(
    conninfo=f"dbname={database} user={username} host={host} port={port} sslmode={sslmode}",
    connection_class=OAuthConnection,
    min_size=1,
    max_size=10,
    max_lifetime=2700,
    open=False,
)


def init_schema():
    """Tables are bootstrapped out-of-band by scripts/init_lakebase.sh.
    The app SP only has DML rights, not CREATE on the schema."""
    return
