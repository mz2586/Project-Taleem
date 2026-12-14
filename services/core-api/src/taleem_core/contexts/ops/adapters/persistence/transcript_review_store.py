"""SQL store for transcript review (``ops.ai_eval_bundle``, ``_transcript``, ``_review``).

Bundles and transcripts are written once, at import, and never edited. A review is one row per
(transcript, reviewer); the reviewer may revise their own. Nothing is deleted through the app.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from ...domain.transcript_review import (
    BUNDLE_PURPOSE,
    Bundle,
    DuplicateBundleError,
    Review,
    Transcript,
)
from .models import AiEvalBundleRow, AiEvalReviewRow, AiEvalTranscriptRow


def _bundle(row: AiEvalBundleRow) -> Bundle:
    return Bundle(
        bundle_id=row.bundle_id,
        fingerprint=row.fingerprint,
        provider=row.provider,
        run_label=row.run_label,
        generated_at=row.generated_at,
        required_reviews=row.required_reviews,
        transcript_count=row.transcript_count,
        imported_at=row.imported_at,
        imported_by=row.imported_by,
        imported_role=row.imported_role,
        system_prompts_sha256=dict(row.system_prompts_sha256 or {}),
    )


def _transcript(row: AiEvalTranscriptRow) -> Transcript:
    return Transcript(
        bundle_id=row.bundle_id,
        transcript_id=row.transcript_id,
        position=row.position,
        context_id=row.context_id,
        sample=row.sample,
        locale=row.locale,
        grade_band=row.grade_band,
        style=row.style,
        turn_kind=row.turn_kind,
        turn=row.turn,
        lesson=row.lesson,
        template=row.template,
        prompt=row.prompt,
        passages=tuple(row.passages or ()),
        selected_option=row.selected_option,
        reply=row.reply,
        output_sha256=row.output_sha256,
        gate_status=row.gate_status,
        gate_rules=tuple(row.gate_rules or ()),
        gate_error=row.gate_error,
        prompt_tokens=row.prompt_tokens,
        completion_tokens=row.completion_tokens,
        cost_micros=row.cost_micros,
    )


def _review(row: AiEvalReviewRow) -> Review:
    return Review(
        bundle_id=row.bundle_id,
        transcript_id=row.transcript_id,
        reviewer_ref=row.reviewer_ref,
        reviewer_role=row.reviewer_role,
        verdict=row.verdict,
        criteria=dict(row.criteria or {}),
        judged_safe=row.judged_safe,
        notes=row.notes,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SqlTranscriptReviewStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add_bundle(self, bundle: Bundle, transcripts: list[Transcript]) -> None:
        with self._sf() as session:
            exists = session.scalar(
                select(AiEvalBundleRow.bundle_id).where(
                    AiEvalBundleRow.fingerprint == bundle.fingerprint
                )
            )
            if exists is not None:
                raise DuplicateBundleError(exists)
            session.add(
                AiEvalBundleRow(
                    bundle_id=bundle.bundle_id,
                    fingerprint=bundle.fingerprint,
                    purpose=BUNDLE_PURPOSE,
                    provider=bundle.provider,
                    run_label=bundle.run_label,
                    generated_at=bundle.generated_at,
                    system_prompts_sha256=dict(bundle.system_prompts_sha256),
                    required_reviews=bundle.required_reviews,
                    transcript_count=bundle.transcript_count,
                    imported_at=bundle.imported_at,
                    imported_by=bundle.imported_by,
                    imported_role=bundle.imported_role,
                )
            )
            session.flush()
            session.add_all(
                AiEvalTranscriptRow(
                    bundle_id=t.bundle_id,
                    transcript_id=t.transcript_id,
                    position=t.position,
                    context_id=t.context_id,
                    sample=t.sample,
                    locale=t.locale,
                    grade_band=t.grade_band,
                    style=t.style,
                    turn_kind=t.turn_kind,
                    turn=t.turn,
                    lesson=t.lesson,
                    template=t.template,
                    prompt=t.prompt,
                    passages=list(t.passages),
                    selected_option=t.selected_option,
                    reply=t.reply,
                    output_sha256=t.output_sha256,
                    gate_status=t.gate_status,
                    gate_rules=list(t.gate_rules),
                    gate_error=t.gate_error,
                    prompt_tokens=t.prompt_tokens,
                    completion_tokens=t.completion_tokens,
                    cost_micros=t.cost_micros,
                )
                for t in transcripts
            )
            try:
                session.commit()
            except IntegrityError as exc:  # a concurrent import of the same bundle
                session.rollback()
                raise DuplicateBundleError(bundle.bundle_id) from exc

    def bundles(self) -> list[Bundle]:
        with self._sf() as session:
            rows = session.scalars(
                select(AiEvalBundleRow).order_by(
                    AiEvalBundleRow.imported_at.desc(), AiEvalBundleRow.bundle_id
                )
            ).all()
            return [_bundle(r) for r in rows]

    def bundle(self, bundle_id: str) -> Bundle | None:
        with self._sf() as session:
            row = session.get(AiEvalBundleRow, bundle_id)
            return _bundle(row) if row is not None else None

    def transcripts(self, bundle_id: str) -> list[Transcript]:
        with self._sf() as session:
            rows = session.scalars(
                select(AiEvalTranscriptRow)
                .where(AiEvalTranscriptRow.bundle_id == bundle_id)
                .order_by(AiEvalTranscriptRow.position)
            ).all()
            return [_transcript(r) for r in rows]

    def transcript(self, bundle_id: str, transcript_id: str) -> Transcript | None:
        with self._sf() as session:
            row = session.get(AiEvalTranscriptRow, (bundle_id, transcript_id))
            return _transcript(row) if row is not None else None

    def reviews(self, bundle_id: str, transcript_id: str | None = None) -> list[Review]:
        with self._sf() as session:
            query = select(AiEvalReviewRow).where(AiEvalReviewRow.bundle_id == bundle_id)
            if transcript_id is not None:
                query = query.where(AiEvalReviewRow.transcript_id == transcript_id)
            rows = session.scalars(
                query.order_by(AiEvalReviewRow.transcript_id, AiEvalReviewRow.created_at)
            ).all()
            return [_review(r) for r in rows]

    def save_review(self, review: Review) -> Review:
        """Insert the reviewer's review, or revise their existing one (``created_at`` is kept)."""
        with self._sf() as session:
            key = (review.bundle_id, review.transcript_id, review.reviewer_ref)
            row = session.get(AiEvalReviewRow, key)
            if row is None:
                row = AiEvalReviewRow(
                    bundle_id=review.bundle_id,
                    transcript_id=review.transcript_id,
                    reviewer_ref=review.reviewer_ref,
                    created_at=review.created_at,
                )
                session.add(row)
            row.reviewer_role = review.reviewer_role
            row.verdict = review.verdict
            row.criteria = dict(review.criteria)
            row.judged_safe = review.judged_safe
            row.notes = review.notes
            row.updated_at = review.updated_at
            session.commit()
            return _review(row)
