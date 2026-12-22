import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).parent
DEFAULT_PATH = HERE.parent / "data.db"


def sql(name):
    return (HERE / "sql" / f"{name}.sql").read_text(encoding="utf-8")


def connect(path=None):
    conn = sqlite3.connect(path or os.environ.get("ANALYTICS_DB") or DEFAULT_PATH,
                           isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(conn):
    """Либо записывается всё вместе с пересчётом, либо ничего."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def create_schema(conn):
    conn.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
