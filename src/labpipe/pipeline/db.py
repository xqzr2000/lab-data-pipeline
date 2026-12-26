"""PostgreSQL schema management helpers for lab-data-pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any

DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parents[3] / "db" / "schema.sql"


def load_schema_sql(schema_path: Path | None = None) -> str:
    """Read the repository's PostgreSQL schema DDL as text."""
    path = schema_path or DEFAULT_SCHEMA_PATH
    return path.read_text(encoding="utf-8")


def apply_schema(conn: Any, schema_path: Path | None = None) -> None:
    """Execute db/schema.sql against an open psycopg connection."""
    ddl = load_schema_sql(schema_path)
    with conn.cursor() as cur:
        cur.execute(ddl)
    conn.commit()
