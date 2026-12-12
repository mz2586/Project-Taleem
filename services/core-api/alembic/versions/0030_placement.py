"""learning.grade_placement: diagnostic grade placement per subject

Revision ID: 0030_placement
Revises: 0029_offline_packages
Create Date: 2026-12-12

A new learner of any age is placed at a grade and unit per subject by a short adaptive test over
published lessons' items (``contexts/learning/domain/grade_placement.py``); the result seeds where
each subject's path starts and which prerequisite gaps are revisited first.

- ``learning.grade_placement`` — C2 learning records keyed by the pseudonymous ``student_ref``.
  ``responses`` is the diagnostic evidence: each asked item's curriculum tags (grade, unit,
  objective, modality — never an answer key), the server-side outcome, when, and who answered
  (``learner`` or ``guardian``). ``results`` (per subject: grade key, unit, confidence, gaps) and
  ``path_seed`` are written when the placement completes. ``mode`` is ``standard`` or
  ``early_years`` (oral / picture items only, ``assisted``). A partial unique index allows at most
  one ``in_progress`` placement per learner; ``lock_version`` is the optimistic lock that makes an
  answer count once. Exported and erased with the learner by the privacy context, and covered by
  its completeness gate.

Reversible, but ``downgrade`` **refuses** while any placement exists: a placement is part of a
learner's learning record, and a schema rollback must never silently destroy one.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0030_placement"
down_revision: str | None = "0029_offline_packages"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES: tuple[str, ...] = ("in_progress", "completed")
MODES: tuple[str, ...] = ("standard", "early_years")
PREFIX = "gpl_"
INDEXES: tuple[str, ...] = ("ix_grade_placement_student", "uq_grade_placement_in_progress")


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


UPGRADE_STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE learning.grade_placement (
        placement_id       varchar(64) PRIMARY KEY,
        student_ref        varchar(64) NOT NULL,
        pack_id            varchar(32) NOT NULL,
        mode               varchar(16) NOT NULL,
        assisted           boolean NOT NULL DEFAULT false,
        declared_grade_key varchar(16),
        subjects           jsonb NOT NULL DEFAULT '[]'::jsonb,
        responses          jsonb NOT NULL DEFAULT '[]'::jsonb,
        results            jsonb,
        path_seed          jsonb,
        status             varchar(16) NOT NULL,
        started_at         double precision NOT NULL,
        completed_at       double precision,
        lock_version       integer NOT NULL DEFAULT 1,
        CONSTRAINT ck_grade_placement_status CHECK (status IN ({_in(STATUSES)})),
        CONSTRAINT ck_grade_placement_mode CHECK (mode IN ({_in(MODES)})),
        CONSTRAINT ck_grade_placement_ref CHECK (substr(placement_id, 1, 4) = '{PREFIX}')
    )
    """,
    "CREATE INDEX ix_grade_placement_student "
    "ON learning.grade_placement (student_ref, started_at)",
    "CREATE UNIQUE INDEX uq_grade_placement_in_progress "
    "ON learning.grade_placement (student_ref) WHERE status = 'in_progress'",
    "COMMENT ON TABLE learning.grade_placement IS "
    "'Grade placements (C2 learning records): asked items as curriculum tags (never an answer "
    "key), outcomes, who answered, per-subject results and the path seed. Pseudonymous refs "
    "only; exported and erased with the learner.'",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DROP INDEX IF EXISTS learning.uq_grade_placement_in_progress",
    "DROP INDEX IF EXISTS learning.ix_grade_placement_student",
    "DROP TABLE IF EXISTS learning.grade_placement",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    bind = op.get_bind()
    exists = bind.exec_driver_sql(
        "SELECT to_regclass('learning.grade_placement') IS NOT NULL"
    ).scalar()
    count = (
        bind.exec_driver_sql("SELECT count(*) FROM learning.grade_placement").scalar()
        if exists
        else 0
    )
    if count:
        raise RuntimeError(
            f"refusing to downgrade 0030_placement: {count} grade placement(s) exist and would "
            "be deleted; export (and, if appropriate, erase through the privacy flow) first"
        )
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
