"""The learner's own path (pure): the grade the learner is at, and the grade each subject is
taught at.

Two stored facts move a learner off the plain enrolment-grade path:

- **Promotion** (``learning.grade_promotion``, EXAMINATION_CONTRACT): passing the end-of-grade
  examinations of a grade moves the learner to the *next grade in the pack's grade order*. A
  promotion from a grade the learner is not at changes nothing; promotions chain (G4 -> G5 -> G6)
  and never move a learner back. The grade order is pack data, never a constant here.
- **Grade placement** (``learning.grade_placement``, its ``path_seed``): per subject, the grade and
  unit to start at, the units before it (placed out — the learner showed they know them, which is
  *not* mastery: nothing is marked mastered) and the prerequisite gaps to revisit first. A
  placement applies until a later promotion supersedes it.

A subject placed *below* the learner's grade climbs one grade at a time: once every unit of the
subject in that grade is completed (unit check passed) or placed out, the subject moves to the
next grade, up to the learner's grade. A subject placed at or above the learner's grade stays at
its placed grade. Each subject is taught at exactly one grade at a time, so unit keys stay unique
on the path.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .examination import GradePromotion


@dataclass(frozen=True)
class GradeStanding:
    """Where the learner is: their enrolment grade and the grade promotions moved them to."""

    enrolled_grade_key: str
    grade_key: str
    # The last promotion applied (the one that moved the learner to ``grade_key``), if any.
    promotion: GradePromotion | None = None

    @property
    def promoted_at(self) -> float | None:
        return self.promotion.promoted_at if self.promotion is not None else None

    def promoted_from_dict(self) -> dict[str, Any] | None:
        p = self.promotion
        if p is None:
            return None
        return {
            "promotion_id": p.promotion_id,
            "grade_key": p.grade_key,
            "promoted_at": p.promoted_at,
        }


def next_grade(grade_key: str, order: Sequence[str]) -> str | None:
    """The grade after ``grade_key`` in the pack's grade order (None: last, or not a grade)."""
    if grade_key not in order:
        return None
    i = list(order).index(grade_key)
    return order[i + 1] if i + 1 < len(order) else None


def grade_standing(
    enrolled_grade_key: str, promotions: Sequence[GradePromotion], order: Sequence[str]
) -> GradeStanding:
    """Follow the promotion chain from the enrolment grade through the pack's grade order.

    Each step needs a promotion *from the grade the learner is at*; a promotion from the last
    grade of the pack leaves the learner there (there is nothing after it)."""
    by_grade: dict[str, GradePromotion] = {}
    for p in sorted(promotions, key=lambda p: p.promoted_at):
        by_grade.setdefault(p.grade_key, p)
    current = enrolled_grade_key
    applied: GradePromotion | None = None
    # The index strictly increases along ``order``, so the walk always ends.
    while current in by_grade:
        following = next_grade(current, order)
        if following is None:
            break
        applied = by_grade[current]
        current = following
    return GradeStanding(enrolled_grade_key, current, applied)


# ------------------------------------------------------------------------- the placement seed


@dataclass(frozen=True)
class RemediationStep:
    """A prerequisite gap the placement found: the lesson that teaches it, revisited first."""

    subject_key: str
    grade_key: str
    unit_key: str
    lesson_id: str | None
    objective_code: str | None
    title: Mapping[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "lesson",
            "reason": "remediation",
            "grade_key": self.grade_key,
            "unit_key": self.unit_key,
            "lesson_id": self.lesson_id,
            "objective_code": self.objective_code,
            "title": dict(self.title),
        }


@dataclass(frozen=True)
class PlacedSubject:
    """One subject's placement, read back from a stored ``path_seed`` entry."""

    subject_key: str
    grade_key: str
    start_unit_key: str | None
    placed_out: frozenset[str]
    remediation: tuple[RemediationStep, ...]


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _title(value: object) -> dict[str, str]:
    if not isinstance(value, Mapping):
        return {}
    return {str(k): str(v) for k, v in value.items() if isinstance(v, str)}


def placed_subjects(
    path_seed: Sequence[Mapping[str, Any]] | None, order: Sequence[str]
) -> dict[str, PlacedSubject]:
    """The stored seed of a completed placement, per subject (``placement_path.SubjectSeed``
    dicts). An entry without a subject or with a grade the pack does not have is ignored."""
    out: dict[str, PlacedSubject] = {}
    for entry in path_seed or ():
        subject = _text(entry.get("subject_key"))
        grade = _text(entry.get("grade_key"))
        if subject is None or grade is None or grade not in order or subject in out:
            continue
        start = entry.get("start")
        start_unit = _text(start.get("unit_key")) if isinstance(start, Mapping) else None
        steps: list[RemediationStep] = []
        for raw in entry.get("remediation") or ():
            if not isinstance(raw, Mapping):
                continue
            steps.append(
                RemediationStep(
                    subject_key=subject,
                    grade_key=_text(raw.get("grade_key")) or grade,
                    unit_key=_text(raw.get("unit_key")) or "",
                    lesson_id=_text(raw.get("lesson_id")),
                    objective_code=_text(raw.get("objective_code")),
                    title=_title(raw.get("title")),
                )
            )
        placed_out = entry.get("placed_out") or ()
        out[subject] = PlacedSubject(
            subject_key=subject,
            grade_key=grade,
            start_unit_key=start_unit,
            placed_out=frozenset(str(u) for u in placed_out if isinstance(u, str)),
            remediation=tuple(steps),
        )
    return out


def placement_applies(completed_at: float | None, standing: GradeStanding) -> bool:
    """A completed placement shapes the path until a later promotion supersedes it."""
    if completed_at is None:
        return False
    promoted_at = standing.promoted_at
    return promoted_at is None or completed_at > promoted_at


def subject_grades(placed_grade: str, grade_key: str, order: Sequence[str]) -> tuple[str, ...]:
    """The grades a placed subject climbs through: from its placed grade up to the learner's
    grade when placed below it, otherwise just its placed grade."""
    if placed_grade not in order:
        return ()
    keys = list(order)
    start = keys.index(placed_grade)
    if grade_key in keys and keys.index(grade_key) > start:
        return tuple(keys[start : keys.index(grade_key) + 1])
    return (placed_grade,)


def subject_grade(candidates: Sequence[str], done: Callable[[str], bool]) -> str | None:
    """The first candidate grade whose units of the subject are not all done (the last when every
    one is done; None without candidates)."""
    for grade in candidates:
        if not done(grade):
            return grade
    return candidates[-1] if candidates else None
