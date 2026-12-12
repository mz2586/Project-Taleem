"""Path seeding from a grade placement (pure): where each subject's path starts, and what to
revisit first.

A finished grade placement (``grade_placement``) gives, per subject, a grade key, a unit and the
prerequisite gaps found below it. This module turns that into a **path seed** over the published
path of each grade, read through the progression module's public model (``GradePath`` /
``PathUnit`` / ``unit_key_of`` / ``grade_level_of`` / ``grade_label``) — progression itself is not
changed:

- ``start``: the placed unit's first lesson (a ``lesson`` step, reason ``placement``), or the
  grade's first published unit when the placed unit is no longer on the path;
- ``placed_out``: the units of the placed grade before the start (the learner showed they know
  them; nothing is marked mastered — that still comes only from practice evidence);
- ``remediation``: one ``lesson`` step (reason ``remediation``) per prerequisite gap, in
  curriculum order, naming the lesson that teaches the missed objective, if published.

Nothing here writes mastery or skips a unit check: the seed only says where to begin.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .grade_placement import Gap, SubjectPlacement
from .progression import (
    GradePath,
    GradeScheme,
    PathUnit,
    grade_label,
    grade_level_of,
    unit_key_of,
)


@dataclass(frozen=True)
class SeedStep:
    kind: str  # "lesson"
    reason: str  # "placement" | "remediation"
    grade_key: str
    unit_key: str
    lesson_id: str | None
    objective_code: str | None
    title: Mapping[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "reason": self.reason,
            "grade_key": self.grade_key,
            "unit_key": self.unit_key,
            "lesson_id": self.lesson_id,
            "objective_code": self.objective_code,
            "title": dict(self.title),
        }


@dataclass(frozen=True)
class SubjectSeed:
    subject_key: str
    grade_key: str | None
    grade: int | str | None
    grade_title: Mapping[str, str]
    start: SeedStep | None
    placed_out: tuple[str, ...]
    remediation: tuple[SeedStep, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject_key": self.subject_key,
            "grade_key": self.grade_key,
            "grade": self.grade,
            "grade_title": dict(self.grade_title),
            "start": self.start.to_dict() if self.start else None,
            "placed_out": list(self.placed_out),
            "remediation": [r.to_dict() for r in self.remediation],
        }


def _subject_units(path: GradePath | None, subject_key: str) -> tuple[PathUnit, ...]:
    if path is None:
        return ()
    subject = next((s for s in path.subjects if s.key == subject_key), None)
    return subject.units if subject is not None else ()


def _lesson_step(
    unit: PathUnit, grade_key: str, reason: str, objective_code: str | None = None
) -> SeedStep:
    lesson = next(
        (x for x in unit.lessons if objective_code and objective_code in x.objective_codes),
        unit.lessons[0] if unit.lessons else None,
    )
    code = objective_code or (
        lesson.objective_codes[0] if lesson and lesson.objective_codes else None
    )
    return SeedStep(
        kind="lesson",
        reason=reason,
        grade_key=grade_key,
        unit_key=unit.unit_key,
        lesson_id=lesson.lesson_id if lesson else None,
        objective_code=code,
        title=dict(lesson.title) if lesson else dict(unit.title),
    )


def _start_unit(units: Sequence[PathUnit], unit_key: str | None) -> tuple[int, PathUnit] | None:
    if not units:
        return None
    keys = [unit_key_of(u.unit_id) for u in units]
    if unit_key in keys:
        i = keys.index(unit_key)
        return i, units[i]
    return 0, units[0]


def _gap_step(gap: Gap, paths: Mapping[str, GradePath], subject_key: str) -> SeedStep:
    for unit in _subject_units(paths.get(gap.grade_key), subject_key):
        if any(gap.objective_code in lesson.objective_codes for lesson in unit.lessons):
            return _lesson_step(unit, gap.grade_key, "remediation", gap.objective_code)
    return SeedStep(
        "lesson", "remediation", gap.grade_key, gap.unit_key, None, gap.objective_code, {}
    )


def seed_subject(
    result: SubjectPlacement,
    paths: Mapping[str, GradePath],
    scheme: GradeScheme | None = None,
) -> SubjectSeed:
    grade_key = result.grade_key
    units = _subject_units(paths.get(grade_key) if grade_key else None, result.subject_key)
    found = _start_unit(units, result.unit_key)
    start = _lesson_step(found[1], grade_key or "", "placement") if found and grade_key else None
    placed_out = tuple(u.unit_key for u in units[: found[0]]) if found else ()
    seen: set[str] = set()
    remediation: list[SeedStep] = []
    for gap in result.gaps:
        if gap.objective_code in seen:
            continue
        seen.add(gap.objective_code)
        remediation.append(_gap_step(gap, paths, result.subject_key))
    grades = scheme if scheme is not None else _default_scheme()
    level = grade_level_of(grade_key, grades) if grade_key else None
    return SubjectSeed(
        subject_key=result.subject_key,
        grade_key=grade_key,
        grade=(level if level is not None else grade_key),
        grade_title=grade_label(grade_key, grades) if grade_key else {},
        start=start,
        placed_out=placed_out,
        remediation=tuple(remediation),
    )


def seed_path(
    results: Sequence[SubjectPlacement],
    paths: Mapping[str, GradePath],
    scheme: GradeScheme | None = None,
) -> tuple[SubjectSeed, ...]:
    """The path seed of every placed subject (``paths``: grade key -> its published path)."""
    return tuple(
        seed_subject(r, paths, scheme) for r in results if r.done and r.grade_key is not None
    )


def _default_scheme() -> GradeScheme:
    """The default curriculum pack's grades (callers should pass the placement's own pack)."""
    from ...curriculum_studio.domain.packs import default_pack

    return default_pack()
