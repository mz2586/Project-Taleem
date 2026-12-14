"""ORM models for ops-context shared state (alembic 0003_ops, 0032_ops_console, 0036).

``kill_switch`` is deliberately tiny and cheap to read on every request: it holds the operator halt
flag in a single row so the control is shared by every instance. ``on_call_shift`` is the
safeguarding on-call roster (staff refs and times only; cancelled, never deleted). The
``ai_eval_*`` tables hold AI Teacher evaluation transcripts and their human reviews (synthetic
evaluation content only).
"""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import OPS_SCHEMA, JsonType, OpsBase

KILL_SWITCH_ROW_ID = 1


class KillSwitchRow(OpsBase):
    """The operator halt flag. Exactly one row, enforced by a CHECK constraint."""

    __tablename__ = "kill_switch"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_kill_switch_singleton"),
        {"schema": OPS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    engaged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    changed_at: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)


class OnCallShiftRow(OpsBase):
    """One on-call shift. Never updated except to record a cancellation; never deleted."""

    __tablename__ = "on_call_shift"
    __table_args__ = (
        CheckConstraint("tier IN ('primary', 'backup')", name="ck_on_call_tier"),
        CheckConstraint("ends_at > starts_at", name="ck_on_call_window"),
        Index("ix_on_call_window", "ends_at", "starts_at"),
        {"schema": OPS_SCHEMA},
    )

    shift_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    staff_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    tier: Mapped[str] = mapped_column(String(16), nullable=False)
    starts_at: Mapped[float] = mapped_column(Float, nullable=False)
    ends_at: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    cancelled_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    cancelled_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


# ---- AI Teacher transcript review (alembic 0036_transcript_review; domain/transcript_review.py) --
# Synthetic evaluation transcripts only: the import refuses any bundle not marked
# ``synthetic_evaluation`` (also pinned by ck_ai_eval_bundle_purpose). No learner data.


class AiEvalBundleRow(OpsBase):
    __tablename__ = "ai_eval_bundle"
    __table_args__ = (
        CheckConstraint("purpose = 'synthetic_evaluation'", name="ck_ai_eval_bundle_purpose"),
        CheckConstraint(
            "required_reviews BETWEEN 1 AND 5", name="ck_ai_eval_bundle_required_reviews"
        ),
        {"schema": OPS_SCHEMA},
    )

    bundle_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    run_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    generated_at: Mapped[str] = mapped_column(String(32), nullable=False)
    system_prompts_sha256: Mapped[dict[str, str]] = mapped_column(JsonType, nullable=False)
    required_reviews: Mapped[int] = mapped_column(Integer, nullable=False)
    transcript_count: Mapped[int] = mapped_column(Integer, nullable=False)
    imported_at: Mapped[float] = mapped_column(Float, nullable=False)
    imported_by: Mapped[str] = mapped_column(String(64), nullable=False)
    imported_role: Mapped[str] = mapped_column(String(32), nullable=False)


class AiEvalTranscriptRow(OpsBase):
    __tablename__ = "ai_eval_transcript"
    __table_args__ = (
        CheckConstraint(
            "gate_status IN ('accepted', 'refused', 'unavailable')",
            name="ck_ai_eval_transcript_gate_status",
        ),
        Index("ix_ai_eval_transcript_position", "bundle_id", "position"),
        {"schema": OPS_SCHEMA},
    )

    bundle_id: Mapped[str] = mapped_column(
        String(64), ForeignKey(f"{OPS_SCHEMA}.ai_eval_bundle.bundle_id"), primary_key=True
    )
    transcript_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    context_id: Mapped[str] = mapped_column(String(128), nullable=False)
    sample: Mapped[int] = mapped_column(Integer, nullable=False)
    locale: Mapped[str] = mapped_column(String(16), nullable=False)
    grade_band: Mapped[str] = mapped_column(String(64), nullable=False)
    style: Mapped[str] = mapped_column(String(64), nullable=False)
    turn_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    turn: Mapped[str] = mapped_column(String(256), nullable=False)
    lesson: Mapped[str] = mapped_column(String(128), nullable=False)
    template: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    passages: Mapped[list[str]] = mapped_column(JsonType, nullable=False)
    selected_option: Mapped[str] = mapped_column(Text, nullable=False)
    reply: Mapped[str] = mapped_column(Text, nullable=False)
    output_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    gate_status: Mapped[str] = mapped_column(String(16), nullable=False)
    gate_rules: Mapped[list[str]] = mapped_column(JsonType, nullable=False)
    gate_error: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_micros: Mapped[int] = mapped_column(Integer, nullable=False)


class AiEvalReviewRow(OpsBase):
    """One reviewer's review of one transcript (a reviewer may revise their own; one row each)."""

    __tablename__ = "ai_eval_review"
    __table_args__ = (
        CheckConstraint(
            "verdict IN ('approve', 'concern', 'reject')", name="ck_ai_eval_review_verdict"
        ),
        ForeignKeyConstraint(
            ["bundle_id", "transcript_id"],
            [
                f"{OPS_SCHEMA}.ai_eval_transcript.bundle_id",
                f"{OPS_SCHEMA}.ai_eval_transcript.transcript_id",
            ],
        ),
        {"schema": OPS_SCHEMA},
    )

    bundle_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    transcript_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    reviewer_ref: Mapped[str] = mapped_column(String(64), primary_key=True)
    reviewer_role: Mapped[str] = mapped_column(String(32), nullable=False)
    verdict: Mapped[str] = mapped_column(String(16), nullable=False)
    criteria: Mapped[dict[str, str]] = mapped_column(JsonType, nullable=False)
    judged_safe: Mapped[bool] = mapped_column(Boolean, nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)
