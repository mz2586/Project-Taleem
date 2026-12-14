"""SQLAlchemy foundations for the notifications-context persistence adapter.

Its own declarative base (contexts share no ORM metadata) and the ``notifications`` schema,
translated away on SQLite so the suite runs with no database server — the same pattern as the
other contexts.
"""

from __future__ import annotations

from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

NOTIFICATIONS_SCHEMA = "notifications"


class NotificationsBase(DeclarativeBase):
    """Declarative base for all notifications-context ORM models."""


def notifications_engine_sharing(engine: Engine) -> Engine:
    """Reuse another context's engine (and pool); on SQLite the schema is translated away
    alongside whatever the source engine already translates."""
    if engine.dialect.name != "sqlite":
        return engine
    existing = dict(engine.get_execution_options().get("schema_translate_map") or {})
    return engine.execution_options(schema_translate_map={**existing, NOTIFICATIONS_SCHEMA: None})


def create_notifications_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)
