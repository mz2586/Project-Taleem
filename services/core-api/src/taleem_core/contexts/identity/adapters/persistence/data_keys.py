"""SQL ``DataKeyStore`` over ``identity.data_key`` (alembic 0035; ``auth/envelope.py``).

Every operation runs in the caller's session, so a new data key commits or rolls back with the row
it protects, and a crypto-shred commits with the erasure that requested it. A first write for a
subject that two transactions race on inserts once (``ON CONFLICT DO NOTHING`` on PostgreSQL and
SQLite); the loser reads the winner's key instead of failing.
"""

from __future__ import annotations

import base64
from typing import Any

from sqlalchemy import Table, delete, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from .....auth.envelope import WrappedKey
from .models import DataKeyRow

_TABLE: Table = DataKeyRow.__table__  # type: ignore[assignment]
_COLUMNS = (
    _TABLE.c.key_id,
    _TABLE.c.subject_ref,
    _TABLE.c.kek_id,
    _TABLE.c.wrapped_key,
    _TABLE.c.created_at,
)


def _to_key(row: Any) -> WrappedKey:
    key_id, subject_ref, kek_id, wrapped, created_at = tuple(row)
    return WrappedKey(
        key_id=str(key_id),
        subject_ref=str(subject_ref),
        kek_id=str(kek_id),
        wrapped=base64.b64decode(str(wrapped)),
        created_at=float(created_at),
    )


class SqlDataKeyStore:
    def for_subject(self, session: Session, subject_ref: str) -> WrappedKey | None:
        row = session.execute(select(*_COLUMNS).where(_TABLE.c.subject_ref == subject_ref)).first()
        return _to_key(row) if row is not None else None

    def by_id(self, session: Session, key_id: str) -> WrappedKey | None:
        row = session.execute(select(*_COLUMNS).where(_TABLE.c.key_id == key_id)).first()
        return _to_key(row) if row is not None else None

    def insert_if_absent(self, session: Session, key: WrappedKey) -> None:
        values = {
            "key_id": key.key_id,
            "subject_ref": key.subject_ref,
            "kek_id": key.kek_id,
            "wrapped_key": base64.b64encode(key.wrapped).decode("ascii"),
            "created_at": key.created_at,
        }
        dialect = session.get_bind().dialect.name
        if dialect == "postgresql":
            session.execute(
                pg_insert(_TABLE)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["subject_ref"])
            )
        elif dialect == "sqlite":
            session.execute(
                sqlite_insert(_TABLE)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["subject_ref"])
            )
        else:  # pragma: no cover - only PostgreSQL and SQLite are supported
            session.execute(insert(_TABLE).values(**values))

    def delete_subject(self, session: Session, subject_ref: str) -> int:
        result = session.execute(delete(_TABLE).where(_TABLE.c.subject_ref == subject_ref))
        return int(getattr(result, "rowcount", 0) or 0)
