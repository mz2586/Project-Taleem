"""Notifications store: in-app notifications about a learner (alembic 0034_notifications).

``notifications.notification`` names a learner in two ways: as the recipient (the learner's own
notifications, ``recipient_role = 'student'``) and as the subject (every notification about the
learner — their own, their guardian's and their class teacher's). All of them are exported to the
guardian and erased with the learner; a notification never holds free text, only a kind and
allowlisted references. For retention they are the ``notifications`` class, dated by
``created_at`` (purge stays disabled until M-Gov sets a period).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.sql.elements import ColumnElement

from ...notifications.adapters.persistence.models import NotificationRow
from ..domain.policy import RetainedSet
from ._rows import affected, row_dict


def _about(ref: str) -> ColumnElement[bool]:
    return or_(
        NotificationRow.subject_ref == ref,
        and_(NotificationRow.recipient_role == "student", NotificationRow.recipient_ref == ref),
    )


class NotificationsLearnerData:
    name = "notifications"

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def covers(self) -> tuple[str, ...]:
        return ("notifications.notification",)

    def export(self, student_ref: str) -> dict[str, Any]:
        with self._sf() as s:
            rows = s.scalars(
                select(NotificationRow)
                .where(_about(student_ref))
                .order_by(NotificationRow.created_at, NotificationRow.notification_id)
            ).all()
            return {"notifications": [row_dict(r) for r in rows], "withheld": []}

    def erase(self, student_ref: str, retained: RetainedSet) -> dict[str, int]:
        with self._sf() as s, s.begin():
            gone = s.execute(delete(NotificationRow).where(_about(student_ref)))
        return {"notification": affected(gone)}

    def remaining(self, student_ref: str) -> dict[str, int]:
        with self._sf() as s:
            n = s.scalar(
                select(func.count()).select_from(NotificationRow).where(_about(student_ref))
            )
            return {"notification": int(n or 0)}

    def count_older_than(self, data_class: str, cutoff: float) -> int | None:
        if data_class != "notifications":
            return None
        with self._sf() as s:
            return int(
                s.scalar(
                    select(func.count())
                    .select_from(NotificationRow)
                    .where(NotificationRow.created_at < cutoff)
                )
                or 0
            )

    def blockers(self) -> list[str]:
        return []
