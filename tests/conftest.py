import os

import pytest


@pytest.fixture(autouse=True)
def _clean_postgres():
    """When the suite runs against Postgres (DATABASE_URL set), start every test empty."""
    url = os.environ.get("DATABASE_URL", "")
    if url.startswith(("postgres://", "postgresql://")):
        import psycopg
        with psycopg.connect(url, autocommit=True) as c:
            for t in ("conversations", "messages", "timeline", "optouts"):
                c.execute(f"DROP TABLE IF EXISTS {t}")
    yield
