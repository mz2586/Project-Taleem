"""SQLAlchemy repositories for end-of-grade examinations (migration 0025).

``learning.exam_sitting`` maps the pure ``ExamSitting`` aggregate (optimistic-locked by
``lock_version``, like unit-check sittings: a concurrent writer loses at commit and is retried by
the caller, which makes answering an item once per sitting idempotent under concurrency).
``learning.grade_promotion`` holds the promotion events (insert-only; one per learner and grade).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...domain.examination import ExamKind, ExamPaperItem, ExamSitting, GradePromotion
from ...domain.progression import CheckResult, SittingAnswer, SittingStatus
from .models import ExamSittingRow, GradePromotionRow


def _to_domain(row: ExamSittingRow) -> ExamSitting:
    return ExamSitting(
        sitting_id=row.sitting_id,
        student_ref=row.student_ref,
        pack_id=row.pack_id,
        grade_key=row.grade_key,
        subject_key=row.subject_key,
        subject_title={str(k): str(v) for k, v in (row.subject_title or {}).items()},
        kind=ExamKind(row.kind),
        items=tuple(ExamPaperItem.from_dict(d) for d in row.items or []),
        pass_percent=row.pass_percent,
        time_limit_s=row.time_limit_s,
        started_at=row.started_at,
        expires_at=row.expires_at,
        blueprint=dict(row.blueprint or {}),
        status=SittingStatus(row.status),
        answers={
            str(ref): SittingAnswer.from_dict(str(ref), d) for ref, d in (row.answers or {}).items()
        },
        finished_at=row.finished_at,
        result=CheckResult.from_dict(row.result) if row.result else None,
        lock_version=row.lock_version,
    )


def _apply(row: ExamSittingRow, sitting: ExamSitting) -> None:
    row.status = sitting.status.value
    # New containers so a JSON column change is always detected.
    row.answers = {ref: a.to_dict() for ref, a in sitting.answers.items()}
    row.finished_at = sitting.finished_at
    row.result = sitting.result.to_dict() if sitting.result is not None else None


class SqlAlchemyExamSittingRepository:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._rows: dict[str, ExamSittingRow] = {}

    def get(self, sitting_id: str) -> ExamSitting | None:
        row = self._session.get(ExamSittingRow, sitting_id)
        if row is None:
            return None
        self._rows[row.sitting_id] = row
        return _to_domain(row)

    def for_student(self, student_ref: str) -> list[ExamSitting]:
        rows = self._session.execute(
            select(ExamSittingRow)
            .where(ExamSittingRow.student_ref == student_ref)
            .order_by(ExamSittingRow.started_at, ExamSittingRow.sitting_id)
        ).scalars()
        out: list[ExamSitting] = []
        for row in rows:
            self._rows[row.sitting_id] = row
            out.append(_to_domain(row))
        return out

    def add(self, sitting: ExamSitting) -> None:
        row = ExamSittingRow(
            sitting_id=sitting.sitting_id,
            student_ref=sitting.student_ref,
            pack_id=sitting.pack_id,
            grade_key=sitting.grade_key,
            subject_key=sitting.subject_key,
            subject_title=dict(sitting.subject_title),
            kind=sitting.kind.value,
            items=[p.to_dict() for p in sitting.items],
            blueprint=dict(sitting.blueprint),
            pass_percent=sitting.pass_percent,
            time_limit_s=sitting.time_limit_s,
            started_at=sitting.started_at,
            expires_at=sitting.expires_at,
        )
        _apply(row, sitting)
        self._session.add(row)
        self._rows[row.sitting_id] = row

    def save(self, sitting: ExamSitting) -> None:
        """Write a sitting loaded through this repository (its row is tracked)."""
        row = self._rows.get(sitting.sitting_id)
        if row is None:
            raise KeyError(f"exam sitting {sitting.sitting_id} was not loaded in this unit of work")
        _apply(row, sitting)


def _promotion(row: GradePromotionRow) -> GradePromotion:
    return GradePromotion(
        promotion_id=row.promotion_id,
        student_ref=row.student_ref,
        pack_id=row.pack_id,
        grade_key=row.grade_key,
        promoted_at=row.promoted_at,
        overall_percent=row.overall_percent,
        subjects=tuple(dict(s) for s in row.subjects or []),
        unexamined=tuple(str(s) for s in row.unexamined or []),
    )


class SqlAlchemyPromotionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def for_student(self, student_ref: str) -> list[GradePromotion]:
        rows = self._session.execute(
            select(GradePromotionRow)
            .where(GradePromotionRow.student_ref == student_ref)
            .order_by(GradePromotionRow.promoted_at)
        ).scalars()
        return [_promotion(r) for r in rows]

    def add(self, promotion: GradePromotion) -> None:
        self._session.add(
            GradePromotionRow(
                promotion_id=promotion.promotion_id,
                student_ref=promotion.student_ref,
                pack_id=promotion.pack_id,
                grade_key=promotion.grade_key,
                promoted_at=promotion.promoted_at,
                overall_percent=promotion.overall_percent,
                subjects=[dict(s) for s in promotion.subjects],
                unexamined=list(promotion.unexamined),
                accredited=False,
            )
        )
