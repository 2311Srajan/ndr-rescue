import os

import pytest


TABLES = ("conversations", "messages", "timeline", "optouts")


def empty_postgres():
    """Drop our tables when the suite runs against Postgres. Does nothing on SQLite."""
    url = os.environ.get("DATABASE_URL", "")
    if url.startswith(("postgres://", "postgresql://")):
        import psycopg
        with psycopg.connect(url, autocommit=True) as c:
            for t in TABLES:
                c.execute(f"DROP TABLE IF EXISTS {t}")


@pytest.fixture(autouse=True)
def _clean_postgres():
    """Start every test with an empty database."""
    empty_postgres()
    yield
