"""SQLAlchemy repository for grade placements (``learning.grade_placement``, migration 0030).

Maps the pure ``PlacementRecord`` to its row and back. Optimistic-locked by ``lock_version``: two
concurrent answers to the same placement cannot both win; the loser is retried by the caller
(``retry_on_conflict``) against the latest state, which is what makes an answer count once.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...domain.grade_placement import (
    PlacementMode,
    PlacementRecord,
    RecordedResponse,
    RecordStatus,
)
from .models import GradePlacementRow


def _dicts(value: Any) -> list[dict[str, object]]:
    return [dict(d) for d in value if isinstance(d, dict)] if isinstance(value, list) else []


def _to_domain(row: GradePlacementRow) -> PlacementRecord:
    return PlacementRecord(
        placement_id=row.placement_id,
        student_ref=row.student_ref,
        pack_id=row.pack_id,
        mode=PlacementMode(row.mode),
        assisted=bool(row.assisted),
        declared_grade_key=row.declared_grade_key,
        subjects=tuple(str(s) for s in row.subjects or []),
        started_at=row.started_at,
        responses=[RecordedResponse.from_dict(d) for d in _dicts(row.responses)],
        status=RecordStatus(row.status),
        completed_at=row.completed_at,
        results=_dicts(row.results) if row.results is not None else None,
        path_seed=_dicts(row.path_seed) if row.path_seed is not None else None,
        lock_version=row.lock_version,
    )


def _apply(row: GradePlacementRow, record: PlacementRecord) -> None:
    # New containers so a JSON column change is always detected.
    row.status = record.status.value
    row.responses = [r.to_dict() for r in record.responses]
    row.results = [dict(r) for r in record.results] if record.results is not None else None
    row.path_seed = [dict(s) for s in record.path_seed] if record.path_seed is not None else None
    row.completed_at = record.completed_at


class SqlAlchemyGradePlacementRepository:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._rows: dict[str, GradePlacementRow] = {}

    def get(self, placement_id: str) -> PlacementRecord | None:
        row = self._session.get(GradePlacementRow, placement_id)
        if row is None:
            return None
        self._rows[row.placement_id] = row
        return _to_domain(row)

    def for_student(self, student_ref: str) -> list[PlacementRecord]:
        """Every placement of the learner, oldest first."""
        rows = self._session.execute(
            select(GradePlacementRow)
            .where(GradePlacementRow.student_ref == student_ref)
            .order_by(GradePlacementRow.started_at, GradePlacementRow.placement_id)
        ).scalars()
        out: list[PlacementRecord] = []
        for row in rows:
            self._rows[row.placement_id] = row
            out.append(_to_domain(row))
        return out

    def latest(self, student_ref: str) -> PlacementRecord | None:
        records = self.for_student(student_ref)
        return records[-1] if records else None

    def add(self, record: PlacementRecord) -> None:
        row = GradePlacementRow(
            placement_id=record.placement_id,
            student_ref=record.student_ref,
            pack_id=record.pack_id,
            mode=record.mode.value,
            assisted=record.assisted,
            declared_grade_key=record.declared_grade_key,
            subjects=list(record.subjects),
            started_at=record.started_at,
        )
        _apply(row, record)
        self._session.add(row)
        self._rows[row.placement_id] = row

    def save(self, record: PlacementRecord) -> None:
        """Write a placement loaded through this repository (its row is tracked)."""
        row = self._rows.get(record.placement_id)
        if row is None:
            raise KeyError(f"placement {record.placement_id} was not loaded in this unit of work")
        _apply(row, record)
