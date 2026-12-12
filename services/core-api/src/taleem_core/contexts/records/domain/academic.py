"""Academic records (pure): the calendar, grade standing, grade completion, and the transcript.

ACADEMIC_RECORDS_CONTRACT.md. Everything here derives from **facts** the learning context already
holds — when each lesson was first started, when its practice was completed, when its objectives
were mastered (``ObjectiveMastered`` events), every unit-check sitting, and the end-of-grade
examination results and promotions the examinations module recorded (read-only) — and from the
curriculum pack's requirements. Report cards are not derived here: they are the reporting
context's cards (REPORT_CARD_CONTRACT); this context names their term / year periods from the
pack calendar, signs them and cites them. Nothing reads a
clock or a store, so the same facts always give the same body.

**Standing as of a moment.** Every state is derived *as of* a time ``T`` (strictly before it), so
a later lesson never leaks into an earlier standing:

* lesson: ``mastered`` when every objective has an ``ObjectiveMastered`` event before ``T``;
  ``practised`` when its practice was completed before ``T``; ``in_progress`` when any evidence
  came before ``T``; else ``not_started``. Practice done is never shown as mastery.
* unit: ``completed`` when a unit check was passed before ``T``; ``ready_for_check`` when every
  lesson was practised; ``in_progress`` on any lesson evidence or sitting; else ``not_started``.
* subject: ``completed`` when every unit is completed; ``content_unavailable`` when the published
  path has no unit for it (the learner cannot complete what is not published).
* grade completion: ``completed`` only when **every subject the pack's roster requires for the
  grade** is completed. A grade the roster does not list (a pack without that grade) falls back to
  the subjects on the published path, and says so (``requirements_source``). This is stricter than
  the path's own grade state, which counts only published units.

A completed grade is labelled "<grade> completed in Taleem — not an accredited certificate", and
every document carries ``NOT_ACCREDITED``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

RECORD_FORMAT = "taleem.academic-record/1"
DERIVATION = "taleem.records.derive/1"
ISSUER = {"id": "system", "name": "Taleem"}
NOT_ACCREDITED: dict[str, str] = {
    "en": "Taleem internal record — not an accredited qualification",
    "ur": "تعلیم کا اندرونی ریکارڈ — یہ کوئی تسلیم شدہ تعلیمی سند نہیں ہے",
}
PERIOD_RULE = "start_inclusive_end_exclusive"
YEAR_KEY = "year"
KIND_REPORT_CARD, KIND_TRANSCRIPT = "report_card", "transcript"
# Stored in ``records.academic_document``: transcripts. Report cards are the reporting context's
# cards; records only signs them (``records.report_card_signature``).
KINDS: tuple[str, ...] = (KIND_TRANSCRIPT,)

# Grade completion / subject / unit / lesson states.
NOT_STARTED, IN_PROGRESS, COMPLETED = "not_started", "in_progress", "completed"
CONTENT_UNAVAILABLE = "content_unavailable"
READY_FOR_CHECK = "ready_for_check"
PRACTISED, MASTERED = "practised", "mastered"
SOURCE_PACK_ROSTER, SOURCE_PUBLISHED_PATH = "pack_roster", "published_path"

# Unit-check sitting results as the record names them (below the pass mark is "not yet").
PASSED, NOT_YET, INCOMPLETE = "passed", "not_yet", "incomplete"

_YEAR_LABEL = re.compile(r"^(\d{4})(?:-(\d{2}))?$")


class RecordsError(ValueError):
    """A records rule refused the request; ``code`` is the stable API error code."""

    def __init__(self, code: str, message: str, *, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


# --------------------------------------------------------------------------------- grades


@dataclass(frozen=True)
class GradeNames:
    """The pack's grade scheme as records needs it: journey order and localized labels
    (``CurriculumPack.grade_keys`` / ``grade_label``). Empty: the PK-NCP-style fallback."""

    order: tuple[str, ...] = ()
    labels: Mapping[str, Mapping[str, str]] = field(default_factory=dict)

    def rank(self, grade_key: str) -> int:
        if grade_key in self.order:
            return self.order.index(grade_key)
        return len(self.order) + grade_rank(grade_key)

    def label(self, grade_key: str) -> dict[str, str]:
        out = grade_label(grade_key)
        out.update({k: v for k, v in (self.labels.get(grade_key) or {}).items() if v})
        return out


def grade_rank(grade_key: str) -> int:
    """Fallback journey order when the pack gives none: ``KG`` first, then ``G1`` … ``G12``;
    unknown keys last."""
    if grade_key == "KG":
        return 0
    if grade_key[:1] == "G" and grade_key[1:].isdigit():
        return int(grade_key[1:])
    return 1000


def grade_label(grade_key: str) -> dict[str, str]:
    if grade_key == "KG":
        return {"en": "Kindergarten (early years)", "ur": "کنڈرگارٹن (ابتدائی سال)"}
    if grade_key[:1] == "G" and grade_key[1:].isdigit():
        return {"en": f"Grade {grade_key[1:]}", "ur": f"جماعت {grade_key[1:]}"}
    return {"en": grade_key, "ur": grade_key}


def completion_label(grade_key: str, names: GradeNames | None = None) -> dict[str, str]:
    label = (names or GradeNames()).label(grade_key)
    return {
        "en": f"{label['en']} completed in Taleem — not an accredited certificate",
        "ur": f"{label['ur']} تعلیم میں مکمل — یہ تسلیم شدہ سند نہیں ہے",
    }


def promotion_label(grade_key: str, names: GradeNames | None = None) -> dict[str, str]:
    label = (names or GradeNames()).label(grade_key)
    return {
        "en": f"Promoted from {label['en']} inside Taleem — internal, not an accredited "
        "qualification",
        "ur": f"{label['ur']} سے تعلیم کے اندر ترقی — اندرونی، یہ تسلیم شدہ سند نہیں ہے",
    }


# ------------------------------------------------------------------------------- calendar


@dataclass(frozen=True)
class TermSpec:
    key: str
    name: str


@dataclass(frozen=True)
class PeriodSpec:
    """A term or the whole academic year: ``start <= t < end`` (UTC epoch seconds)."""

    key: str
    name: str
    start: int
    end: int

    def contains(self, at: float) -> bool:
        return self.start <= at < self.end


def _epoch(year: int, month: int) -> int:
    return int(datetime(year, month, 1, tzinfo=UTC).timestamp())


def _add_months(year: int, month: int, n: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + n
    return index // 12, index % 12 + 1


@dataclass(frozen=True)
class Calendar:
    """The pack's academic calendar (descriptive in the pack; here it only names periods).

    The year starts on the first day of ``year_start_month`` (UTC). Terms divide it into equal
    runs of whole months, in the pack's order (12 / n months each; any remainder goes to the
    first terms). The pack gives no term dates, so this split is Taleem's, and says so
    (``TERM_RULE``)."""

    year_start_month: int = 4
    terms: tuple[TermSpec, ...] = (
        TermSpec("term-1", "First term"),
        TermSpec("term-2", "Second term"),
    )

    TERM_RULE = "equal_whole_month_split_of_the_academic_year"

    def __post_init__(self) -> None:
        if not 1 <= self.year_start_month <= 12:
            raise ValueError("year_start_month must be 1-12")
        if not self.terms or len(self.terms) > 12:
            raise ValueError("a calendar needs 1-12 terms")
        if len({t.key for t in self.terms} | {YEAR_KEY}) != len(self.terms) + 1:
            raise ValueError("term keys must be unique and not 'year'")

    def year_of(self, at: float) -> str:
        moment = datetime.fromtimestamp(at, tz=UTC)
        start = moment.year if moment.month >= self.year_start_month else moment.year - 1
        return self._label(start)

    def _label(self, start_year: int) -> str:
        if self.year_start_month == 1:
            return f"{start_year:04d}"
        return f"{start_year:04d}-{(start_year + 1) % 100:02d}"

    def _start_year(self, label: str) -> int:
        match = _YEAR_LABEL.match(label or "")
        if match is None:
            raise RecordsError("INVALID_ACADEMIC_YEAR", "academic_year must look like 2026-27")
        start = int(match.group(1))
        if self._label(start) != label:
            raise RecordsError(
                "INVALID_ACADEMIC_YEAR", f"academic_year must be {self._label(start)!r} here"
            )
        return start

    def periods(self, label: str) -> list[PeriodSpec]:
        """The terms of the academic year ``label``, then the whole year."""
        start_year = self._start_year(label)
        n = len(self.terms)
        out: list[PeriodSpec] = []
        y, m = start_year, self.year_start_month
        for i, term in enumerate(self.terms):
            months = 12 // n + (1 if i < 12 % n else 0)
            ny, nm = _add_months(y, m, months)
            out.append(PeriodSpec(term.key, term.name, _epoch(y, m), _epoch(ny, nm)))
            y, m = ny, nm
        out.append(
            PeriodSpec(
                YEAR_KEY,
                "Academic year",
                _epoch(start_year, self.year_start_month),
                _epoch(start_year + 1, self.year_start_month),
            )
        )
        return out

    def period(self, label: str, key: str) -> PeriodSpec:
        found = next((p for p in self.periods(label) if p.key == key), None)
        if found is None:
            keys = ", ".join(p.key for p in self.periods(label))
            raise RecordsError("INVALID_PERIOD", f"period_key must be one of: {keys}")
        return found

    def years_between(self, first: float, last: float) -> list[str]:
        """Every academic-year label from the one containing ``first`` to the one of ``last``."""
        labels: list[str] = []
        label = self.year_of(first)
        last_label = self.year_of(last)
        while True:
            labels.append(label)
            if label == last_label or len(labels) > 30:
                return labels
            label = self._label(self._start_year(label) + 1)


# ---------------------------------------------------------------------------------- facts


@dataclass(frozen=True)
class LessonFact:
    """A published lesson of the grade with the moments that matter (None = not yet)."""

    lesson_id: str
    title: Mapping[str, str]
    objective_codes: tuple[str, ...]
    started_at: float | None = None  # first evidence of any kind
    completed_at: float | None = None  # practice completed (every practice item answered)
    mastered_at: float | None = None  # every objective has an ObjectiveMastered event by then


@dataclass(frozen=True)
class SittingFact:
    """A closed unit-check sitting (open sittings are not results and are not facts)."""

    sitting_id: str
    result: str  # passed | not_yet | incomplete
    score_percent: float | None
    pass_mark: int
    started_at: float
    finished_at: float | None

    @property
    def scored(self) -> bool:
        return self.result in (PASSED, NOT_YET) and self.finished_at is not None


@dataclass(frozen=True)
class UnitFact:
    unit_key: str
    title: Mapping[str, str]
    lessons: tuple[LessonFact, ...]
    sittings: tuple[SittingFact, ...] = ()


@dataclass(frozen=True)
class SubjectFact:
    subject_key: str
    title: Mapping[str, str]
    units: tuple[UnitFact, ...]


@dataclass(frozen=True)
class ExamResultFact:
    """An examination result as an examinations module recorded it (read-only)."""

    result_id: str
    subject_key: str
    title: Mapping[str, str]
    score_percent: float | None
    passed: bool | None
    recorded_at: float
    label: str = ""


@dataclass(frozen=True)
class GradeFacts:
    pack_id: str
    grade_key: str
    subjects: tuple[SubjectFact, ...]
    attempt_times: tuple[float, ...] = ()  # answered items on this grade's lessons (no placement)
    examinations: tuple[ExamResultFact, ...] = ()

    def activity_times(self, before: float) -> list[float]:
        times: list[float] = [t for t in self.attempt_times if t < before]
        for subject in self.subjects:
            for unit in subject.units:
                for lesson in unit.lessons:
                    for at in (lesson.started_at, lesson.completed_at, lesson.mastered_at):
                        if at is not None and at < before:
                            times.append(at)
                for s in unit.sittings:
                    for at2 in (s.started_at, s.finished_at):
                        if at2 is not None and at2 < before:
                            times.append(at2)
        times.extend(e.recorded_at for e in self.examinations if e.recorded_at < before)
        return times


@dataclass(frozen=True)
class GradeRequirements:
    """What completing the grade requires (from the curriculum pack)."""

    grade_key: str
    required_subjects: tuple[str, ...]
    source: str = SOURCE_PACK_ROSTER  # pack_roster | published_path
    pass_mark: int = 70
    subject_names: Mapping[str, Mapping[str, str]] = field(default_factory=dict)


def requirements_for(
    grade_key: str,
    roster: Mapping[str, Sequence[str]],
    facts: GradeFacts,
    *,
    pass_mark: int = 70,
) -> GradeRequirements:
    """The pack roster's subjects for the grade; a grade the roster lacks falls back to the
    subjects on the published path (and says so)."""
    listed = tuple(roster.get(grade_key, ()))
    if listed:
        return GradeRequirements(grade_key, listed, SOURCE_PACK_ROSTER, pass_mark)
    on_path = tuple(s.subject_key for s in facts.subjects if s.units)
    return GradeRequirements(grade_key, on_path, SOURCE_PUBLISHED_PATH, pass_mark)


# ------------------------------------------------------------------------------- standing


def _before(at: float | None, moment: float) -> bool:
    return at is not None and at < moment


def _ts(at: float | None) -> float | None:
    return None if at is None else round(float(at), 3)


def lesson_state_at(lesson: LessonFact, moment: float) -> str:
    if lesson.objective_codes and _before(lesson.mastered_at, moment):
        return MASTERED
    if _before(lesson.completed_at, moment):
        return PRACTISED
    if _before(lesson.started_at, moment):
        return IN_PROGRESS
    return NOT_STARTED


def _scored_by(unit: UnitFact, moment: float) -> list[SittingFact]:
    return [s for s in unit.sittings if s.scored and _before(s.finished_at, moment)]


def unit_completed_at(unit: UnitFact, moment: float) -> float | None:
    passed = [s.finished_at for s in _scored_by(unit, moment) if s.result == PASSED]
    return min((p for p in passed if p is not None), default=None)


def unit_state_at(unit: UnitFact, moment: float) -> str:
    if unit_completed_at(unit, moment) is not None:
        return COMPLETED
    states = [lesson_state_at(lesson, moment) for lesson in unit.lessons]
    if states and all(s in (PRACTISED, MASTERED) for s in states):
        return READY_FOR_CHECK
    if any(s != NOT_STARTED for s in states) or any(
        _before(s.started_at, moment) for s in unit.sittings
    ):
        return IN_PROGRESS
    return NOT_STARTED


def best_score_at(unit: UnitFact, moment: float) -> float | None:
    scores = [s.score_percent for s in _scored_by(unit, moment) if s.score_percent is not None]
    return max(scores, default=None)


def _unit_view(unit: UnitFact, moment: float) -> dict[str, Any]:
    scored = _scored_by(unit, moment)
    states = [lesson_state_at(lesson, moment) for lesson in unit.lessons]
    return {
        "unit_key": unit.unit_key,
        "title": dict(unit.title),
        "state": unit_state_at(unit, moment),
        "lessons_total": len(unit.lessons),
        "lessons_completed": sum(1 for s in states if s in (PRACTISED, MASTERED)),
        "lessons_mastered": sum(1 for s in states if s == MASTERED),
        "unit_checks_sat": len(scored),
        "best_score": best_score_at(unit, moment),
        "passed": unit_completed_at(unit, moment) is not None,
        "completed_at": _ts(unit_completed_at(unit, moment)),
    }


def subject_standing(
    subject: SubjectFact | None,
    subject_key: str,
    *,
    required: bool,
    moment: float,
    examinations: Sequence[ExamResultFact] = (),
    title: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    units = [u for u in (subject.units if subject is not None else ()) if u.lessons]
    views = [_unit_view(u, moment) for u in units]
    if not views:
        status = CONTENT_UNAVAILABLE
    elif all(v["state"] == COMPLETED for v in views):
        status = COMPLETED
    elif any(v["state"] != NOT_STARTED for v in views):
        status = IN_PROGRESS
    else:
        status = NOT_STARTED
    completed_at = max(v["completed_at"] for v in views) if status == COMPLETED and views else None
    exams = [_exam_view(e) for e in examinations if e.recorded_at < moment]
    return {
        "subject_key": subject_key,
        "title": dict(subject.title if subject is not None else (title or {})),
        "required": required,
        "status": status,
        "completed_at": completed_at,
        "units_total": len(views),
        "units_completed": sum(1 for v in views if v["state"] == COMPLETED),
        "lessons_total": sum(v["lessons_total"] for v in views),
        "lessons_completed": sum(v["lessons_completed"] for v in views),
        "lessons_mastered": sum(v["lessons_mastered"] for v in views),
        "unit_checks_sat": sum(v["unit_checks_sat"] for v in views),
        "units": views,
        "examinations": exams,
    }


def _exam_view(e: ExamResultFact) -> dict[str, Any]:
    return {
        "result_id": e.result_id,
        "title": dict(e.title),
        "label": e.label,
        "score_percent": e.score_percent,
        "passed": e.passed,
        "recorded_at": _ts(e.recorded_at),
    }


def grade_standing(
    facts: GradeFacts,
    requirements: GradeRequirements,
    moment: float,
    names: GradeNames | None = None,
) -> dict[str, Any]:
    """Every subject's standing as of ``moment`` (required first, in roster order; then any other
    subject on the path) and the grade's completion against the requirements."""
    by_key = {s.subject_key: s for s in facts.subjects}
    exams: dict[str, list[ExamResultFact]] = {}
    for e in facts.examinations:
        exams.setdefault(e.subject_key, []).append(e)
    subjects = [
        subject_standing(
            by_key.get(key),
            key,
            required=True,
            moment=moment,
            examinations=exams.get(key, ()),
            title=requirements.subject_names.get(key) or {"en": key, "ur": key},
        )
        for key in requirements.required_subjects
    ]
    for s in facts.subjects:
        if s.subject_key not in requirements.required_subjects and s.units:
            subjects.append(
                subject_standing(
                    s,
                    s.subject_key,
                    required=False,
                    moment=moment,
                    examinations=exams.get(s.subject_key, ()),
                )
            )
    required = [s for s in subjects if s["required"]]
    unavailable = [s["subject_key"] for s in required if s["status"] == CONTENT_UNAVAILABLE]
    done = [s for s in required if s["status"] == COMPLETED]
    if required and len(done) == len(required):
        status = COMPLETED
    elif facts.activity_times(moment):
        status = IN_PROGRESS
    else:
        status = NOT_STARTED
    completed_at = max(s["completed_at"] for s in done) if status == COMPLETED else None
    return {
        "completion": {
            "status": status,
            "requirements_source": requirements.source,
            "subjects_required": len(required),
            "subjects_completed": len(done),
            "content_unavailable": unavailable,
            "completed_at": completed_at,
            "accredited": False,
            "label": completion_label(facts.grade_key, names) if status == COMPLETED else None,
        },
        "subjects": subjects,
    }


# --------------------------------------------------------------------------- documents


def _totals(subjects: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    rows = list(subjects)
    return {
        "subjects": len(rows),
        "subjects_completed": sum(1 for s in rows if s["status"] == COMPLETED),
        "units_total": sum(int(s["units_total"]) for s in rows),
        "units_completed": sum(int(s["units_completed"]) for s in rows),
        "lessons_total": sum(int(s["lessons_total"]) for s in rows),
        "lessons_completed": sum(int(s["lessons_completed"]) for s in rows),
        "lessons_mastered": sum(int(s["lessons_mastered"]) for s in rows),
        "unit_checks_sat": sum(int(s["unit_checks_sat"]) for s in rows),
    }


def transcript_body(
    *,
    document_id: str,
    student_ref: str,
    learner_display_name: str,
    grades: Sequence[tuple[GradeFacts, GradeRequirements]],
    current_grade_key: str,
    calendar: Calendar,
    issued_at: float,
    supersedes: str | None,
    report_cards: Sequence[Mapping[str, Any]] = (),
    promotions: Mapping[str, Mapping[str, Any]] | None = None,
    names: GradeNames | None = None,
) -> dict[str, Any]:
    """The cumulative transcript: every grade with any activity (and the current grade), in
    journey order, each with its standing as of issue, its end-of-grade examination results and
    internal promotion (as the examinations module recorded them), and the signed report cards
    (reporting context) cited by id and hash."""
    promoted = promotions or {}
    scheme = names or GradeNames()
    entries: list[dict[str, Any]] = []
    for facts, requirements in sorted(grades, key=lambda g: scheme.rank(g[0].grade_key)):
        times = facts.activity_times(issued_at)
        if not times and facts.grade_key != current_grade_key:
            continue
        standing = grade_standing(facts, requirements, issued_at, scheme)
        cards = sorted(
            (dict(c) for c in report_cards if c.get("grade_key") == facts.grade_key),
            key=lambda c: (str(c.get("academic_year")), float(c.get("signed_at") or 0.0)),
        )
        promotion = promoted.get(facts.grade_key)
        if promotion is not None and float(promotion.get("promoted_at") or 0.0) >= issued_at:
            promotion = None
        entries.append(
            {
                "grade_key": facts.grade_key,
                "grade_label": scheme.label(facts.grade_key),
                "curriculum_pack": facts.pack_id,
                "current": facts.grade_key == current_grade_key,
                "academic_years": (calendar.years_between(min(times), max(times)) if times else []),
                "first_activity_at": _ts(min(times)) if times else None,
                "last_activity_at": _ts(max(times)) if times else None,
                "completion": standing["completion"],
                "subjects": [
                    {k: v for k, v in s.items() if k != "units"} for s in standing["subjects"]
                ],
                "totals": _totals(standing["subjects"]),
                "promotion": (
                    {
                        "promoted_at": _ts(float(promotion["promoted_at"])),
                        "overall_percent": promotion.get("overall_percent"),
                        "accredited": False,
                        "label": promotion_label(facts.grade_key, scheme),
                    }
                    if promotion is not None
                    else None
                ),
                "report_cards": cards,
            }
        )
    return {
        "format": RECORD_FORMAT,
        "derivation": DERIVATION,
        "kind": KIND_TRANSCRIPT,
        "document_id": document_id,
        "student_ref": student_ref,
        "learner_display_name": learner_display_name,
        "issuer": dict(ISSUER),
        "issued_at": round(float(issued_at), 3),
        "supersedes": supersedes,
        "notice": dict(NOT_ACCREDITED),
        "accredited": False,
        "standing_as_of": round(float(issued_at), 3),
        "current_grade_key": current_grade_key,
        "grades": entries,
        "totals": {
            "grades": len(entries),
            "grades_completed": sum(1 for e in entries if e["completion"]["status"] == COMPLETED),
            "lessons_completed": sum(int(e["totals"]["lessons_completed"]) for e in entries),
            "lessons_mastered": sum(int(e["totals"]["lessons_mastered"]) for e in entries),
            "units_completed": sum(int(e["totals"]["units_completed"]) for e in entries),
            "unit_checks_sat": sum(int(e["totals"]["unit_checks_sat"]) for e in entries),
        },
    }
