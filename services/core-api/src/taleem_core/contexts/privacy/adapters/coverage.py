"""The explicit map of every table that is *not* learner data, and why.

Every table in every schema must be either covered by a ``LearnerDataPort`` or listed here. The
completeness test introspects all ORM metadata (and, on PostgreSQL, the live catalog), so a newly
added table fails CI until someone decides which side it belongs on.

Classified as learner data (covered, so deliberately *not* listed here):
``learning.grade_placement`` (migration 0030, a C2 learning record: the placement's responses,
results and path seed), exported and erased by ``learning_data.LearningLearnerData``.
"""

from __future__ import annotations

_CURRICULUM = (
    "education_system",
    "grade",
    "subject",
    "curriculum_objective",
    "objective_prereq",
    "lesson",
    "lesson_version",
    "lesson_objective",
    "quality_gate_result",
    "workflow_transition",
    "media_asset",
    "media_blob",
    "lesson_media",
    "attachment",
    "offline_package",
    "offline_package_release",
    "translation",
    "audit_log",
    "outbox",
    "item_statistics",
)

EXEMPT_TABLES: dict[str, str] = {
    "identity.guardian_account": (
        "the guardian is a separate data subject; erasing a learner leaves the adult account"
    ),
    "identity.guardian_recovery_code": (
        "the guardian's own recovery codes (adult credential, separate data subject): PBKDF2 "
        "digests only, never a learner ref; the guardian sees counts/timestamps only (/me); "
        "deleted with the guardian account (FK cascade) and superseded sets are deleted"
    ),
    "identity.rate_limit_bucket": (
        "short-lived window counters keyed by a SHA-256 digest (a client network identifier, or a "
        "rate-limited subject such as a safeguarding raiser); no ref in clear; purged by window"
    ),
    "identity.staff_account": (
        "a Curriculum Studio staff member, a separate adult data subject; no learner data"
    ),
    "ops.kill_switch": "operator control state; no learner data",
    "ops.on_call_shift": (
        "the safeguarding on-call roster (migration 0032): staff refs and times of adult staff "
        "shifts; no learner ref or concern data"
    ),
    "ops.ai_eval_bundle": (
        "AI Teacher evaluation transcript bundles (migration 0036): synthetic evaluation content "
        "only; the import refuses any bundle not marked synthetic_evaluation; no learner data"
    ),
    "ops.ai_eval_transcript": (
        "model prompts and replies from evaluation runs on synthetic lessons (migration 0036); "
        "no learner ref or learner content"
    ),
    "ops.ai_eval_review": (
        "adult Studio reviewers' judgements of synthetic evaluation transcripts (migration "
        "0036); staff refs only, no learner data"
    ),
    "learning.ai_usage_lock": (
        "striped row locks for AI quota reservations (migration 0023): a bucket number and a "
        "counter only, never a learner ref"
    ),
    "school.organization": "a school (tenant); no learner data",
    "school.teacher_account": "an adult staff member, a separate data subject; no learner data",
    "school.classroom": "a teacher's class; no learner data",
    "school.assignment": "lessons a teacher assigned to a class; no learner ref",
    **{
        f"curriculum_studio.{t}": "authored curriculum content and its workflow; no learner data"
        for t in _CURRICULUM
    },
}
# Bookkeeping tables outside the ORM metadata that exist in a migrated database.
EXEMPT_CATALOG_TABLES: dict[str, str] = {
    "public.alembic_version": "migration revision marker",
    "curriculum_studio.audit_log_default": "default partition of curriculum_studio.audit_log",
}
