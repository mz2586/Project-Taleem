"""SQL store for notifications (one short transaction per call)."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from ...domain.notification import Notification
from .models import NotificationRow


def _domain(row: NotificationRow) -> Notification:
    return Notification(
        notification_id=row.notification_id,
        recipient_role=row.recipient_role,
        recipient_ref=row.recipient_ref,
        subject_ref=row.subject_ref,
        kind=row.kind,
        params=dict(row.params or {}),
        dedupe_key=row.dedupe_key,
        created_at=row.created_at,
        read_at=row.read_at,
    )


class SqlNotificationStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, notification: Notification) -> bool:
        with self._sf() as s:
            exists = s.scalar(
                select(NotificationRow.notification_id).where(
                    NotificationRow.recipient_role == notification.recipient_role,
                    NotificationRow.recipient_ref == notification.recipient_ref,
                    NotificationRow.dedupe_key == notification.dedupe_key,
                )
            )
            if exists is not None:
                return False
            s.add(
                NotificationRow(
                    notification_id=notification.notification_id,
                    recipient_role=notification.recipient_role,
                    recipient_ref=notification.recipient_ref,
                    subject_ref=notification.subject_ref,
                    kind=notification.kind,
                    params=dict(notification.params),
                    dedupe_key=notification.dedupe_key,
                    created_at=notification.created_at,
                    read_at=notification.read_at,
                )
            )
            try:
                s.commit()
            except IntegrityError:  # the same event delivered concurrently: one row wins
                s.rollback()
                return False
            return True

    def for_recipient(self, role: str, recipient_ref: str, limit: int) -> list[Notification]:
        with self._sf() as s:
            rows = s.scalars(
                select(NotificationRow)
                .where(
                    NotificationRow.recipient_role == role,
                    NotificationRow.recipient_ref == recipient_ref,
                )
                .order_by(NotificationRow.created_at.desc(), NotificationRow.notification_id.desc())
                .limit(limit)
            ).all()
            return [_domain(r) for r in rows]

    def get(self, notification_id: str) -> Notification | None:
        with self._sf() as s:
            row = s.get(NotificationRow, notification_id)
            return _domain(row) if row is not None else None

    def mark_read(self, notification_id: str, at: float) -> None:
        with self._sf() as s:
            s.execute(
                update(NotificationRow)
                .where(
                    NotificationRow.notification_id == notification_id,
                    NotificationRow.read_at.is_(None),
                )
                .values(read_at=at)
            )
            s.commit()
