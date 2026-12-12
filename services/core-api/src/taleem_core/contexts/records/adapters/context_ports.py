"""Adapters onto other contexts, built from callables the composition root supplies.

No learning, identity, school or curriculum module is imported here: each adapter is duck-typed
over the JSON-shaped values those contexts' public services return, so the records context depends
on behaviour, not on their models.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..application.ports import PackProfile
from ..domain.academic import (
    INCOMPLETE,
    NOT_YET,
    PASSED,
    Calendar,
    ExamResultFact,
    GradeFacts,
    LessonFact,
    SittingFact,
    SubjectFact,
    TermSpec,
    UnitFact,
)

_RESULT = {"passed": PASSED, "failed": NOT_YET, "incomplete": INCOMPLETE}


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _text(value: Any) -> dict[str, str]:
    return {str(k): str(v) for k, v in dict(value or {}).items() if v}


def grade_facts_from(row: Mapping[str, Any]) -> GradeFacts:
    """``ProgressionService.grade_facts`` rows -> domain facts (open sittings never arrive)."""
    subjects: list[SubjectFact] = []
    for s in row.get("subjects") or []:
        units: list[UnitFact] = []
        for u in s.get("units") or []:
            lessons = tuple(
                LessonFact(
                    lesson_id=str(x["lesson_id"]),
                    title=_text(x.get("title")),
                    objective_codes=tuple(str(c) for c in x.get("objective_codes") or ()),
                    started_at=_num(x.get("started_at")),
                    completed_at=_num(x.get("completed_at")),
                    mastered_at=_num(x.get("mastered_at")),
                )
                for x in u.get("lessons") or []
            )
            sittings = tuple(
                SittingFact(
                    sitting_id=str(x["sitting_id"]),
                    result=_RESULT[str(x["status"])],
                    score_percent=_num(x.get("score_percent")),
                    pass_mark=int(x.get("pass_mark") or 0),
                    started_at=float(x["started_at"]),
                    finished_at=_num(x.get("finished_at")),
                )
                for x in u.get("sittings") or []
                if str(x.get("status")) in _RESULT
            )
            units.append(UnitFact(str(u["unit_key"]), _text(u.get("title")), lessons, sittings))
        subjects.append(SubjectFact(str(s["subject_key"]), _text(s.get("title")), tuple(units)))
    return GradeFacts(
        pack_id=str(row.get("pack_id") or ""),
        grade_key=str(row["grade_key"]),
        subjects=tuple(subjects),
        attempt_times=tuple(
            t for t in (_num(v) for v in row.get("attempt_times") or ()) if t is not None
        ),
    )


class CallableLearningFacts:
    """``LearningFacts`` over the progression service (``current_grade_key`` + ``grade_facts``)."""

    def __init__(
        self,
        current_grade_key: Callable[[str], str],
        grade_facts: Callable[[str, Sequence[str]], list[dict[str, Any]]],
    ) -> None:
        self._current = current_grade_key
        self._facts = grade_facts

    def current_grade_key(self, student_ref: str) -> str:
        return self._current(student_ref)

    def grade_facts(self, student_ref: str, grade_keys: Sequence[str]) -> list[GradeFacts]:
        return [grade_facts_from(row) for row in self._facts(student_ref, list(grade_keys))]


class CallablePackCatalog:
    """``PackCatalog`` over a lookup returning ``{"grade_keys", "roster", "year_start_month",
    "terms": [{"key", "name"}], "pass_mark"}`` (or None for an unknown pack: the default pack's
    profile is used, under the unknown pack's id)."""

    def __init__(
        self, lookup: Callable[[str], Mapping[str, Any] | None], default_pack_id: str
    ) -> None:
        self._lookup = lookup
        self._default = default_pack_id

    def profile(self, pack_id: str) -> PackProfile:
        row = self._lookup(pack_id) or self._lookup(self._default) or {}
        terms = tuple(
            TermSpec(str(t["key"]), str(t.get("name") or t["key"])) for t in row.get("terms") or ()
        )
        calendar = (
            Calendar(int(row.get("year_start_month") or 4), terms)
            if terms
            else Calendar(int(row.get("year_start_month") or 4))
        )
        return PackProfile(
            pack_id=pack_id or self._default,
            grade_keys=tuple(str(g) for g in row.get("grade_keys") or ()),
            roster={
                str(g): tuple(str(s) for s in subjects)
                for g, subjects in dict(row.get("roster") or {}).items()
            },
            calendar=calendar,
            pass_mark=int(row.get("pass_mark") or 70),
            grade_labels={
                str(g): {str(k): str(v) for k, v in dict(labels).items()}
                for g, labels in dict(row.get("grade_labels") or {}).items()
            },
        )


class CallableLearnerDirectory:
    """``LearnerDirectory`` over identity and school. Every call reads live state (no cache)."""

    def __init__(
        self,
        guardian_of: Callable[[str], str | None],
        learner: Callable[[str], dict[str, Any] | None],
        teacher_sees: Callable[[str, str], bool],
    ) -> None:
        self._guardian_of = guardian_of
        # ``learner(ref)`` -> ``{"display_name", "refusal"}`` or None (no such learner).
        self._learner = learner
        self._teacher_sees = teacher_sees

    def guardian_of(self, student_ref: str) -> str | None:
        return self._guardian_of(student_ref)

    def display_name(self, student_ref: str) -> str | None:
        row = self._learner(student_ref)
        return str(row.get("display_name") or "") if row else None

    def learning_refusal(self, student_ref: str) -> str | None:
        row = self._learner(student_ref)
        if row is None:
            return "inactive"
        refusal = row.get("refusal")
        return str(refusal) if refusal else None

    def teacher_sees(self, teacher_ref: str, student_ref: str) -> bool:
        return self._teacher_sees(teacher_ref, student_ref)


class CallableExaminationResults:
    """``ExaminationResults`` over the examinations module's ``results(student_ref)`` (learning
    context, EXAMINATION_CONTRACT): ``{"examinations": [sitting summaries], "promotions":
    [promotion dicts]}``. Only submitted sittings are results; nothing is re-scored."""

    def __init__(self, results: Callable[[str], Mapping[str, Any]]) -> None:
        self._results = results

    def results(self, student_ref: str) -> list[tuple[str, ExamResultFact]]:
        out: list[tuple[str, ExamResultFact]] = []
        for s in self._results(student_ref).get("examinations") or []:
            finished = _num(s.get("finished_at"))
            if s.get("state") != "submitted" or finished is None:
                continue
            passed = s.get("passed")
            out.append(
                (
                    str(s.get("grade_key") or ""),
                    ExamResultFact(
                        result_id=str(s["sitting_id"]),
                        subject_key=str(s.get("subject_key") or ""),
                        title=_text(s.get("subject_title")),
                        score_percent=_num(s.get("score_percent")),
                        passed=passed if isinstance(passed, bool) else None,
                        recorded_at=finished,
                        label=str(s.get("label") or ""),
                    ),
                )
            )
        return out

    def promotions(self, student_ref: str) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for p in self._results(student_ref).get("promotions") or []:
            at = _num(p.get("promoted_at"))
            grade = str(p.get("grade_key") or "")
            if at is None or not grade or (grade in out and out[grade]["promoted_at"] <= at):
                continue
            out[grade] = {"promoted_at": at, "overall_percent": _num(p.get("overall_percent"))}
        return out


class CallableReportCards:
    """``ReportCards`` over the reporting service (``system_card_for_period`` +
    ``card_integrity``). Reporting's Problems pass through unchanged."""

    def __init__(
        self,
        system_card: Callable[[str, int, int], dict[str, Any]],
        integrity: Callable[[str], dict[str, Any] | None],
    ) -> None:
        self._system_card = system_card
        self._integrity = integrity

    def system_card(self, student_ref: str, period_start: int, period_end: int) -> dict[str, Any]:
        return self._system_card(student_ref, period_start, period_end)

    def integrity(self, card_id: str) -> dict[str, Any] | None:
        return self._integrity(card_id)
