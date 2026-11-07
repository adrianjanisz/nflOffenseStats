"""DuckDB storage. One file at data/nfl.duckdb; rebuildable from the ingest jobs."""
import threading

import duckdb
import pandas as pd

from . import config

_conn: duckdb.DuckDBPyConnection | None = None
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS ingest_runs (
    source VARCHAR, season INTEGER, started_at TIMESTAMP, finished_at TIMESTAMP,
    status VARCHAR, rows INTEGER, error VARCHAR
);
CREATE TABLE IF NOT EXISTS yahoo_fpa (
    season INTEGER, pos VARCHAR, mode VARCHAR, team VARCHAR, rank INTEGER,
    pts_against DOUBLE, stats JSON, fetched_at TIMESTAMP
);
"""


def conn() -> duckdb.DuckDBPyConnection:
    """Shared connection; use a cursor per request/thread."""
    global _conn
    if _conn is None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        _conn = duckdb.connect(str(config.DB_PATH))
        _conn.execute(SCHEMA)
    return _conn


def cursor() -> duckdb.DuckDBPyConnection:
    return conn().cursor()


def table_exists(name: str) -> bool:
    return bool(
        cursor().execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [name]
        ).fetchone()[0]
    )


def replace_season(table: str, season: int, df: pd.DataFrame) -> int:
    """Idempotent write: replace this season's rows in `table` with `df`.

    The table is rebuilt with UNION ALL BY NAME so column types are unified between old and new
    rows (e.g. a column that was all-empty the first time, or a column added by a source later).
    Tables are small (a few MB per season), so the rewrite is cheap. Runs in one transaction.
    """
    with _lock:
        cur = cursor()
        cur.register("incoming", df)
        try:
            if not table_exists(table):
                cur.execute(f"CREATE TABLE {table} AS SELECT * FROM incoming")
            else:
                cur.execute("BEGIN")
                try:
                    cur.execute(
                        f"CREATE OR REPLACE TABLE {table} AS "
                        f"SELECT * FROM {table} WHERE season IS DISTINCT FROM ? "
                        f"UNION ALL BY NAME SELECT * FROM incoming",
                        [season],
                    )
                    cur.execute("COMMIT")
                except Exception:
                    cur.execute("ROLLBACK")
                    raise
        finally:
            cur.unregister("incoming")
    return len(df)


def query_df(sql: str, params: list | None = None) -> pd.DataFrame:
    return cursor().execute(sql, params or []).df()


def close() -> None:
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None
