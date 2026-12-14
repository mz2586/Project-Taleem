"""SQL-backed safeguarding on-call roster (``ops.on_call_shift``).

Add, read and cancel only: there is no update of a shift's lead, tier or window and no delete, so
the roster's history stays as it was planned.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.on_call import OnCallShift, Tier
from .models import OnCallShiftRow


def _to_shift(row: OnCallShiftRow) -> OnCallShift:
    return OnCallShift(
        shift_id=row.shift_id,
        staff_ref=row.staff_ref,
        tier=Tier(row.tier),
        starts_at=row.starts_at,
        ends_at=row.ends_at,
        created_at=row.created_at,
        created_by=row.created_by,
        cancelled_at=row.cancelled_at,
        cancelled_by=row.cancelled_by,
    )


class SqlOnCallRoster:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, shift: OnCallShift) -> None:
        with self._sf() as session:
            session.add(
                OnCallShiftRow(
                    shift_id=shift.shift_id,
                    staff_ref=shift.staff_ref,
                    tier=shift.tier.value,
                    starts_at=shift.starts_at,
                    ends_at=shift.ends_at,
                    created_at=shift.created_at,
                    created_by=shift.created_by,
                )
            )
            session.commit()

    def get(self, shift_id: str) -> OnCallShift | None:
        with self._sf() as session:
            row = session.get(OnCallShiftRow, shift_id)
            return _to_shift(row) if row is not None else None

    def save_cancellation(self, shift: OnCallShift) -> None:
        with self._sf() as session:
            row = session.get(OnCallShiftRow, shift.shift_id)
            if row is None:
                return
            row.cancelled_at = shift.cancelled_at
            row.cancelled_by = shift.cancelled_by
            session.commit()

    def window(self, *, since: float, until: float, limit: int) -> list[OnCallShift]:
        """Shifts that overlap ``[since, until)``, cancelled ones included, earliest first."""
        with self._sf() as session:
            rows = session.scalars(
                select(OnCallShiftRow)
                .where(OnCallShiftRow.ends_at > since, OnCallShiftRow.starts_at < until)
                .order_by(OnCallShiftRow.starts_at, OnCallShiftRow.shift_id)
                .limit(limit)
            ).all()
            return [_to_shift(r) for r in rows]
