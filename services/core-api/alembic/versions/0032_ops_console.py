"""ops console: the safeguarding on-call roster + the platform_admin staff role

Revision ID: 0032_ops_console
Revises: 0031_academic_records
Create Date: 2026-12-14

Operations and governance tooling (master scope work package 11).

- ``ops.on_call_shift`` — the safeguarding on-call roster. One row per planned shift: the lead's
  ``staff_ref`` (pseudonymous; no FK across schemas), ``tier`` (primary / backup, CHECK), a
  half-open window with ``ends_at > starts_at`` (CHECK), who planned it, and — the only column the
  application ever writes after insert — when and by whom it was cancelled. No learner data.
- ``identity.staff_account`` role CHECK gains ``platform_admin`` (operator-provisioned exactly like
  the Studio roles and the safeguarding lead; 0010, 0012).

The identity audit log (``identity.audit_event``) is unchanged: it stays append-only, and the
console reads it through the existing ``ix_audit_actor_time`` / ``ix_audit_subject_time`` indexes.

Reversible. ``downgrade`` drops the roster table and restores the 0012 role CHECK; any
``platform_admin`` staff accounts are deleted first, because the restored CHECK cannot hold them
and the console they sign in to no longer exists (the 0012 precedent).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0032_ops_console"
down_revision: str | None = "0031_academic_records"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PREVIOUS_STAFF_ROLES = (
    "subject_author",
    "subject_expert",
    "instructional_designer",
    "a11y_specialist",
    "language_editor",
    "safety_officer",
    "curriculum_architect",
    "safeguarding_lead",
)
STAFF_ROLES = (*PREVIOUS_STAFF_ROLES, "platform_admin")
TIERS = ("primary", "backup")


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


UPGRADE_STATEMENTS: tuple[str, ...] = (
    "CREATE SCHEMA IF NOT EXISTS ops",
    f"""
    CREATE TABLE ops.on_call_shift (
        shift_id     varchar(64) PRIMARY KEY,
        staff_ref    varchar(64) NOT NULL,
        tier         varchar(16) NOT NULL,
        starts_at    double precision NOT NULL,
        ends_at      double precision NOT NULL,
        created_at   double precision NOT NULL,
        created_by   varchar(64) NOT NULL,
        cancelled_at double precision NULL,
        cancelled_by varchar(64) NULL,
        CONSTRAINT ck_on_call_tier CHECK (tier IN ({_in(TIERS)})),
        CONSTRAINT ck_on_call_window CHECK (ends_at > starts_at)
    )
    """,
    "CREATE INDEX ix_on_call_window ON ops.on_call_shift (ends_at, starts_at)",
    "COMMENT ON TABLE ops.on_call_shift IS "
    "'Safeguarding on-call roster. Staff refs and times only; shifts are cancelled, never deleted.'",
    "ALTER TABLE identity.staff_account DROP CONSTRAINT ck_staff_role",
    f"ALTER TABLE identity.staff_account ADD CONSTRAINT ck_staff_role "
    f"CHECK (role IN ({_in(STAFF_ROLES)}))",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ops.on_call_shift")
    op.execute("DELETE FROM identity.staff_account WHERE role = 'platform_admin'")
    op.execute("ALTER TABLE identity.staff_account DROP CONSTRAINT ck_staff_role")
    op.execute(
        f"ALTER TABLE identity.staff_account ADD CONSTRAINT ck_staff_role "
        f"CHECK (role IN ({_in(PREVIOUS_STAFF_ROLES)}))"
    )
