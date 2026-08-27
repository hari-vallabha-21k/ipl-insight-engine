"""Engine and session factory.

The engine is created lazily rather than at import time. That is not a stylistic
choice: the ETL's ``--dry-run`` mode and the pure-analytics unit tests must be
runnable in CI without a database or even a DBAPI driver installed, and an
eagerly constructed engine imports psycopg the moment the module is touched.
Lazy construction also means a bad DATABASE_URL surfaces at first use with a
clear traceback rather than at interpreter start.

``pool_pre_ping`` is on because the target deployment (Neon) closes idle
connections aggressively; a stale pooled connection would otherwise surface as a
500 on the first request after a quiet period.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Process-wide engine, built on first use."""
    return create_engine(
        settings.sync_database_url,
        echo=settings.db_echo,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout_seconds,
        pool_recycle=settings.db_pool_recycle_seconds,
        future=True,
    )


@lru_cache(maxsize=1)
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )


def get_db() -> Iterator[Session]:
    """FastAPI dependency. Yields a session and always closes it."""
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope for scripts and the ETL. Commits or rolls back."""
    db = get_sessionmaker()()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
