"""Test helper: open a column that is sealed at rest (envelope encryption, alembic 0035).

Tests that inspect raw ORM rows read ciphertext for the sealed columns; ``plain`` asserts the
stored value is sealed and returns its plaintext, using the process cipher the app installed.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from sqlalchemy import inspect

from taleem_core.auth.envelope import field_cipher, is_sealed


def plain(app: FastAPI, row: Any, column: str) -> str:
    stored = getattr(row, column)
    if stored in (None, ""):
        return "" if stored is None else stored
    assert is_sealed(stored), f"{column} must be sealed at rest"
    table = row.__table__
    (row_id,) = inspect(row).identity
    with app.state.identity_session_factory() as session:
        return field_cipher().open(
            session,
            table=f"{table.schema}.{table.name}",
            column=column,
            row_id=str(row_id),
            stored=stored,
        )
