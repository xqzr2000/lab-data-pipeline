import os

import pytest

DATABASE_URL = os.environ.get("DATABASE_URL")


@pytest.mark.skipif(not DATABASE_URL, reason="DATABASE_URL not set (no Postgres available)")
def test_postgres_reachable():
    import psycopg

    with psycopg.connect(DATABASE_URL) as conn:
        assert conn.execute("SELECT 1").fetchone() == (1,)
