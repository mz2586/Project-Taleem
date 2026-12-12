"""learning.exam_sitting + learning.grade_promotion: end-of-grade examinations and promotion

Revision ID: 0025_end_of_grade_exams
Revises: 0024_media_blob
Create Date: 2026-12-12

EXAMINATION_CONTRACT.md §2 and §3. An end-of-grade examination is the internal, non-accredited
promotion gate of the AI-led school: one per grade and subject, built from the published lessons'
auto-scored items; a **sitting** is one attempt at it.

- ``learning.exam_sitting`` — C2 learning records keyed by the pseudonymous ``student_ref``.
  ``items`` is the frozen paper (item and lesson references, each pinned to the lesson version it
  was drawn from — never an answer key); ``blueprint`` the public blueprint it was drawn from;
  ``answers`` maps each item ref to the learner's answer and its server-side outcome; ``result``
  the score with the per-objective breakdown once submitted. ``status`` is one of ``in_progress``
  / ``passed`` / ``failed`` / ``incomplete``. A partial unique index allows at most one
  ``in_progress`` sitting per learner (one examination at a time); ``lock_version`` is the
  optimistic lock that makes answering an item once idempotent under concurrency.
- ``learning.grade_promotion`` — the promotion events of the academic record: one per learner and
  grade, written when every examinable subject is passed. ``accredited`` is false by CHECK: a
  Taleem promotion is never a recognized qualification.

Both are exported and erased with the learner by the privacy context and covered by its
completeness gate.

Revises ``0024_media_blob`` (on main); renumber at merge if the chain differs.

Reversible, but ``downgrade`` **refuses** while any sitting or promotion exists: both are part of
a learner's academic record, and a schema rollback must never silently destroy one.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0025_end_of_grade_exams"
down_revision: str | None = "0024_media_blob"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SITTING_STATUSES: tuple[str, ...] = ("in_progress", "passed", "failed", "incomplete")
EXAM_KINDS: tuple[str, ...] = ("end_of_grade",)
EXAM_PREFIX = "exs_"
PROMOTION_PREFIX = "gpr_"
TABLES: tuple[str, ...] = ("exam_sitting", "grade_promotion")
INDEXES: tuple[str, ...] = ("ix_exam_student", "ix_exam_subject", "uq_exam_in_progress")


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


UPGRADE_STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE learning.exam_sitting (
        sitting_id    varchar(64) PRIMARY KEY,
        student_ref   varchar(64) NOT NULL,
        pack_id       varchar(32) NOT NULL,
        grade_key     varchar(16) NOT NULL,
        subject_key   varchar(64) NOT NULL,
        subject_title jsonb NOT NULL DEFAULT '{{}}'::jsonb,
        kind          varchar(16) NOT NULL,
        status        varchar(16) NOT NULL,
        items         jsonb NOT NULL DEFAULT '[]'::jsonb,
        blueprint     jsonb NOT NULL DEFAULT '{{}}'::jsonb,
        answers       jsonb NOT NULL DEFAULT '{{}}'::jsonb,
        pass_percent  integer NOT NULL,
        time_limit_s  integer NOT NULL,
        started_at    double precision NOT NULL,
        expires_at    double precision NOT NULL,
        finished_at   double precision,
        result        jsonb,
        lock_version  integer NOT NULL DEFAULT 1,
        CONSTRAINT ck_exam_status CHECK (status IN ({_in(SITTING_STATUSES)})),
        CONSTRAINT ck_exam_kind CHECK (kind IN ({_in(EXAM_KINDS)})),
        CONSTRAINT ck_exam_pass_percent CHECK (pass_percent BETWEEN 1 AND 100),
        CONSTRAINT ck_exam_time_limit CHECK (time_limit_s > 0),
        CONSTRAINT ck_exam_window CHECK (expires_at > started_at),
        CONSTRAINT ck_exam_ref CHECK (substr(sitting_id, 1, 4) = '{EXAM_PREFIX}')
    )
    """,
    "CREATE INDEX ix_exam_student ON learning.exam_sitting (student_ref, started_at)",
    "CREATE INDEX ix_exam_subject ON learning.exam_sitting (student_ref, grade_key, subject_key)",
    "CREATE UNIQUE INDEX uq_exam_in_progress "
    "ON learning.exam_sitting (student_ref) WHERE status = 'in_progress'",
    "COMMENT ON TABLE learning.exam_sitting IS "
    "'End-of-grade examination sittings (C2 learning records): the frozen paper as references "
    "pinned to lesson versions (never an answer key), the learner''s answers and the server-side "
    "score. Internal, not accredited. Pseudonymous refs only; exported and erased with the "
    "learner.'",
    f"""
    CREATE TABLE learning.grade_promotion (
        promotion_id    varchar(64) PRIMARY KEY,
        student_ref     varchar(64) NOT NULL,
        pack_id         varchar(32) NOT NULL,
        grade_key       varchar(16) NOT NULL,
        promoted_at     double precision NOT NULL,
        overall_percent double precision NOT NULL,
        subjects        jsonb NOT NULL DEFAULT '[]'::jsonb,
        unexamined      jsonb NOT NULL DEFAULT '[]'::jsonb,
        accredited      boolean NOT NULL DEFAULT false,
        CONSTRAINT ck_promotion_not_accredited CHECK (accredited = false),
        CONSTRAINT ck_promotion_ref CHECK (substr(promotion_id, 1, 4) = '{PROMOTION_PREFIX}'),
        CONSTRAINT uq_promotion_student_grade UNIQUE (student_ref, grade_key)
    )
    """,
    "COMMENT ON TABLE learning.grade_promotion IS "
    "'Promotion events of the academic record (one per learner and grade), internal to Taleem "
    "and never accredited. Pseudonymous refs only; exported and erased with the learner.'",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DROP TABLE IF EXISTS learning.grade_promotion",
    "DROP INDEX IF EXISTS learning.uq_exam_in_progress",
    "DROP INDEX IF EXISTS learning.ix_exam_subject",
    "DROP INDEX IF EXISTS learning.ix_exam_student",
    "DROP TABLE IF EXISTS learning.exam_sitting",
)


_COUNTS: dict[str, tuple[str, str]] = {
    "exam_sitting": (
        "SELECT to_regclass('learning.exam_sitting') IS NOT NULL",
        "SELECT count(*) FROM learning.exam_sitting",
    ),
    "grade_promotion": (
        "SELECT to_regclass('learning.grade_promotion') IS NOT NULL",
        "SELECT count(*) FROM learning.grade_promotion",
    ),
}


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    bind = op.get_bind()
    held: list[str] = []
    for table, (probe, counter) in _COUNTS.items():
        exists = bind.exec_driver_sql(probe).scalar()
        count = bind.exec_driver_sql(counter).scalar() if exists else 0
        if count:
            held.append(f"{count} row(s) in learning.{table}")
    if held:
        raise RuntimeError(
            "refusing to downgrade 0025_end_of_grade_exams: "
            + ", ".join(held)
            + " (examination sittings / promotion events) would be deleted; export (and, if "
            "appropriate, erase through the privacy flow) first"
        )
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
