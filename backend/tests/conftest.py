"""Shared test fixtures.

The suite is split into two kinds of test. Pure-analytics and provider tests need
no database and always run. Integration tests need the live PostgreSQL warehouse;
they are marked ``integration`` and skip cleanly (rather than fail) when the
database is unreachable, so ``pytest`` is green on a machine with no database and
thorough on one that has the warehouse loaded.
"""

from __future__ import annotations

import os

import pytest

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://ipl:ipl@localhost:5432/ipl_insight"
)


def _database_available() -> bool:
    """True if the warehouse answers and has rows. Cheap, cached per session."""
    try:
        from sqlalchemy import create_engine, text

        engine = create_engine(DATABASE_URL, pool_pre_ping=True)
        with engine.connect() as conn:
            count = conn.execute(text("SELECT COUNT(*) FROM deliveries")).scalar()
        engine.dispose()
        return bool(count and count > 0)
    except Exception:
        return False


DB_AVAILABLE = _database_available()

requires_db = pytest.mark.skipif(
    not DB_AVAILABLE,
    reason="PostgreSQL warehouse not available or not loaded; integration test skipped.",
)


@pytest.fixture(scope="session")
def client():
    """A FastAPI TestClient bound to the app. Session-scoped so the model
    registry and engine are created once for the whole integration run."""
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def db_session():
    """A raw SQLAlchemy session for tests that query the warehouse directly."""
    from app.db.session import get_sessionmaker

    Session = get_sessionmaker()
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="session")
def sample_match_id(db_session):
    """A match id that has two full innings, for momentum/report tests."""
    from sqlalchemy import text

    row = db_session.execute(
        text(
            """
            SELECT m.match_id
            FROM matches m
            JOIN innings i ON i.match_id = m.match_id
            WHERE m.result_type <> 'no_result'
            GROUP BY m.match_id
            HAVING COUNT(DISTINCT i.innings_no) = 2
            ORDER BY m.match_id
            LIMIT 1
            """
        )
    ).first()
    return row[0] if row else None
