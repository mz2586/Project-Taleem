"""End-of-grade examinations (pure) — docs/05-education/EXAMINATION_CONTRACT.md.

The internal, **non-accredited** promotion gate of an AI-led school. One examination per grade and
subject, built from the published lessons' auto-scored assessment items; a learner sits it at home
with no invigilator and no teacher.

- **Blueprint** (``build_blueprint``): which objectives the paper covers (every objective with an
  auto-scored item, at least once), how many items, the difficulty mix (by the lessons' authored
  difficulty band), the time limit, the pass rules (per subject and overall), the resume window and
  the retake cool-down. Objectives with no auto-scored item are listed as ``uncovered`` — never
  silently treated as examined.
- **Paper** (``assemble_paper``): a frozen draw for one sitting — item refs pinned to the lesson
  version they were drawn from (answer keys stay on the server), items never seen on an earlier
  examination preferred so a retake draws a different paper where the bank allows, and the item
  order shuffled per sitting (a hash of the sitting id: reproducible, different per sitting).
- **Sitting** (``ExamSitting``): one at a time per subject, resumable within its window, every item
  answered once, scored deterministically (``progression.score``) with a per-objective breakdown.
  No answer feedback while it is open; answers are revealed only after it is submitted.
- **Timing** is recorded, not policed: the time limit is a guide for a child at home, the result
  says how long the sitting took (active time, idle gaps capped) and whether that was over the
  limit. Nothing is failed for time.
- **Retakes** (``exam_retake``): after a result below the pass mark, a retake opens after a
  cool-down (the retake date). A passed examination is not sat again. An unfinished sitting that
  ran out is ``incomplete`` (never failed) and may be started again at once.
- **Promotion** (``promotion_decision``): every examinable subject of the grade passed, and the
  overall score (over those passed sittings) at or above the overall pass mark.

No I/O; deterministic.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .curriculum_view import ItemView
from .progression import (
    CheckResult,
    GradePath,
    PaperItem,
    PathLesson,
    PathSubject,
    ProgressionError,
    SittingAnswer,
    SittingStatus,
    auto_scored,
    score,
)

# --------------------------------------------------------------------------------- constants

EXAM_PREFIX = "exs_"
PROMOTION_PREFIX = "gpr_"
EXAM_LABEL = "Taleem end-of-grade examination"
EXAM_NOTICE = (
    "An internal Taleem examination, taken at home without an invigilator. It decides promotion "
    "inside Taleem only. It is not an accredited qualification, not a board examination and not "
    "a certificate."
)
EXAM_LABEL_LOCALIZED: dict[str, str] = {
    "en": "Taleem end-of-grade examination — internal, not an accredited qualification",
    "ur": "تعلیم کا سالانہ امتحان — اندرونی، یہ تسلیم شدہ سند نہیں ہے",
}
ONLINE_ONLY_NOTICE = (
    "Examinations are online only: questions are chosen and marked on Taleem's server, so a "
    "sitting cannot be taken offline."
)

INTRO, DEVELOPING, SECURE = "intro", "developing", "secure"
DIFFICULTIES: tuple[str, ...] = (INTRO, DEVELOPING, SECURE)
_SOURCE_RANK = {"summative": 0, "formative": 1, "practice": 2}
IDLE_CAP_S = 10 * 60.0  # a gap longer than this between answers counts as 10 minutes of work


class ExamKind(StrEnum):
    END_OF_GRADE = "end_of_grade"


EXAM_KINDS: tuple[str, ...] = tuple(k.value for k in ExamKind)


class ExaminationError(ProgressionError):
    """An examination rule refused the request; ``code`` is the stable API error code."""


@dataclass(frozen=True)
class ExamSettings:
    """Examination rules. ``subject_pass_percent`` overrides the subject pass mark per subject."""

    min_items: int = 20
    max_items: int = 40
    max_per_objective: int = 3
    pass_percent: int = 60
    overall_pass_percent: int = 60
    seconds_per_item: int = 90
    window_s: float = 48 * 3600.0  # resumable for 48 hours after it starts
    retake_wait_s: float = 7 * 86400.0  # a retake opens 7 days after a result below the mark
    difficulty_mix: tuple[tuple[str, int], ...] = ((INTRO, 30), (DEVELOPING, 40), (SECURE, 30))
    subject_pass_percent: tuple[tuple[str, int], ...] = ()

    def pass_for(self, subject_key: str) -> int:
        return dict(self.subject_pass_percent).get(subject_key, self.pass_percent)


def band_of(difficulty: str) -> str:
    """A lesson's difficulty band; an unknown or unrated lesson counts as ``intro``."""
    return difficulty if difficulty in DIFFICULTIES else INTRO


# ------------------------------------------------------------------------------ blueprint


@dataclass(frozen=True)
class PoolItem:
    """One item the examination may draw (server side: the view holds the key)."""

    item: ItemView
    lesson: PathLesson
    source: str  # summative | formative | practice

    @property
    def item_ref(self) -> str:
        return self.item.item_ref


@dataclass(frozen=True)
class BlueprintObjective:
    objective_code: str
    lesson_id: str
    lesson_version: int | None
    title: dict[str, str]
    difficulty: str
    pool: tuple[PoolItem, ...]
    items: int  # how many of the paper's items test this objective

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective_code": self.objective_code,
            "lesson_id": self.lesson_id,
            "lesson_version": self.lesson_version,
            "title": dict(self.title),
            "difficulty": self.difficulty,
            "items": self.items,
            "pool_size": len(self.pool),
        }


@dataclass(frozen=True)
class ExamBlueprint:
    pack_id: str
    grade_key: str
    subject_key: str
    subject_title: dict[str, str]
    kind: ExamKind
    objectives: tuple[BlueprintObjective, ...]
    uncovered: tuple[str, ...]
    pass_percent: int
    overall_pass_percent: int
    time_limit_s: int
    window_s: float
    retake_wait_s: float
    difficulty_targets: tuple[tuple[str, int], ...]

    @property
    def item_count(self) -> int:
        return sum(o.items for o in self.objectives)

    @property
    def available(self) -> bool:
        return self.item_count > 0

    def difficulty_counts(self) -> dict[str, int]:
        out = dict.fromkeys(DIFFICULTIES, 0)
        for o in self.objectives:
            out[o.difficulty] += o.items
        return out

    def to_dict(self) -> dict[str, Any]:
        """The public blueprint: coverage, counts and rules (no item refs, no keys)."""
        return {
            "kind": self.kind.value,
            "grade_key": self.grade_key,
            "subject_key": self.subject_key,
            "subject_title": dict(self.subject_title),
            "item_count": self.item_count,
            "time_limit_s": self.time_limit_s,
            "pass_mark": self.pass_percent,
            "overall_pass_mark": self.overall_pass_percent,
            "window_s": self.window_s,
            "retake_wait_s": self.retake_wait_s,
            "difficulty_mix": {
                "target": dict(self.difficulty_targets),
                "planned": self.difficulty_counts(),
            },
            "objectives": [o.to_dict() for o in self.objectives],
            "uncovered_objectives": list(self.uncovered),
        }


def subject_pool(subject: PathSubject) -> dict[str, list[PoolItem]]:
    """Every auto-scored item of the subject's lessons, once per ref, grouped by objective in path
    order: assessment items first (summative, then formative), then practice items."""
    seen: set[str] = set()
    out: dict[str, list[PoolItem]] = {}
    for unit in subject.units:
        for lesson in unit.lessons:
            for code in lesson.objective_codes:
                out.setdefault(code, [])
            view = lesson.view
            for source, items in (
                ("summative", view.assessment_summative),
                ("formative", view.assessment_formative),
                ("practice", view.practice_items),
            ):
                for item in items:
                    if item.item_ref in seen or not auto_scored(item):
                        continue
                    seen.add(item.item_ref)
                    out.setdefault(item.objective_code, []).append(PoolItem(item, lesson, source))
    return out


def _largest_remainder(total: int, weights: Sequence[tuple[str, int]]) -> dict[str, int]:
    weight_sum = sum(max(w, 0) for _, w in weights)
    if total <= 0 or weight_sum <= 0:
        return {k: 0 for k, _ in weights}
    raw = [(k, total * max(w, 0) / weight_sum) for k, w in weights]
    counts = {k: int(v) for k, v in raw}
    left = total - sum(counts.values())
    for k, _ in sorted(raw, key=lambda kv: -(kv[1] - int(kv[1])))[:left]:
        counts[k] += 1
    return counts


def build_blueprint(
    path: GradePath, subject_key: str, settings: ExamSettings | None = None
) -> ExamBlueprint | None:
    """The examination blueprint of one subject of the grade (None: no such subject).

    Coverage first: every objective with an auto-scored item gets one item. The remaining items
    (up to ``min_items``, more when the grade has more objectives than that, never more than the
    bank holds or ``max_per_objective`` per objective) go to the difficulty band furthest below its
    target share, then to the objective with the fewest items in that band (path order on a tie).
    """
    s = settings or ExamSettings()
    subject = next((x for x in path.subjects if x.key == subject_key), None)
    if subject is None:
        return None
    pools = subject_pool(subject)
    lessons: dict[str, PathLesson] = {}
    for unit in subject.units:
        for lesson in unit.lessons:
            for code in lesson.objective_codes:
                lessons.setdefault(code, lesson)
    covered = [c for c, pool in pools.items() if pool]
    uncovered = tuple(c for c, pool in pools.items() if not pool)
    cap = {c: min(len(pools[c]), max(s.max_per_objective, 1)) for c in covered}
    target = max(len(covered), min(max(s.min_items, 0), max(s.max_items, len(covered))))
    count = min(target, sum(cap.values()))
    difficulty = {
        c: band_of(
            lessons[c].view.difficulty if c in lessons else pools[c][0].lesson.view.difficulty
        )
        for c in covered
    }
    band_targets = _largest_remainder(count, s.difficulty_mix)
    alloc = dict.fromkeys(covered, 1)
    while sum(alloc.values()) < count:
        open_ = [c for c in covered if alloc[c] < cap[c]]
        if not open_:
            break
        have = {b: sum(alloc[c] for c in covered if difficulty[c] == b) for b in DIFFICULTIES}
        bands = [b for b in DIFFICULTIES if any(difficulty[c] == b for c in open_)]
        band = max(bands, key=lambda b: (band_targets.get(b, 0) - have[b], -DIFFICULTIES.index(b)))
        choice = min(
            (c for c in open_ if difficulty[c] == band),
            key=lambda c: (alloc[c], covered.index(c)),
        )
        alloc[choice] += 1
    objectives = tuple(
        BlueprintObjective(
            objective_code=c,
            lesson_id=(lessons[c] if c in lessons else pools[c][0].lesson).lesson_id,
            lesson_version=(lessons[c] if c in lessons else pools[c][0].lesson).version,
            title=dict((lessons[c] if c in lessons else pools[c][0].lesson).title),
            difficulty=difficulty[c],
            pool=tuple(pools[c]),
            items=alloc[c],
        )
        for c in covered
    )
    items = sum(o.items for o in objectives)
    return ExamBlueprint(
        pack_id=path.pack_id,
        grade_key=path.grade_key,
        subject_key=subject.key,
        subject_title=dict(subject.title),
        kind=ExamKind.END_OF_GRADE,
        objectives=objectives,
        uncovered=uncovered,
        pass_percent=s.pass_for(subject.key),
        overall_pass_percent=s.overall_pass_percent,
        time_limit_s=items * max(s.seconds_per_item, 1),
        window_s=s.window_s,
        retake_wait_s=s.retake_wait_s,
        difficulty_targets=tuple(
            sorted(
                band_targets.items(),
                key=lambda kv: DIFFICULTIES.index(kv[0]) if kv[0] in DIFFICULTIES else 99,
            )
        ),
    )


# ---------------------------------------------------------------------------------- paper


@dataclass(frozen=True)
class ExamPaperItem(PaperItem):
    """One item of a sitting's frozen paper: references only (never the key). ``lesson_version``
    pins the published version the item was drawn from; it is scored and reviewed at that
    version."""

    difficulty: str = INTRO
    source: str = "summative"

    def to_dict(self) -> dict[str, Any]:
        return {**super().to_dict(), "difficulty": self.difficulty, "source": self.source}

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> ExamPaperItem:
        base = PaperItem.from_dict(d)
        return cls(
            item_ref=base.item_ref,
            objective_code=base.objective_code,
            lesson_id=base.lesson_id,
            lesson_version=base.lesson_version,
            difficulty=band_of(str(d.get("difficulty") or "")),
            source=str(d.get("source") or "summative"),
        )


def _h(seed: str, salt: str, ref: str) -> str:
    return hashlib.sha256(f"{seed}\x1f{salt}\x1f{ref}".encode()).hexdigest()


def assemble_paper(
    blueprint: ExamBlueprint,
    *,
    seed: str,
    seen_on_exam: set[str] | frozenset[str] = frozenset(),
    seen: set[str] | frozenset[str] = frozenset(),
) -> tuple[ExamPaperItem, ...]:
    """Draw the paper of one sitting from the blueprint (pure, reproducible for a seed).

    Within each objective an item is preferred when it was never on an earlier examination paper
    (``seen_on_exam``), then by source (summative, formative, practice), then when the learner
    has never answered it (``seen``), then by a hash of the seed. The drawn items are then
    shuffled into a per-sitting order (another hash of the seed)."""
    drawn: list[ExamPaperItem] = []
    for objective in blueprint.objectives:
        ranked = sorted(
            objective.pool,
            key=lambda p: (
                p.item_ref in seen_on_exam,
                _SOURCE_RANK.get(p.source, 9),
                p.item_ref in seen,
                _h(seed, "draw", p.item_ref),
            ),
        )
        for p in ranked[: objective.items]:
            drawn.append(
                ExamPaperItem(
                    item_ref=p.item_ref,
                    objective_code=objective.objective_code,
                    lesson_id=p.lesson.lesson_id,
                    lesson_version=p.lesson.version,
                    difficulty=objective.difficulty,
                    source=p.source,
                )
            )
    return tuple(sorted(drawn, key=lambda p: _h(seed, "order", p.item_ref)))


# ---------------------------------------------------------------------------------- timing


def active_seconds(
    started_at: float,
    stamps: Iterable[float],
    ended_at: float | None,
    *,
    idle_cap: float = IDLE_CAP_S,
) -> float:
    """Working time of a sitting: the gaps between its start, each answer and its end, each gap
    capped at ``idle_cap`` (a child who left for lunch is not timed for lunch)."""
    points = [started_at, *sorted(t for t in stamps if t >= started_at)]
    if ended_at is not None and ended_at >= points[-1]:
        points.append(ended_at)
    return round(sum(min(b - a, idle_cap) for a, b in zip(points, points[1:], strict=False)), 1)


# --------------------------------------------------------------------------------- sitting


@dataclass
class ExamSitting:
    """One attempt at a subject's end-of-grade examination (C2 learning record)."""

    sitting_id: str
    student_ref: str
    pack_id: str
    grade_key: str
    subject_key: str
    subject_title: dict[str, str]
    kind: ExamKind
    items: tuple[ExamPaperItem, ...]
    pass_percent: int
    time_limit_s: int
    started_at: float
    expires_at: float
    blueprint: dict[str, Any] = field(default_factory=dict)  # the public blueprint, frozen
    status: SittingStatus = SittingStatus.IN_PROGRESS
    answers: dict[str, SittingAnswer] = field(default_factory=dict)
    finished_at: float | None = None
    result: CheckResult | None = None
    lock_version: int = 0

    @property
    def scored(self) -> bool:
        return self.status in (SittingStatus.PASSED, SittingStatus.FAILED)

    @property
    def passed(self) -> bool:
        return self.status is SittingStatus.PASSED

    def effective_status(self, now: float) -> SittingStatus:
        if self.status is SittingStatus.IN_PROGRESS and now >= self.expires_at:
            return SittingStatus.INCOMPLETE
        return self.status

    def expire_if_due(self, now: float) -> bool:
        if self.effective_status(now) is not self.status:
            self.status = SittingStatus.INCOMPLETE
            return True
        return False

    def item(self, item_ref: str) -> ExamPaperItem | None:
        return next((p for p in self.items if p.item_ref == item_ref), None)

    def next_item(self) -> ExamPaperItem | None:
        return next((p for p in self.items if p.item_ref not in self.answers), None)

    @property
    def unanswered(self) -> int:
        return sum(1 for p in self.items if p.item_ref not in self.answers)

    def require_open(self, now: float) -> None:
        self.expire_if_due(now)
        if self.status is SittingStatus.INCOMPLETE:
            raise ExaminationError(
                "EXAM_EXPIRED", "this examination's window closed before it was submitted"
            )
        if self.status is not SittingStatus.IN_PROGRESS:
            raise ExaminationError("EXAM_SUBMITTED", "this examination is already submitted")

    def record(self, answer: SittingAnswer) -> None:
        if answer.item_ref in self.answers:
            raise ExaminationError("ALREADY_ANSWERED", "this item is already answered")
        if self.item(answer.item_ref) is None:
            raise ExaminationError("ITEM_NOT_IN_EXAM", "this item is not on this examination")
        self.answers[answer.item_ref] = answer

    def submit(self, now: float, objective_order: Sequence[str] = ()) -> CheckResult:
        self.require_open(now)
        if self.unanswered:
            raise ExaminationError(
                "EXAM_UNANSWERED",
                f"{self.unanswered} item(s) are not answered yet",
                unanswered=self.unanswered,
            )
        result = score(
            self.items,
            self.answers,
            pass_percent=self.pass_percent,
            objective_order=objective_order,
        )
        self.result = result
        self.finished_at = now
        self.status = SittingStatus.PASSED if result.passed else SittingStatus.FAILED
        return result

    def time_used_s(self, now: float | None = None) -> float:
        end = self.finished_at if self.finished_at is not None else now
        return active_seconds(self.started_at, (a.answered_at for a in self.answers.values()), end)

    def timing(self, now: float | None = None) -> dict[str, Any]:
        used = self.time_used_s(now)
        return {
            "time_limit_s": self.time_limit_s,
            "time_used_s": used,
            "elapsed_s": round(
                (self.finished_at if self.finished_at is not None else (now or self.started_at))
                - self.started_at,
                1,
            ),
            "over_time": used > self.time_limit_s,
        }


# --------------------------------------------------------------------------------- retakes


@dataclass(frozen=True)
class ExamRetake:
    allowed: bool
    reason: str  # first | after_incomplete | waited | in_progress | passed | cooling_down
    allowed_after: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"allowed": self.allowed, "reason": self.reason, "allowed_after": self.allowed_after}


def exam_retake(sittings: Sequence[ExamSitting], now: float, wait_s: float) -> ExamRetake:
    """May the learner start a sitting of this subject's examination now? One at a time; never
    after a pass; after a result below the pass mark, once the cool-down has passed."""
    if any(s.effective_status(now) is SittingStatus.IN_PROGRESS for s in sittings):
        return ExamRetake(False, "in_progress")
    if any(s.passed for s in sittings):
        return ExamRetake(False, "passed")
    failed = sorted((s for s in sittings if s.scored), key=lambda s: s.finished_at or 0.0)
    if not failed:
        return ExamRetake(True, "after_incomplete" if sittings else "first")
    last = failed[-1]
    opens = (last.finished_at or last.started_at) + wait_s
    if now >= opens:
        return ExamRetake(True, "waited")
    return ExamRetake(False, "cooling_down", allowed_after=opens)


# ------------------------------------------------------------------------------- promotion


@dataclass(frozen=True)
class SubjectStanding:
    subject_key: str
    subject_title: dict[str, str]
    sitting_id: str | None
    passed: bool
    correct: int
    total: int
    score_percent: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject_key": self.subject_key,
            "subject_title": dict(self.subject_title),
            "sitting_id": self.sitting_id,
            "passed": self.passed,
            "score_percent": self.score_percent,
        }


@dataclass(frozen=True)
class PromotionDecision:
    promoted: bool
    reason: str  # promoted | subjects_pending | below_overall | no_examinable_subject
    standings: tuple[SubjectStanding, ...]
    unexamined: tuple[str, ...]
    overall_percent: float | None
    overall_pass_percent: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "promoted": self.promoted,
            "reason": self.reason,
            "subjects": [s.to_dict() for s in self.standings],
            "unexamined_subjects": list(self.unexamined),
            "overall_percent": self.overall_percent,
            "overall_pass_mark": self.overall_pass_percent,
        }


def promotion_decision(
    blueprints: Sequence[ExamBlueprint], sittings: Sequence[ExamSitting], overall_pass_percent: int
) -> PromotionDecision:
    """Promotion inside Taleem: every examinable subject passed, and the overall score over
    those passed sittings at or above the overall pass mark (an integer comparison). A subject
    with no auto-scored item cannot be examined; it is listed, not counted."""
    examinable = [b for b in blueprints if b.available]
    unexamined = tuple(b.subject_key for b in blueprints if not b.available)
    standings: list[SubjectStanding] = []
    for b in examinable:
        passed = sorted(
            (s for s in sittings if s.subject_key == b.subject_key and s.passed and s.result),
            key=lambda s: s.finished_at or 0.0,
        )
        best = passed[0] if passed else None
        r = best.result if best is not None else None
        standings.append(
            SubjectStanding(
                subject_key=b.subject_key,
                subject_title=dict(b.subject_title),
                sitting_id=best.sitting_id if best is not None else None,
                passed=best is not None,
                correct=r.correct if r else 0,
                total=r.total if r else 0,
                score_percent=r.score_percent if r else None,
            )
        )
    if not examinable:
        return PromotionDecision(
            False, "no_examinable_subject", (), unexamined, None, overall_pass_percent
        )
    if not all(s.passed for s in standings):
        return PromotionDecision(
            False, "subjects_pending", tuple(standings), unexamined, None, overall_pass_percent
        )
    correct = sum(s.correct for s in standings)
    total = sum(s.total for s in standings)
    overall = round(100.0 * correct / total, 1) if total else 0.0
    promoted = total > 0 and correct * 100 >= overall_pass_percent * total
    return PromotionDecision(
        promoted,
        "promoted" if promoted else "below_overall",
        tuple(standings),
        unexamined,
        overall,
        overall_pass_percent,
    )


@dataclass(frozen=True)
class GradePromotion:
    """A promotion event in the academic record: internal to Taleem, never accredited."""

    promotion_id: str
    student_ref: str
    pack_id: str
    grade_key: str
    promoted_at: float
    overall_percent: float
    subjects: tuple[dict[str, Any], ...]
    unexamined: tuple[str, ...] = ()

    def to_dict(self, grade_label: Mapping[str, str] | None = None) -> dict[str, Any]:
        g = dict(grade_label or {"en": self.grade_key, "ur": self.grade_key})
        return {
            "promotion_id": self.promotion_id,
            "grade_key": self.grade_key,
            "promoted_at": self.promoted_at,
            "overall_percent": self.overall_percent,
            "subjects": [dict(s) for s in self.subjects],
            "unexamined_subjects": list(self.unexamined),
            "accredited": False,
            "label": {
                "en": f"Promoted from {g.get('en', self.grade_key)} inside Taleem — internal, "
                "not an accredited qualification",
                "ur": f"{g.get('ur', self.grade_key)} سے تعلیم کے اندر ترقی — اندرونی، یہ تسلیم "
                "شدہ سند نہیں ہے",
            },
        }


# ---------------------------------------------------------------------------------- review


def correct_answer(item: ItemView) -> dict[str, Any]:
    """The right answer in display form — revealed only after the sitting is submitted."""
    kind = item.kind
    if kind == "choose":
        i = item.correct_option
        return {"option": i, "text": item.options[i] if 0 <= i < len(item.options) else ""}
    if kind == "fill":
        return {"text": item.accepted_answers[0] if item.accepted_answers else ""}
    if kind == "order":
        return {
            "order": list(item.correct_order),
            "texts": [item.options[i] for i in item.correct_order if 0 <= i < len(item.options)],
        }
    return {"pairs": [list(p) for p in sorted(item.correct_pairs)]}
