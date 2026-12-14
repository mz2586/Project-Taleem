"""ORM model for the notifications schema (see alembic 0034_notifications).

``notification`` — one in-app notification for one recipient. ``recipient_role`` /
``recipient_ref`` name who may read it (a learner, a guardian or a teacher); ``subject_ref`` is
the learner it is about (the pseudonymous ``student_ref``). ``kind`` is from a closed list and
``params`` holds only allowlisted references and codes — never free text. One notification per
recipient per event: ``(recipient_role, recipient_ref, dedupe_key)`` is unique. Exported and
erased with the learner (``subject_ref``) by the privacy context.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Float, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import NOTIFICATIONS_SCHEMA, NotificationsBase


class NotificationRow(NotificationsBase):
    __tablename__ = "notification"
    __table_args__ = (
        Index(
            "uq_notification_dedupe",
            "recipient_role",
            "recipient_ref",
            "dedupe_key",
            unique=True,
        ),
        Index("ix_notification_recipient", "recipient_role", "recipient_ref", "created_at"),
        Index("ix_notification_subject", "subject_ref"),
        {"schema": NOTIFICATIONS_SCHEMA},
    )

    notification_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    recipient_role: Mapped[str] = mapped_column(String(16), nullable=False)
    recipient_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    read_at: Mapped[float | None] = mapped_column(Float, nullable=True)
