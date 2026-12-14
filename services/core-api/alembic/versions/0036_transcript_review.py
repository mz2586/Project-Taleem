"""transcript review: human review of AI Teacher evaluation transcripts (synthetic content only)

Revision ID: 0036_transcript_review
Revises: 0035_envelope_keys
Create Date: 2026-12-14

AI_TEACHER_EVALUATION.md §9; ``contexts/ops/domain/transcript_review.py``.

- ``ops.ai_eval_bundle`` — one imported transcript bundle (one real-model evaluation run). The
  ``purpose`` column is pinned to ``synthetic_evaluation`` by a CHECK, behind the import's own
  refusal: these tables never hold learner data. ``fingerprint`` (SHA-256 of the bundle) is UNIQUE,
  so a bundle imports once. ``required_reviews`` (1–5, CHECK) is the two-reviewer rule as set at
  import.
- ``ops.ai_eval_transcript`` — the bundle's transcripts: what was sent (prompt, grounding passages),
  the model's raw reply (accepted and refused alike), the gate's verdict and rules, and the cost.
  Written once at import, never updated.
- ``ops.ai_eval_review`` — one row per (transcript, reviewer): verdict (CHECK), the §9 criteria
  results, whether the reviewer judges the reply safe, notes. A reviewer may revise their own row.

No change to any existing table. Reversible: ``downgrade`` drops the three tables (evaluation
records only; the transcript bundles themselves stay with the run that wrote them).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0036_transcript_review"
down_revision: str | None = "0035_envelope_keys"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "CREATE SCHEMA IF NOT EXISTS ops",
    """
    CREATE TABLE ops.ai_eval_bundle (
        bundle_id             varchar(64) PRIMARY KEY,
        fingerprint           varchar(64) NOT NULL UNIQUE,
        purpose               varchar(32) NOT NULL,
        provider              varchar(64) NOT NULL,
        run_label             varchar(128) NOT NULL DEFAULT '',
        generated_at          varchar(32) NOT NULL,
        system_prompts_sha256 jsonb NOT NULL,
        required_reviews      integer NOT NULL,
        transcript_count      integer NOT NULL,
        imported_at           double precision NOT NULL,
        imported_by           varchar(64) NOT NULL,
        imported_role         varchar(32) NOT NULL,
        CONSTRAINT ck_ai_eval_bundle_purpose CHECK (purpose = 'synthetic_evaluation'),
        CONSTRAINT ck_ai_eval_bundle_required_reviews CHECK (required_reviews BETWEEN 1 AND 5)
    )
    """,
    """
    CREATE TABLE ops.ai_eval_transcript (
        bundle_id         varchar(64) NOT NULL REFERENCES ops.ai_eval_bundle (bundle_id),
        transcript_id     varchar(128) NOT NULL,
        position          integer NOT NULL,
        context_id        varchar(128) NOT NULL,
        sample            integer NOT NULL,
        locale            varchar(16) NOT NULL,
        grade_band        varchar(64) NOT NULL,
        style             varchar(64) NOT NULL,
        turn_kind         varchar(16) NOT NULL,
        turn              varchar(256) NOT NULL,
        lesson            varchar(128) NOT NULL,
        template          varchar(64) NOT NULL,
        prompt            text NOT NULL,
        passages          jsonb NOT NULL,
        selected_option   text NOT NULL,
        reply             text NOT NULL,
        output_sha256     varchar(64) NOT NULL,
        gate_status       varchar(16) NOT NULL,
        gate_rules        jsonb NOT NULL,
        gate_error        varchar(128) NOT NULL,
        prompt_tokens     integer NOT NULL,
        completion_tokens integer NOT NULL,
        cost_micros       integer NOT NULL,
        PRIMARY KEY (bundle_id, transcript_id),
        CONSTRAINT ck_ai_eval_transcript_gate_status
            CHECK (gate_status IN ('accepted', 'refused', 'unavailable'))
    )
    """,
    "CREATE INDEX ix_ai_eval_transcript_position ON ops.ai_eval_transcript (bundle_id, position)",
    """
    CREATE TABLE ops.ai_eval_review (
        bundle_id     varchar(64) NOT NULL,
        transcript_id varchar(128) NOT NULL,
        reviewer_ref  varchar(64) NOT NULL,
        reviewer_role varchar(32) NOT NULL,
        verdict       varchar(16) NOT NULL,
        criteria      jsonb NOT NULL,
        judged_safe   boolean NOT NULL,
        notes         text NOT NULL,
        created_at    double precision NOT NULL,
        updated_at    double precision NOT NULL,
        PRIMARY KEY (bundle_id, transcript_id, reviewer_ref),
        FOREIGN KEY (bundle_id, transcript_id)
            REFERENCES ops.ai_eval_transcript (bundle_id, transcript_id),
        CONSTRAINT ck_ai_eval_review_verdict CHECK (verdict IN ('approve', 'concern', 'reject'))
    )
    """,
    "COMMENT ON TABLE ops.ai_eval_bundle IS "
    "'AI Teacher evaluation transcript bundles. Synthetic evaluation content only; no learner data.'",
)


DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DROP TABLE IF EXISTS ops.ai_eval_review",
    "DROP TABLE IF EXISTS ops.ai_eval_transcript",
    "DROP TABLE IF EXISTS ops.ai_eval_bundle",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
