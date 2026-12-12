"""Grade placement (pure, deterministic): which grade and unit a new learner starts at, per subject.

A short computerised-adaptive test (CAT) per subject, over items tagged with the grade, unit and
objective they come from (published lessons' assessment items in production; synthetic items in
tests). It places a learner of any age, from the pack's first grade to its last, from evidence —
the declared (enrolment) grade is only where the first question is aimed, never the answer.

**No grade assumptions.** Grade keys and their order come from the curriculum pack
(``grade_order``); this module never names a grade. The scale is the position along that order:
grade ``i`` (0-based) covers ``[i, i + 1)``, and a unit ``u`` of ``n`` in it sits at difficulty
``i + (u + 0.5) / n``. A learner's ability ``theta`` is the point on that scale where what they
know ends.

**The model.** Each answer is a logistic response with a guessing floor and a slip ceiling:

    P(correct | theta) = guess + (1 - slip - guess) * 1 / (1 + exp(-a * (theta - b)))

The posterior over ``theta`` is computed on a grid (expected a posteriori), from a normal prior
centred on the declared grade's middle (or the middle of the pack when none is declared) with a
wide standard deviation, so a few answers move it a long way.

**Item choice.** The unused eligible item with the most Fisher information at the current estimate
(ties: the item ref, so the walk is reproducible). In ``early_years`` mode only items that can be
read aloud or shown as a picture and answered by tapping are eligible (never a written test).

**Stopping rules** (per subject, checked in this order):

1. ``max_items`` answered;
2. at least ``min_items`` answered and the posterior SD is at or below ``target_se`` (precision);
3. no eligible item left (``items_exhausted``; ``no_items`` when none existed at all).

**The result** per subject: the placed grade key and unit, the confidence (the posterior mass
inside the placed grade), the estimate and its SD, and *prerequisite gaps* — objectives below the
placement that the learner missed every time they were asked (queued as remediation, never a
reason to place lower on their own).

Early-years and guardian-assisted placement are the same engine with a different item filter and
shorter limits; the guardian's help is recorded by the service, not modelled here.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

PLACEMENT_PREFIX = "gpl_"


class Modality(StrEnum):
    """How an item can be put to a learner."""

    WRITTEN = "written"  # read and/or answered in writing
    ORAL = "oral"  # read aloud and answered by tapping
    PICTURE = "picture"  # shown as a picture and answered by tapping


class PlacementMode(StrEnum):
    STANDARD = "standard"
    EARLY_YEARS = "early_years"  # oral / picture items only, a grown-up beside the child


class StopReason(StrEnum):
    MAX_ITEMS = "max_items"
    PRECISION = "precision"
    ITEMS_EXHAUSTED = "items_exhausted"
    NO_ITEMS = "no_items"


EARLY_YEARS_MODALITIES = frozenset({Modality.ORAL, Modality.PICTURE})


@dataclass(frozen=True)
class PlacementItem:
    """One question the placement may ask, tagged with where it sits in the curriculum."""

    item_ref: str
    subject_key: str
    grade_key: str
    unit_key: str
    objective_code: str
    unit_index: int  # the unit's 0-based position among the subject's units in that grade
    unit_count: int  # how many units the subject has in that grade (>= 1)
    modalities: frozenset[Modality] = frozenset({Modality.WRITTEN})
    guess: float = 0.0  # the chance of a correct answer by guessing (choose: 1 / options)

    def to_dict(self) -> dict[str, object]:
        return {
            "item_ref": self.item_ref,
            "subject_key": self.subject_key,
            "grade_key": self.grade_key,
            "unit_key": self.unit_key,
            "objective_code": self.objective_code,
            "unit_index": self.unit_index,
            "unit_count": self.unit_count,
            "modalities": sorted(m.value for m in self.modalities),
            "guess": self.guess,
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> PlacementItem:
        raw = d.get("modalities")
        mods = raw if isinstance(raw, list) else []
        return cls(
            item_ref=str(d["item_ref"]),
            subject_key=str(d["subject_key"]),
            grade_key=str(d["grade_key"]),
            unit_key=str(d["unit_key"]),
            objective_code=str(d["objective_code"]),
            unit_index=_int(d.get("unit_index")),
            unit_count=max(1, _int(d.get("unit_count"), 1)),
            modalities=frozenset(Modality(str(m)) for m in mods if str(m) in _MODALITY_VALUES),
            guess=_float(d.get("guess")),
        )


_MODALITY_VALUES = frozenset(m.value for m in Modality)


def _int(value: object, default: int = 0) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _float(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    return float(value) if isinstance(value, (int, float)) else default


@dataclass(frozen=True)
class Response:
    """One answered placement question: the item as it was asked, and whether it was right."""

    item: PlacementItem
    correct: bool
    at: float


@dataclass(frozen=True)
class CatConfig:
    max_items: int = 14
    min_items: int = 5
    target_se: float = 0.45  # in grades
    early_years_max_items: int = 8
    early_years_min_items: int = 4
    early_years_target_se: float = 0.6
    prior_sd: float = 3.0  # in grades, around the declared grade (weak: it only aims)
    discrimination: float = 4.0  # logistic slope per grade
    slip: float = 0.08
    min_guess: float = 0.02
    grid_step: float = 0.05
    gap_margin: float = 0.3  # a gap must sit this far (in grades) below the estimate

    def limits(self, mode: PlacementMode) -> tuple[int, int, float]:
        if mode is PlacementMode.EARLY_YEARS:
            return (
                self.early_years_max_items,
                self.early_years_min_items,
                self.early_years_target_se,
            )
        return self.max_items, self.min_items, self.target_se


@dataclass(frozen=True)
class Gap:
    """A prerequisite below the placement the learner missed every time it was asked."""

    grade_key: str
    unit_key: str
    objective_code: str
    misses: int


@dataclass(frozen=True)
class SubjectPlacement:
    subject_key: str
    done: bool
    stop_reason: StopReason | None
    items_used: int
    max_items: int
    next_item: PlacementItem | None
    theta: float  # the posterior mean on the grade scale
    se: float  # the posterior standard deviation (grades)
    grade_key: str | None  # the placed grade (once done; the current estimate before)
    unit_key: str | None  # the placed unit in that grade (None: no unit of it is published)
    confidence: float  # posterior mass inside the placed grade
    gaps: tuple[Gap, ...] = ()
    responses: tuple[Response, ...] = field(default_factory=tuple)

    @property
    def correct(self) -> int:
        return sum(1 for r in self.responses if r.correct)


# --------------------------------------------------------------------------------- the scale


def difficulty(item: PlacementItem, grade_index: Mapping[str, int]) -> float | None:
    """An item's position on the grade scale (None if its grade is not in the pack order)."""
    g = grade_index.get(item.grade_key)
    if g is None:
        return None
    n = max(1, item.unit_count)
    u = min(max(item.unit_index, 0), n - 1)
    return g + (u + 0.5) / n


def p_correct(theta: float, b: float, guess: float, cfg: CatConfig) -> float:
    c = min(max(guess, cfg.min_guess), 0.9)
    top = 1.0 - cfg.slip
    z = cfg.discrimination * (theta - b)
    logistic = 1.0 / (1.0 + math.exp(-z)) if z > -60 else 0.0
    return c + (top - c) * logistic


def _information(theta: float, b: float, guess: float, cfg: CatConfig) -> float:
    c = min(max(guess, cfg.min_guess), 0.9)
    top = 1.0 - cfg.slip
    z = cfg.discrimination * (theta - b)
    logistic = 1.0 / (1.0 + math.exp(-z)) if z > -60 else 0.0
    p = c + (top - c) * logistic
    dp = (top - c) * cfg.discrimination * logistic * (1.0 - logistic)
    denom = p * (1.0 - p)
    return dp * dp / denom if denom > 0 else 0.0


def _grid(levels: int, cfg: CatConfig) -> list[float]:
    steps = max(1, round(levels / cfg.grid_step))
    return [levels * i / steps for i in range(steps + 1)]


def _posterior(
    grid: Sequence[float],
    center: float,
    sd: float,
    responses: Iterable[tuple[float, float, bool]],
    cfg: CatConfig,
) -> list[float]:
    logp = [-0.5 * ((t - center) / sd) ** 2 for t in grid]
    for b, guess, correct in responses:
        for i, t in enumerate(grid):
            p = p_correct(t, b, guess, cfg)
            logp[i] += math.log(p if correct else 1.0 - p)
    top = max(logp)
    weights = [math.exp(v - top) for v in logp]
    total = sum(weights)
    return [w / total for w in weights]


def _moments(grid: Sequence[float], post: Sequence[float]) -> tuple[float, float]:
    mean = sum(t * w for t, w in zip(grid, post, strict=True))
    var = sum((t - mean) ** 2 * w for t, w in zip(grid, post, strict=True))
    return mean, math.sqrt(max(var, 0.0))


def eligible(item: PlacementItem, mode: PlacementMode) -> bool:
    """Whether the item may be asked in this mode (early years: never a written-only item)."""
    if mode is PlacementMode.EARLY_YEARS:
        return bool(item.modalities & EARLY_YEARS_MODALITIES)
    return True


def start_point(grade_order: Sequence[str], declared_grade: str | None) -> tuple[float, float]:
    """The prior's centre and SD: the declared grade's middle, else the middle of the pack."""
    levels = len(grade_order)
    if declared_grade is not None and declared_grade in grade_order:
        return grade_order.index(declared_grade) + 0.5, -1.0  # -1: use the configured SD
    return levels / 2.0, max(1.0, levels / 2.0)


# ------------------------------------------------------------------------------- the fold


def place_subject(
    subject_key: str,
    grade_order: Sequence[str],
    pool: Sequence[PlacementItem],
    responses: Sequence[Response],
    *,
    mode: PlacementMode = PlacementMode.STANDARD,
    declared_grade: str | None = None,
    config: CatConfig | None = None,
) -> SubjectPlacement:
    """Fold one subject's responses into an estimate, and choose the next item (or stop).

    ``pool`` is every item the placement could ask in this subject now (other subjects' items and
    items of grades outside ``grade_order`` are ignored). ``responses`` keep the item as it was
    asked, so an answer stays valid even if its lesson is unpublished later.
    """
    cfg = config or CatConfig()
    max_items, min_items, target_se = cfg.limits(mode)
    order = tuple(dict.fromkeys(grade_order))
    index = {g: i for i, g in enumerate(order)}
    levels = len(order)
    mine = [r for r in responses if r.item.subject_key == subject_key]
    scored = [
        (b, r.item.guess, r.correct) for r in mine if (b := difficulty(r.item, index)) is not None
    ]
    center, sd = start_point(order, declared_grade)
    sd = cfg.prior_sd if sd < 0 else sd
    grid = _grid(max(levels, 1), cfg)
    post = _posterior(grid, center, sd, scored, cfg)
    theta, se = _moments(grid, post)

    asked = {r.item.item_ref for r in mine}
    candidates = sorted(
        (
            (i, b)
            for i in pool
            if i.subject_key == subject_key
            and i.item_ref not in asked
            and eligible(i, mode)
            and (b := difficulty(i, index)) is not None
        ),
        key=lambda pair: pair[0].item_ref,
    )
    n = len(mine)
    stop: StopReason | None = None
    if levels == 0 or (n == 0 and not candidates):
        stop = StopReason.NO_ITEMS
    elif n >= max_items:
        stop = StopReason.MAX_ITEMS
    elif n >= min_items and se <= target_se:
        stop = StopReason.PRECISION
    elif not candidates:
        stop = StopReason.ITEMS_EXHAUSTED

    nxt: PlacementItem | None = None
    if stop is None:
        nxt = min(
            candidates,
            key=lambda pair: (-_information(theta, pair[1], pair[0].guess, cfg), pair[0].item_ref),
        )[0]

    grade_key: str | None = None
    unit_key: str | None = None
    confidence = 0.0
    gaps: tuple[Gap, ...] = ()
    if levels and n:
        g = min(levels - 1, max(0, math.floor(theta)))
        grade_key = order[g]
        top = g == levels - 1
        confidence = sum(
            w for t, w in zip(grid, post, strict=True) if g <= t and (t < g + 1 or top)
        )
        unit_key = _unit_at(subject_key, grade_key, theta - g, pool, mine)
        gaps = _gaps(mine, index, theta, cfg)
    return SubjectPlacement(
        subject_key=subject_key,
        done=stop is not None,
        stop_reason=stop,
        items_used=n,
        max_items=max_items,
        next_item=nxt,
        theta=round(theta, 4),
        se=round(se, 4),
        grade_key=grade_key,
        unit_key=unit_key,
        confidence=round(min(1.0, confidence), 4),
        gaps=gaps,
        responses=tuple(mine),
    )


def _unit_at(
    subject_key: str,
    grade_key: str,
    fraction: float,
    pool: Sequence[PlacementItem],
    responses: Sequence[Response],
) -> str | None:
    """The unit of ``grade_key`` at ``fraction`` of the way through the grade (pool + asked)."""
    units: dict[int, str] = {}
    count = 0
    for item in (*pool, *(r.item for r in responses)):
        if item.subject_key == subject_key and item.grade_key == grade_key:
            units.setdefault(item.unit_index, item.unit_key)
            count = max(count, item.unit_count)
    if not units:
        return None
    target = min(count - 1, max(0, math.floor(fraction * count)))
    # The published unit at the target position, else the nearest earlier one, else the first.
    earlier = [u for u in units if u <= target]
    return units[max(earlier)] if earlier else units[min(units)]


def _gaps(
    responses: Sequence[Response], index: Mapping[str, int], theta: float, cfg: CatConfig
) -> tuple[Gap, ...]:
    by_objective: dict[str, list[Response]] = {}
    for r in responses:
        by_objective.setdefault(r.item.objective_code, []).append(r)
    out: list[tuple[float, Gap]] = []
    for code, rs in by_objective.items():
        if any(r.correct for r in rs):
            continue
        b = difficulty(rs[0].item, index)
        if b is None or b > theta - cfg.gap_margin:
            continue
        out.append((b, Gap(rs[0].item.grade_key, rs[0].item.unit_key, code, len(rs))))
    out.sort(key=lambda pair: (pair[0], pair[1].objective_code))
    return tuple(g for _, g in out)


# ------------------------------------------------------------------------ several subjects


@dataclass(frozen=True)
class Placement:
    """Every subject's placement, and the next question (the first unfinished subject's)."""

    subjects: tuple[SubjectPlacement, ...]

    @property
    def done(self) -> bool:
        return all(s.done for s in self.subjects)

    @property
    def current(self) -> SubjectPlacement | None:
        return next((s for s in self.subjects if not s.done), None)

    @property
    def next_item(self) -> PlacementItem | None:
        cur = self.current
        return cur.next_item if cur is not None else None

    def subject(self, key: str) -> SubjectPlacement | None:
        return next((s for s in self.subjects if s.subject_key == key), None)


def place(
    subjects: Sequence[str],
    grade_order: Sequence[str],
    pool: Sequence[PlacementItem],
    responses: Sequence[Response],
    *,
    mode: PlacementMode = PlacementMode.STANDARD,
    declared_grade: str | None = None,
    config: CatConfig | None = None,
) -> Placement:
    """Place every subject, in the given order (one subject is finished before the next)."""
    return Placement(
        tuple(
            place_subject(
                s,
                grade_order,
                pool,
                responses,
                mode=mode,
                declared_grade=declared_grade,
                config=config,
            )
            for s in dict.fromkeys(subjects)
        )
    )


def subjects_in(pool: Iterable[PlacementItem], mode: PlacementMode) -> tuple[str, ...]:
    """The subjects with at least one item askable in ``mode``, in first-seen order."""
    return tuple(dict.fromkeys(i.subject_key for i in pool if eligible(i, mode)))


# ------------------------------------------------------------------------------ the record


class RecordStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


ANSWERED_BY: tuple[str, ...] = ("learner", "guardian")


@dataclass(frozen=True)
class RecordedResponse:
    """A stored answer: the item as asked, the server-side outcome and who answered."""

    item: PlacementItem
    correct: bool
    at: float
    by: str = "learner"  # "learner" | "guardian" (a grown-up answering for a young child)
    response_time_ms: int = 0

    def response(self) -> Response:
        return Response(self.item, self.correct, self.at)

    def to_dict(self) -> dict[str, object]:
        return {
            **self.item.to_dict(),
            "correct": self.correct,
            "at": self.at,
            "by": self.by,
            "response_time_ms": self.response_time_ms,
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> RecordedResponse:
        by = str(d.get("by") or "learner")
        return cls(
            item=PlacementItem.from_dict(d),
            correct=d.get("correct") is True,
            at=_float(d.get("at")),
            by=by if by in ANSWERED_BY else "learner",
            response_time_ms=max(0, _int(d.get("response_time_ms"))),
        )


@dataclass
class PlacementRecord:
    """One grade placement of a learner (a C2 learning record)."""

    placement_id: str
    student_ref: str
    pack_id: str
    mode: PlacementMode
    assisted: bool
    declared_grade_key: str | None
    subjects: tuple[str, ...]
    started_at: float
    responses: list[RecordedResponse] = field(default_factory=list)
    status: RecordStatus = RecordStatus.IN_PROGRESS
    completed_at: float | None = None
    results: list[dict[str, object]] | None = None
    path_seed: list[dict[str, object]] | None = None
    lock_version: int = 0

    def asked(self, item_ref: str) -> bool:
        return any(r.item.item_ref == item_ref for r in self.responses)

    def fold(
        self,
        grade_order: Sequence[str],
        pool: Sequence[PlacementItem],
        config: CatConfig | None = None,
    ) -> Placement:
        return place(
            self.subjects,
            grade_order,
            pool,
            [r.response() for r in self.responses],
            mode=self.mode,
            declared_grade=self.declared_grade_key,
            config=config,
        )


def result_dict(s: SubjectPlacement) -> dict[str, object]:
    """A subject's placement as stored and served (no item content, no answer key)."""
    return {
        "subject_key": s.subject_key,
        "done": s.done,
        "stop_reason": s.stop_reason.value if s.stop_reason else None,
        "items_used": s.items_used,
        "max_items": s.max_items,
        "correct": s.correct,
        "grade_key": s.grade_key,
        "unit_key": s.unit_key,
        "confidence": s.confidence,
        "estimate": s.theta,
        "standard_error": s.se,
        "gaps": [
            {
                "grade_key": g.grade_key,
                "unit_key": g.unit_key,
                "objective_code": g.objective_code,
                "misses": g.misses,
            }
            for g in s.gaps
        ],
    }
