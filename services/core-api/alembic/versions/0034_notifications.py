"""notifications schema: in-app notifications, one per recipient per event

Revision ID: 0034_notifications
Revises: 0031_academic_records
Create Date: 2026-12-14

NOTIFICATIONS_CONTRACT.md. Chained after ``0031_academic_records`` (the lead re-chains at
integration).

- ``notifications.notification`` — one in-app notification for one recipient: a learner
  (``student``), a guardian or a class teacher. ``subject_ref`` is the learner the notification
  is about (pseudonymous ``student_ref`` only). ``kind`` is from a closed list; ``params`` holds
  only allowlisted references and codes (never free text, never anything from a safeguarding
  concern). ``(recipient_role, recipient_ref, dedupe_key)`` is unique: an event delivered twice
  notifies once. Exported and erased with the learner by the privacy context; retention class
  ``notifications`` (period unset, purge disabled until M-Gov sets one).

Reversible. ``downgrade`` drops the table: notifications are derived alerts about records that
live elsewhere (homework, report cards, sittings), so dropping them loses only the alert and its
read state, never a record.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0034_notifications"
down_revision: str | None = "0031_academic_records"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Pinned equal to contexts/notifications/domain/notification.py by tests/test_notifications_domain.
KINDS = (
    "homework_assigned",
    "homework_marked",
    "homework_returned",
    "homework_submitted",
    "report_card_issued",
    "unit_check_done",
    "exam_done",
    "grade_promoted",
)
RECIPIENT_ROLES = ("student", "guardian", "teacher")
PREFIX = "ntf_"


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


UPGRADE_STATEMENTS: tuple[str, ...] = (
    "CREATE SCHEMA IF NOT EXISTS notifications",
    f"""
    CREATE TABLE notifications.notification (
        notification_id varchar(64) PRIMARY KEY,
        recipient_role  varchar(16) NOT NULL,
        recipient_ref   varchar(64) NOT NULL,
        subject_ref     varchar(64) NOT NULL,
        kind            varchar(32) NOT NULL,
        params          json NOT NULL,
        dedupe_key      varchar(160) NOT NULL,
        created_at      double precision NOT NULL,
        read_at         double precision,
        CONSTRAINT ck_notification_ref CHECK (left(notification_id, 4) = '{PREFIX}'),
        CONSTRAINT ck_notification_role CHECK (recipient_role IN ({_in(RECIPIENT_ROLES)})),
        CONSTRAINT ck_notification_kind CHECK (kind IN ({_in(KINDS)})),
        CONSTRAINT ck_notification_params CHECK (json_typeof(params) = 'object'),
        CONSTRAINT ck_notification_learner_self
            CHECK (recipient_role <> 'student' OR recipient_ref = subject_ref)
    )
    """,
    "CREATE UNIQUE INDEX uq_notification_dedupe "
    "ON notifications.notification (recipient_role, recipient_ref, dedupe_key)",
    "CREATE INDEX ix_notification_recipient "
    "ON notifications.notification (recipient_role, recipient_ref, created_at)",
    "CREATE INDEX ix_notification_subject ON notifications.notification (subject_ref)",
    "COMMENT ON TABLE notifications.notification IS "
    "'In-app notifications (kind + allowlisted refs, no free text) to a learner, guardian or "
    "class teacher. Pseudonymous refs only; exported and erased with the learner (subject_ref).'",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS notifications.notification")
    op.execute("DROP SCHEMA IF EXISTS notifications")
