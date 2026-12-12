"""The learner's grade, as progression and examinations both read it.

The enrolment ``gradeLevel`` (identity) selects the pack grade the learner joined at; each
promotion recorded in ``learning.grade_promotion`` (EXAMINATION_CONTRACT) then moves them to the
next grade in the pack's grade order (``domain.learner_path.grade_standing``). The identity grade
level itself is never changed here (that is an owner decision): promotion is read, not written back.
"""

from __future__ import annotations

from collections.abc import Callable

from ..adapters.persistence.uow import LearningUnitOfWork
from ..domain.examination import GradePromotion
from ..domain.learner_path import GradeStanding, grade_standing
from ..domain.progression import GradeScheme, grade_key_for

DEFAULT_GRADE_LEVEL = 4  # the identity context's enrolment default


class LearnerGrades:
    def __init__(
        self,
        uow_factory: Callable[[], LearningUnitOfWork],
        grade_of: Callable[[str], int | None],
        grades: GradeScheme,
    ) -> None:
        self._uow = uow_factory
        self._grade_of = grade_of
        self._grades = grades

    def enrolled_key(self, student_ref: str) -> str:
        """The pack grade key of the learner's enrolment ``gradeLevel``."""
        level = DEFAULT_GRADE_LEVEL if (found := self._grade_of(student_ref)) is None else found
        key = grade_key_for(level, self._grades)
        # A level the curriculum does not have yields an empty path (no grade, no lessons).
        return key if key is not None else f"level:{level}"

    def standing_from(self, student_ref: str, promotions: list[GradePromotion]) -> GradeStanding:
        return grade_standing(self.enrolled_key(student_ref), promotions, self._grades.grade_keys)

    def standing(self, student_ref: str) -> GradeStanding:
        """The enrolment grade, moved on by every promotion recorded for the learner."""
        with self._uow() as uow:
            promotions = uow.promotions.for_student(student_ref)
        return self.standing_from(student_ref, promotions)
