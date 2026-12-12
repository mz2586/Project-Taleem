"""learning.ai_usage_ledger reservations: atomic per-learner quota across instances

Revision ID: 0023_ai_usage_reservations
Revises: 0022_concern_open_per_submission
Create Date: 2026-12-12

FD-03 §9.6 gap: the AI Teacher checked a learner's quota, then called the model, then recorded the
usage, so N instances serving one learner at the same instant could each pass the check and
overshoot the quota by N-1 calls. The ledger now reserves the call's estimated cost before it is
made (``SqlLearnerUsageLedger.reserve``) and reconciles it afterwards.

- ``ai_usage_ledger.state``: ``reserved`` while a call is in flight (its estimate counts against
  the quota at once), ``settled`` once the real ``usage`` replaced it. Existing rows are settled.
- ``learning.ai_usage_lock``: 256 striped lock rows. A reservation UPDATEs the row for
  ``sha256(learner_ref) % 256`` first, which holds the row lock until commit, so the quota re-read
  and the reservation insert for one learner cannot interleave. The table holds no learner data
  (a bucket number and a counter), so it is exempt from learner export/erasure.

Reversible: ``downgrade`` drops the lock table and the column. Any open reservation rows are
deleted first (they are estimates for calls that never settled, not usage).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0023_ai_usage_reservations"
down_revision: str | None = "0022_concern_open_per_submission"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LOCK_BUCKETS = 256  # == models.AI_USAGE_LOCK_BUCKETS (a test pins the two together)

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE learning.ai_usage_ledger "
    "ADD COLUMN state varchar(8) NOT NULL DEFAULT 'settled'",
    "ALTER TABLE learning.ai_usage_ledger "
    "ADD CONSTRAINT ck_ai_usage_state CHECK (state IN ('reserved', 'settled'))",
    f"""
    CREATE TABLE learning.ai_usage_lock (
        bucket       integer PRIMARY KEY,
        reservations bigint NOT NULL DEFAULT 0,
        CONSTRAINT ck_ai_usage_lock_bucket CHECK (bucket >= 0 AND bucket < {LOCK_BUCKETS})
    )
    """,
    "INSERT INTO learning.ai_usage_lock (bucket, reservations) "
    f"SELECT b, 0 FROM generate_series(0, {LOCK_BUCKETS - 1}) AS b",
    "COMMENT ON TABLE learning.ai_usage_lock IS "
    "'Striped row locks serialising AI quota reservations per learner hash bucket. "
    "No learner data: a bucket number and a counter.'",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DROP TABLE IF EXISTS learning.ai_usage_lock",
    "DELETE FROM learning.ai_usage_ledger WHERE state = 'reserved'",
    "ALTER TABLE learning.ai_usage_ledger DROP CONSTRAINT IF EXISTS ck_ai_usage_state",
    "ALTER TABLE learning.ai_usage_ledger DROP COLUMN IF EXISTS state",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
