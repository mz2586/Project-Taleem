"""SQLAlchemy foundations for the records-context persistence adapter.

Its own declarative base (contexts share no ORM metadata) and the ``records`` schema, translated
away on SQLite so the suite runs with no database server — the same pattern as the other contexts.
"""

from __future__ import annotations

from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

RECORDS_SCHEMA = "records"


class RecordsBase(DeclarativeBase):
    """Declarative base for all records-context ORM models."""


def records_engine_sharing(engine: Engine) -> Engine:
    """Reuse another context's engine (and pool) for the records schema; on SQLite the schema is
    translated away alongside whatever the source engine already translates."""
    if engine.dialect.name != "sqlite":
        return engine
    existing = dict(engine.get_execution_options().get("schema_translate_map") or {})
    return engine.execution_options(schema_translate_map={**existing, RECORDS_SCHEMA: None})


def create_records_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)
