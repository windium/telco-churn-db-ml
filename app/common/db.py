"""Small database helper shared by the ML job, the benchmark and the web app."""
import os
import time

import pandas as pd
import psycopg

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://telco:telco_pass@localhost:5432/telco"
)


def connect(retries: int = 30, delay: float = 2.0) -> psycopg.Connection:
    """Open a connection, waiting until PostgreSQL accepts connections."""
    last_error = None
    for _ in range(retries):
        try:
            return psycopg.connect(DATABASE_URL)
        except psycopg.OperationalError as exc:  # database still starting
            last_error = exc
            time.sleep(delay)
    raise RuntimeError(f"Could not connect to the database: {last_error}")


def query_df(conn: psycopg.Connection, sql: str, params=None) -> pd.DataFrame:
    """Run a SELECT and return the rows as a pandas DataFrame."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        columns = [col.name for col in cur.description]
        rows = cur.fetchall()
    return pd.DataFrame(rows, columns=columns)
