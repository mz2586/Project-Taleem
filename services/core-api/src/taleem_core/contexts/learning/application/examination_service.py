"""ExaminationService — end-of-grade examinations and promotion (EXAMINATION_CONTRACT.md).

Composes the published path of the learner's grade (cohort-filtered), the blueprint per subject
(``domain.examination``), the learner's evidence and stored sittings, and the curriculum read
model's version snapshots: every answer is scored here, on the server, against the item **as it
was published at the version the paper pinned**. While a sitting is open no response says whether
an answer was right; the per-item review (the learner's answer, right or not, and the right
answer) appears only once the sitting is submitted.

Passing every examinable subject of the grade (and the overall rule) writes one promotion event
to the academic record and a ``GradePromoted`` outbox event in the same transaction. Results and
promotions are internal to Taleem and labelled so everywhere: never an accredited qualification.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol, TypeVar

from sqlalchemy.exc import IntegrityError

from ....platform.errors import conflict
from ....platform.ids import uuid7
from ....ports.domain_events import DomainEvent, DomainEventSink, NullEventSink
from ..adapters.persistence.student_read_model import SqlAlchemyStudentReadModel
from ..adapters.persistence.uow import LearningUnitOfWork
from ..domain.curriculum_view import ItemView, LessonView
from ..domain.events import grade_promoted
from ..domain.examination import (
    EXAM_LABEL,
    EXAM_LABEL_LOCALIZED,
    EXAM_NOTICE,
    EXAM_PREFIX,
    ONLINE_ONLY_NOTICE,
    PROMOTION_PREFIX,
    ExamBlueprint,
    ExaminationError,
    ExamSettings,
    ExamSitting,
    GradePromotion,
    PromotionDecision,
    assemble_paper,
    build_blueprint,
    correct_answer,
    exam_retake,
    promotion_decision,
)
from ..domain.knowledge import AttemptResult
from ..domain.progression import (
    GradePath,
    GradeScheme,
    SittingAnswer,
    SittingStatus,
    grade_label,
    lesson_progress,
)
from ..domain.scorer import Answer, evaluate
from ..domain.values import InteractionContext
from .concurrency import ConcurrencyConflictError, retry_on_conflict
from .knowledge_service import KnowledgeService
from .learner_grade import LearnerGrades
from .ports import EvidenceRow

_T = TypeVar("_T")


class ExamCurriculum(Protocol):
    """The published path of a grade and a lesson at a pinned version."""

    def grade_path(self, grade_key: str) -> GradePath: ...
    def lesson_view_at(self, lesson_id: str, version: int | None) -> LessonView | None: ...


def _learner_item(item: ItemView, position: int, total: int) -> dict[str, Any]:
    """An item as the learner sees it in an examination: display fields only (no key, no
    hints, no feedback)."""
    return {
        "item_ref": item.item_ref,
        **item.learner_fields(),
        "prompt": item.prompt,
        "options": list(item.options),
        "position": position,
        "total": total,
    }


def _find(view: LessonView | None, item_ref: str) -> ItemView | None:
    if view is None:
        return None
    return next(
        (
            i
            for i in (*view.assessment_summative, *view.assessment_formative, *view.practice_items)
            if i.item_ref == item_ref
        ),
        None,
    )


def _expired() -> ExaminationError:
    return ExaminationError(
        "EXAM_EXPIRED", "this examination's window closed before it was submitted"
    )


class ExaminationService:
    def __init__(
        self,
        uow_factory: Callable[[], LearningUnitOfWork],
        curriculum: ExamCurriculum,
        knowledge: KnowledgeService,
        grade_of: Callable[[str], int | None],
        clock: Callable[[], float],
        settings: ExamSettings | None = None,
        grades: GradeScheme | None = None,
        events: DomainEventSink | None = None,
    ) -> None:
        self._uow = uow_factory
        self._curriculum = curriculum
        self._knowledge = knowledge
        self._grade_of = grade_of
        self._now = clock
        # In-process domain events (refs only), after commit (main.py: in-app notifications).
        self.events: DomainEventSink = events or NullEventSink()
        self.settings = settings or ExamSettings()
        if grades is None:
            from ...curriculum_studio.domain.packs import default_pack

            grades = default_pack()
        self._grades: GradeScheme = grades
        self._learner = LearnerGrades(uow_factory, grade_of, grades)

    # ----------------------------------------------------------------------- derivation

    def _grade_key(self, student_ref: str) -> str:
        """The learner's grade (as in progression): the enrolment grade, moved on to the next
        grade of the pack by every recorded promotion."""
        return self._learner.standing(student_ref).grade_key

    def _path(self, student_ref: str) -> GradePath:
        return self._curriculum.grade_path(self._grade_key(student_ref))

    def _blueprints(self, path: GradePath) -> list[ExamBlueprint]:
        out: list[ExamBlueprint] = []
        for subject in path.subjects:
            bp = build_blueprint(path, subject.key, self.settings)
            if bp is not None:
                out.append(bp)
        return out

    def _load(
        self, student_ref: str
    ) -> tuple[list[EvidenceRow], set[str], list[ExamSitting], list[GradePromotion]]:
        with self._uow() as uow:
            reads = SqlAlchemyStudentReadModel(uow.session)
            evidence = reads.evidence(student_ref)
            states = reads.objective_states(student_ref)
            sittings = uow.exams.for_student(student_ref)
            promotions = uow.promotions.for_student(student_ref)
        now = self._now()
        for s in sittings:  # derived on a read: past its window = incomplete
            s.status = s.effective_status(now)
        mastered = {s.objective_code for s in states if s.state == "mastered"}
        return evidence, mastered, sittings, promotions

    @staticmethod
    def _ready(
        path: GradePath, subject_key: str, evidence: list[EvidenceRow], mastered: set[str]
    ) -> bool:
        """Every lesson of the subject has its practice finished (the same rule that readies a
        unit check). Nobody waits for a teacher to say so."""
        subject = next((s for s in path.subjects if s.key == subject_key), None)
        lessons = [lesson for u in subject.units for lesson in u.lessons] if subject else []
        return bool(lessons) and all(
            lesson_progress(lesson, evidence, mastered).completed for lesson in lessons
        )

    # ------------------------------------------------------------------------- overview

    def overview(self, student_ref: str) -> dict[str, Any]:
        """The learner's examinations for their grade: blueprint, readiness, status, results so
        far and the promotion standing."""
        path = self._path(student_ref)
        evidence, mastered, sittings, promotions = self._load(student_ref)
        now = self._now()
        mine = [s for s in sittings if s.grade_key == path.grade_key]
        open_ = next((s for s in mine if s.status is SittingStatus.IN_PROGRESS), None)
        blueprints = self._blueprints(path)
        subjects: list[dict[str, Any]] = []
        for bp in blueprints:
            own = [s for s in mine if s.subject_key == bp.subject_key]
            retake = exam_retake(own, now, bp.retake_wait_s)
            ready = self._ready(path, bp.subject_key, evidence, mastered)
            live = next((s for s in own if s.status is SittingStatus.IN_PROGRESS), None)
            closed = [s for s in own if s.status is not SittingStatus.IN_PROGRESS]
            passed = any(s.passed for s in own)
            if not bp.available:
                status = "not_examinable"
            elif live is not None:
                status = "in_progress"
            elif passed:
                status = "passed"
            elif not ready:
                status = "not_ready"
            elif not retake.allowed:
                status = "retake_later" if retake.reason == "cooling_down" else "busy"
            else:
                status = "available"
            best = max(
                (s for s in own if s.result is not None),
                key=lambda s: (s.result.score_percent if s.result else 0.0),
                default=None,
            )
            subjects.append(
                {
                    "subject_key": bp.subject_key,
                    "title": dict(bp.subject_title),
                    "status": status,
                    "ready": ready,
                    "can_start": status == "available" and (open_ is None or open_ is live),
                    "open_sitting_id": live.sitting_id if live else None,
                    "last_sitting_id": closed[-1].sitting_id if closed else None,
                    "best_score": best.result.score_percent if best and best.result else None,
                    "passed": passed,
                    "retake_after": retake.allowed_after,
                    "blueprint": bp.to_dict(),
                }
            )
        decision = promotion_decision(blueprints, mine, self.settings.overall_pass_percent)
        # This grade's promotion; before it, the one that moved the learner to this grade.
        promotion = next((p for p in promotions if p.grade_key == path.grade_key), None)
        if promotion is None:
            promotion = self._learner.standing_from(student_ref, promotions).promotion
        return {
            "student_ref": student_ref,
            "grade_key": path.grade_key,
            "grade_label": grade_label(path.grade_key, self._grades),
            **self._labels(),
            "open_sitting_id": open_.sitting_id if open_ else None,
            "open_subject_key": open_.subject_key if open_ else None,
            "subjects": subjects,
            "promotion_standing": decision.to_dict(),
            "promotion": (
                promotion.to_dict(grade_label(promotion.grade_key, self._grades))
                if promotion
                else None
            ),
            "derived_at": now,
        }

    @staticmethod
    def _labels() -> dict[str, Any]:
        return {
            "label": EXAM_LABEL,
            "label_localized": dict(EXAM_LABEL_LOCALIZED),
            "notice": EXAM_NOTICE,
            "accredited": False,
            "online_only": True,
            "online_only_notice": ONLINE_ONLY_NOTICE,
        }

    # ------------------------------------------------------------------------- sittings

    def get(self, sitting_id: str) -> ExamSitting | None:
        with self._uow() as uow:
            return uow.exams.get(sitting_id)

    def start(self, student_ref: str, subject_key: str) -> tuple[dict[str, Any], bool]:
        """Start a sitting (``created=True``), or resume this subject's open one."""
        path = self._path(student_ref)
        bp = build_blueprint(path, subject_key, self.settings)
        if bp is None:
            raise ExaminationError(
                "EXAM_SUBJECT_NOT_FOUND", "no such subject on this learner's path"
            )
        now = self._now()
        self._expire(student_ref, now)
        evidence, mastered, sittings, _ = self._load(student_ref)
        live = next((s for s in sittings if s.status is SittingStatus.IN_PROGRESS), None)
        if live is not None:
            if live.subject_key == subject_key and live.grade_key == path.grade_key:
                return self.current(live.sitting_id), False
            raise ExaminationError(
                "ANOTHER_EXAM_OPEN",
                "finish or let the open examination run out before starting another",
                open_sitting_id=live.sitting_id,
                open_subject_key=live.subject_key,
            )
        if not bp.available:
            raise ExaminationError(
                "EXAM_UNAVAILABLE", "this subject has no auto-scored items for an examination"
            )
        if not self._ready(path, subject_key, evidence, mastered):
            raise ExaminationError(
                "EXAM_NOT_READY", "finish the practice of every lesson in this subject first"
            )
        own = [
            s for s in sittings if s.subject_key == subject_key and s.grade_key == path.grade_key
        ]
        retake = exam_retake(own, now, bp.retake_wait_s)
        if not retake.allowed:
            if retake.reason == "passed":
                raise ExaminationError("EXAM_ALREADY_PASSED", "this examination is already passed")
            raise ExaminationError(
                "RETAKE_NOT_YET",
                "a retake opens after the cool-down; practise the ideas to work on meanwhile",
                retake_after=retake.allowed_after,
            )
        sitting_id = f"{EXAM_PREFIX}{uuid7()}"
        on_exams = {p.item_ref for s in own for p in s.items}
        seen = {e.item_ref for e in evidence}
        paper = assemble_paper(bp, seed=sitting_id, seen_on_exam=on_exams, seen=seen)
        sitting = ExamSitting(
            sitting_id=sitting_id,
            student_ref=student_ref,
            pack_id=bp.pack_id,
            grade_key=bp.grade_key,
            subject_key=bp.subject_key,
            subject_title=dict(bp.subject_title),
            kind=bp.kind,
            items=paper,
            pass_percent=bp.pass_percent,
            time_limit_s=bp.time_limit_s,
            started_at=now,
            expires_at=now + bp.window_s,
            blueprint=bp.to_dict(),
        )
        try:
            with self._uow() as uow:
                uow.exams.add(sitting)
                uow.commit()
        except IntegrityError:
            # A concurrent start won the one-open-examination index: resume that one.
            with self._uow() as uow:
                open_ = [
                    s
                    for s in uow.exams.for_student(student_ref)
                    if s.status is SittingStatus.IN_PROGRESS and s.subject_key == subject_key
                ]
            if not open_:
                raise ExaminationError("ANOTHER_EXAM_OPEN", "another examination is open") from None
            return self.current(open_[0].sitting_id), False
        return self.current(sitting_id), True

    def _expire(self, student_ref: str, now: float) -> None:
        def _txn() -> None:
            with self._uow() as uow:
                changed = False
                for s in uow.exams.for_student(student_ref):
                    if s.expire_if_due(now):
                        uow.exams.save(s)
                        changed = True
                if changed:
                    uow.commit()

        self._retrying(_txn)

    def _load_expiring(self, sitting_id: str, now: float) -> ExamSitting:
        def _txn() -> ExamSitting:
            with self._uow() as uow:
                sitting = uow.exams.get(sitting_id)
                if sitting is None:
                    raise ExaminationError("EXAM_NOT_FOUND", "no such examination sitting")
                if sitting.expire_if_due(now):
                    uow.exams.save(sitting)
                    uow.commit()
                return sitting

        return self._retrying(_txn)

    def _item(self, lesson_id: str, version: int | None, item_ref: str) -> ItemView | None:
        """The item as published at the paper's pinned version (None: withdrawn)."""
        return _find(self._curriculum.lesson_view_at(lesson_id, version), item_ref)

    def current(self, sitting_id: str) -> dict[str, Any]:
        """The open sitting with its next unanswered item (to resume). Expired: 410."""
        now = self._now()
        sitting = self._load_expiring(sitting_id, now)
        if sitting.status is SittingStatus.INCOMPLETE:
            raise _expired()
        if sitting.scored:
            return {**self.result(sitting), "item": None}
        sitting, item = self._next_item(sitting, now)
        return {**self._head(sitting, now), "item": item}

    def _next_item(
        self, sitting: ExamSitting, now: float
    ) -> tuple[ExamSitting, dict[str, Any] | None]:
        while sitting.status is SittingStatus.IN_PROGRESS:
            pending = sitting.next_item()
            if pending is None:
                return sitting, None
            item = self._item(pending.lesson_id, pending.lesson_version, pending.item_ref)
            if item is not None:
                position = sitting.items.index(pending) + 1
                return sitting, _learner_item(item, position, len(sitting.items))
            self._withdraw(sitting.sitting_id, pending.item_ref, now)
            sitting = self._load_expiring(sitting.sitting_id, now)
        return sitting, None

    def _head(self, sitting: ExamSitting, now: float) -> dict[str, Any]:
        total = len(sitting.items)
        return {
            "sitting_id": sitting.sitting_id,
            "subject_key": sitting.subject_key,
            "subject_title": dict(sitting.subject_title),
            "grade_key": sitting.grade_key,
            **self._labels(),
            "status": sitting.effective_status(now).value,
            "started_at": sitting.started_at,
            "expires_at": sitting.expires_at,
            "total": total,
            "answered": total - sitting.unanswered,
            "pass_mark": sitting.pass_percent,
            "timing": sitting.timing(now),
        }

    def _withdraw(self, sitting_id: str, item_ref: str, now: float) -> None:
        """An item no longer published (at its pinned version) is excluded from the paper."""

        def _txn() -> None:
            with self._uow() as uow:
                sitting = uow.exams.get(sitting_id)
                if sitting is None or item_ref in sitting.answers:
                    return
                sitting.record(SittingAnswer(item_ref, {}, None, (), "", now))
                uow.exams.save(sitting)
                uow.commit()

        self._retrying(_txn)

    def answer(
        self, sitting_id: str, item_ref: str, given: Answer, *, response_time_ms: int = 0
    ) -> dict[str, Any]:
        """Score one answer on the server against the pinned item and record its evidence
        (context ``summative``). Once per item; a repeat changes nothing (``duplicate: true``).
        The response never says whether the answer was right."""
        now = self._now()
        sitting = self._load_expiring(sitting_id, now)
        paper_item = sitting.item(item_ref)
        if paper_item is None:
            raise ExaminationError("ITEM_NOT_IN_EXAM", "this item is not on this examination")
        if item_ref in sitting.answers:
            return self._answered(sitting, now, duplicate=True)
        if sitting.status is SittingStatus.INCOMPLETE:
            raise _expired()
        sitting.require_open(now)
        item = self._item(paper_item.lesson_id, paper_item.lesson_version, item_ref)
        if item is None:
            self._withdraw(sitting_id, item_ref, now)
            return self._answered(self._load_expiring(sitting_id, now), now)
        outcome, hits = evaluate(item, given)  # AnswerKindMismatchError -> 422 in the adapter
        correct = outcome.value == "correct"
        recorded: list[AttemptResult] = []

        def _txn() -> tuple[ExamSitting, bool]:
            recorded.clear()
            with self._uow() as uow:
                current = uow.exams.get(sitting_id)
                if current is None:
                    raise ExaminationError("EXAM_NOT_FOUND", "no such examination sitting")
                if item_ref in current.answers:
                    return current, True
                current.require_open(self._now())
                attempt = self._knowledge.record_attempt_in(
                    uow,
                    student_ref=current.student_ref,
                    objective_code=paper_item.objective_code,
                    item_ref=item_ref,
                    session_id=sitting_id,
                    correct=correct,
                    misconception_hits=hits,
                    hints_used=0,
                    response_time_ms=max(0, response_time_ms),
                    context=InteractionContext.SUMMATIVE,
                    self_confidence=None,
                    lesson_id=paper_item.lesson_id,
                    lesson_version=paper_item.lesson_version,
                )
                current.record(
                    SittingAnswer(
                        item_ref=item_ref,
                        answer=_answer_fields(given),
                        correct=correct,
                        misconceptions=tuple(hits) if not correct else (),
                        evidence_id=attempt.result.evidence_id,
                        answered_at=now,
                    )
                )
                uow.exams.save(current)
                uow.commit()
                recorded.append(attempt.result)
                return current, False

        try:
            current, duplicate = self._retrying(_txn)
        except ExaminationError as exc:
            if exc.code == "EXAM_EXPIRED":
                raise _expired() from exc
            raise
        for result in recorded:
            self._knowledge.observe(current.student_ref, result)
        return self._answered(current, now, duplicate=duplicate)

    def _answered(
        self, sitting: ExamSitting, now: float, *, duplicate: bool = False
    ) -> dict[str, Any]:
        sitting, item = self._next_item(sitting, now)
        total = len(sitting.items)
        return {
            "sitting_id": sitting.sitting_id,
            "accepted": True,
            "duplicate": duplicate,
            "answered": total - sitting.unanswered,
            "total": total,
            "next_item": item,
        }

    def submit(self, sitting_id: str) -> dict[str, Any]:
        """Score the sitting (every item answered); idempotent once submitted. A pass that
        completes the grade records the promotion."""
        now = self._now()

        def _txn() -> ExamSitting:
            with self._uow() as uow:
                sitting = uow.exams.get(sitting_id)
                if sitting is None:
                    raise ExaminationError("EXAM_NOT_FOUND", "no such examination sitting")
                if sitting.scored or sitting.status is SittingStatus.INCOMPLETE:
                    return sitting
                if sitting.expire_if_due(now):
                    uow.exams.save(sitting)
                    uow.commit()
                    return sitting
                order = [o["objective_code"] for o in sitting.blueprint.get("objectives", [])]
                sitting.submit(now, objective_order=order)
                uow.exams.save(sitting)
                uow.commit()
                return sitting

        sitting = self._retrying(_txn)
        if sitting.status is SittingStatus.INCOMPLETE:
            raise _expired()
        if sitting.scored:
            self.events.emit(
                DomainEvent(
                    "exam.finished",
                    sitting.student_ref,
                    now,
                    {
                        "sitting_id": sitting.sitting_id,
                        "grade_key": sitting.grade_key,
                        "subject_key": sitting.subject_key,
                        "passed": bool(sitting.passed),
                    },
                )
            )
        if sitting.passed:
            promotion = self._promote_if_due(sitting.student_ref, sitting.grade_key)
            if promotion is not None:
                self.events.emit(
                    DomainEvent(
                        "grade.promoted",
                        promotion.student_ref,
                        promotion.promoted_at,
                        {"promotion_id": promotion.promotion_id, "grade_key": promotion.grade_key},
                    )
                )
        return self.result(sitting)

    def _promote_if_due(self, student_ref: str, grade_key: str) -> GradePromotion | None:
        path = self._path(student_ref)
        if path.grade_key != grade_key:
            return None
        _, _, sittings, promotions = self._load(student_ref)
        if any(p.grade_key == grade_key for p in promotions):
            return None
        mine = [s for s in sittings if s.grade_key == grade_key]
        decision = promotion_decision(
            self._blueprints(path), mine, self.settings.overall_pass_percent
        )
        if not decision.promoted or decision.overall_percent is None:
            return None
        now = self._now()
        promotion = GradePromotion(
            promotion_id=f"{PROMOTION_PREFIX}{uuid7()}",
            student_ref=student_ref,
            pack_id=path.pack_id,
            grade_key=grade_key,
            promoted_at=now,
            overall_percent=decision.overall_percent,
            subjects=tuple(s.to_dict() for s in decision.standings),
            unexamined=decision.unexamined,
        )
        try:
            with self._uow() as uow:
                uow.promotions.add(promotion)
                uow.events.publish(
                    [
                        grade_promoted(
                            student_ref,
                            grade_key,
                            promotion.promotion_id,
                            promotion.overall_percent,
                            now,
                        )
                    ]
                )
                uow.commit()
        except IntegrityError:
            return None  # a concurrent submit recorded it first
        return promotion

    # --------------------------------------------------------------------------- results

    def _review(self, sitting: ExamSitting) -> list[dict[str, Any]]:
        """Per item, after submission only: the prompt, the learner's answer, right or not, and
        the right answer (from the pinned version)."""
        out: list[dict[str, Any]] = []
        for position, p in enumerate(sitting.items, start=1):
            a = sitting.answers.get(p.item_ref)
            item = self._item(p.lesson_id, p.lesson_version, p.item_ref)
            withdrawn = a is not None and a.correct is None
            out.append(
                {
                    "position": position,
                    "item_ref": p.item_ref,
                    "objective_code": p.objective_code,
                    "kind": item.kind if item else None,
                    "prompt": dict(item.prompt) if item else {},
                    "options": list(item.options) if item else [],
                    "left_count": item.left_count if item else 0,
                    "your_answer": dict(a.answer) if a is not None and not withdrawn else None,
                    "correct": None if withdrawn or a is None else bool(a.correct),
                    "withdrawn": withdrawn,
                    "correct_answer": correct_answer(item) if item and not withdrawn else None,
                }
            )
        return out

    def result(self, sitting: ExamSitting) -> dict[str, Any]:
        """A submitted sitting's result, review, remediation and retake date."""
        now = self._now()
        path = self._path(sitting.student_ref)
        titles: dict[str, dict[str, str]] = {}
        lesson_of: dict[str, str] = {}
        for unit in path.units:
            for lesson in unit.lessons:
                for code in lesson.objective_codes:
                    titles.setdefault(code, dict(lesson.title))
                    lesson_of.setdefault(code, lesson.lesson_id)
        for o in sitting.blueprint.get("objectives", []):
            titles.setdefault(str(o["objective_code"]), dict(o.get("title") or {}))
            lesson_of.setdefault(str(o["objective_code"]), str(o.get("lesson_id") or ""))
        _, _, sittings, promotions = self._load(sitting.student_ref)
        own = [
            s
            for s in sittings
            if s.subject_key == sitting.subject_key and s.grade_key == sitting.grade_key
        ]
        retake = exam_retake(
            own, now, float(sitting.blueprint.get("retake_wait_s") or self.settings.retake_wait_s)
        )
        r = sitting.result
        missed = r.missed_objectives if r is not None else ()
        promotion = next((p for p in promotions if p.grade_key == sitting.grade_key), None)
        return {
            "sitting_id": sitting.sitting_id,
            "subject_key": sitting.subject_key,
            "subject_title": dict(sitting.subject_title),
            "grade_key": sitting.grade_key,
            **self._labels(),
            "status": sitting.status.value,
            "started_at": sitting.started_at,
            "finished_at": sitting.finished_at,
            "score_percent": r.score_percent if r else None,
            "passed": r.passed if r else False,
            "pass_mark": sitting.pass_percent,
            "correct": r.correct if r else 0,
            "total": r.total if r else 0,
            "per_objective": [
                {
                    "objective_code": o.objective_code,
                    "title": titles.get(o.objective_code, {}),
                    "correct": o.correct,
                    "total": o.total,
                    "percent": o.percent,
                    "met": o.met(sitting.pass_percent),
                }
                for o in (r.breakdown if r else ())
            ],
            "timing": sitting.timing(now),
            "review": self._review(sitting) if sitting.scored else [],
            "remediation": [
                {
                    "objective_code": code,
                    "title": titles.get(code, {}),
                    "lesson_id": lesson_of.get(code) or None,
                }
                for code in missed
            ],
            "can_retake": retake.allowed,
            "retake_after": retake.allowed_after,
            "promotion": (
                promotion.to_dict(grade_label(promotion.grade_key, self._grades))
                if promotion
                else None
            ),
        }

    def results(self, student_ref: str) -> dict[str, Any]:
        """The learner's examination results (every grade): submitted and unfinished sittings
        and promotion events — the academic record's examination section. Open sittings are not
        results and are not listed."""
        _, _, sittings, promotions = self._load(student_ref)
        closed = [s for s in sittings if s.status is not SittingStatus.IN_PROGRESS]
        return {
            **self._labels(),
            "examinations": [sitting_summary(s) for s in closed],
            "promotions": [p.to_dict(grade_label(p.grade_key, self._grades)) for p in promotions],
        }

    def report_records(self, student_ref: str) -> list[dict[str, Any]]:
        """Submitted sittings for report cards (finished_at in the card period decides)."""
        _, _, sittings, _ = self._load(student_ref)
        return [sitting_summary(s) for s in sittings if s.scored]

    def standing(self, student_ref: str) -> PromotionDecision:
        path = self._path(student_ref)
        _, _, sittings, _ = self._load(student_ref)
        return promotion_decision(
            self._blueprints(path),
            [s for s in sittings if s.grade_key == path.grade_key],
            self.settings.overall_pass_percent,
        )

    # -------------------------------------------------------------------------- helpers

    @staticmethod
    def _retrying(fn: Callable[[], _T]) -> _T:
        try:
            return retry_on_conflict(fn)
        except ConcurrencyConflictError as exc:
            raise conflict("examination write conflict; please retry") from exc


def sitting_summary(s: ExamSitting) -> dict[str, Any]:
    r = s.result
    return {
        "sitting_id": s.sitting_id,
        "kind": s.kind.value,
        "grade_key": s.grade_key,
        "subject_key": s.subject_key,
        "subject_title": dict(s.subject_title),
        "label": EXAM_LABEL,
        "accredited": False,
        "started_at": s.started_at,
        "finished_at": s.finished_at,
        "state": "submitted" if s.scored else "incomplete",
        "score_percent": r.score_percent if r else None,
        "passed": r.passed if r else None,
        "pass_mark": s.pass_percent,
        "correct": r.correct if r else None,
        "total": r.total if r else None,
        "timing": s.timing(),
        "per_objective": [
            {
                "objective_code": o.objective_code,
                "correct": o.correct,
                "total": o.total,
                "percent": o.percent,
                "met": o.met(s.pass_percent),
            }
            for o in (r.breakdown if r else ())
        ],
    }


def _answer_fields(given: Answer) -> dict[str, Any]:
    if given.option is not None:
        return {"option": given.option}
    if given.text is not None:
        return {"text": given.text}
    if given.order is not None:
        return {"order": list(given.order)}
    return {"pairs": [list(p) for p in given.pairs or ()]}
