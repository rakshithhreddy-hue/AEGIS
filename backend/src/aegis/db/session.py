"""SQLite engine and session lifecycle management."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from aegis.core.config import get_settings
from aegis.db.models import Base

_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_engine(
            settings.db_url,
            connect_args={"check_same_thread": False, "timeout": 30},
            future=True,
        )

        @event.listens_for(_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()

    return _engine


def _apply_safe_column_migrations(engine) -> None:
    """Add newly introduced columns to existing local SQLite tables without data loss."""
    migrations = {
        "reference_models": [
            ("is_active", "BOOLEAN DEFAULT 0"),
            ("artifact_sha256", "VARCHAR(64) DEFAULT ''"),
        ],
        "inspections": [
            ("reliability_state", "VARCHAR(32) DEFAULT 'normal'"),
            ("human_decision", "VARCHAR(32) DEFAULT ''"),
            ("review_notes", "TEXT DEFAULT ''"),
            ("novelty_status", "VARCHAR(24) DEFAULT 'unavailable'"),
            ("novelty_score", "FLOAT"),
            ("novelty_threshold", "FLOAT"),
            ("novelty_calibration_id", "VARCHAR(64) DEFAULT ''"),
            ("novelty_experimental", "BOOLEAN DEFAULT 1"),
            ("novelty_warning_reason", "TEXT DEFAULT ''"),
            ("primary_novelty_disagreement", "BOOLEAN DEFAULT 0"),
            ("human_review_recommended", "BOOLEAN DEFAULT 0"),
        ],
    }
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table_name, cols in migrations.items():
            if table_name not in existing_tables:
                continue
            existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
            for col_name, col_def in cols:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


def init_db() -> None:
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    _apply_safe_column_migrations(engine)


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=get_engine(), autoflush=False, autocommit=False, expire_on_commit=False
        )
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def reset_db_state() -> None:
    """Dispose cached engine (used by isolated test fixtures)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None
