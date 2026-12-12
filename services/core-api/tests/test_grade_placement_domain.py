"""Grade placement engine (domain/grade_placement.py) and path seeding (domain/placement_path.py).

SIMULATION — every learner here is synthetic: a true position on the pack's grade scale, answering
an item right with probability ``1 - SLIP`` when the item sits below that position and ``GUESS``
otherwise. These tests say the adaptive walk and stopping rules recover a *known* level under that
answer model; they say nothing about real children or real items.

Covers: convergence at several true levels (KG-like start, middle, top of the pack), independence
from grade names (keys and order come only from the pack), the declared grade aiming the first
question but not deciding the result, each stopping rule, early-years mode (oral / picture items
only, shorter), prerequisite gaps, determinism, record round-trips and path seeding.
"""

from __future__ import annotations

import random
from collections.abc import Sequence

import pytest

from taleem_core.contexts.learning.domain import grade_placement as gp
from taleem_core.contexts.learning.domain.curriculum_view import ItemView, LessonView
from taleem_core.contexts.learning.domain.placement_path import seed_path, seed_subject
from taleem_core.contexts.learning.domain.progression import (
    GradePath,
    PathLesson,
    PathSubject,
    PathUnit,
)

SLIP = 0.08
GUESS = 0.25
PK_LIKE = ("KG", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G11", "G12")
ORAL_WRITTEN = frozenset({gp.Modality.WRITTEN, gp.Modality.ORAL})
WRITTEN = frozenset({gp.Modality.WRITTEN})


def _rng(seed: int) -> random.Random:
    return random.Random(seed)  # noqa: S311 (synthetic simulation, not cryptographic)


def make_pool(
    order: Sequence[str],
    *,
    subject: str = "math",
    units: int = 4,
    objectives: int = 2,
    per: int = 3,
    modalities: frozenset[gp.Modality] = ORAL_WRITTEN,
) -> list[gp.PlacementItem]:
    return [
        gp.PlacementItem(
            item_ref=f"{subject}-{g}-u{u}-o{o}-q{k}",
            subject_key=subject,
            grade_key=g,
            unit_key=f"{subject}.u{u}",
            objective_code=f"{subject.upper()}-{g}-U{u}-O{o}",
            unit_index=u,
            unit_count=units,
            modalities=modalities,
            guess=GUESS,
        )
        for g in order
        for u in range(units)
        for o in range(objectives)
        for k in range(per)
    ]


def simulate(
    true_level: float,
    order: Sequence[str],
    pool: Sequence[gp.PlacementItem],
    rng: random.Random,
    *,
    mode: gp.PlacementMode = gp.PlacementMode.STANDARD,
    declared: str | None = None,
    subject: str = "math",
) -> gp.SubjectPlacement:
    index = {g: i for i, g in enumerate(order)}
    responses: list[gp.Response] = []
    while True:
        result = gp.place_subject(
            subject, order, pool, responses, mode=mode, declared_grade=declared
        )
        if result.done:
            return result
        item = result.next_item
        assert item is not None
        b = gp.difficulty(item, index)
        assert b is not None
        p = 1 - SLIP if b < true_level else GUESS
        responses.append(gp.Response(item, rng.random() < p, float(len(responses))))


def _score(
    levels: Sequence[float],
    order: Sequence[str],
    pool: Sequence[gp.PlacementItem],
    *,
    learners: int,
    mode: gp.PlacementMode = gp.PlacementMode.STANDARD,
    declared_offset: int | None = None,
    seed: int = 7,
) -> tuple[float, float, float]:
    rng = random.Random(seed)  # noqa: S311 (synthetic simulation)
    exact = within = items = 0
    n = 0
    for level in levels:
        for _ in range(learners):
            declared = None
            if declared_offset is not None:
                declared = order[min(len(order) - 1, max(0, int(level) + declared_offset))]
            result = simulate(level, order, pool, rng, mode=mode, declared=declared)
            assert result.grade_key is not None
            placed = order.index(result.grade_key)
            exact += placed == int(level)
            within += abs(placed - int(level)) <= 1
            items += result.items_used
            n += 1
    return exact / n, within / n, items / n


# ------------------------------------------------------------------------------ convergence


@pytest.mark.parametrize("level", [0.5, 2.5, 5.5, 8.5, 12.5])
def test_converges_on_synthetic_learners_at_several_true_levels(level: float) -> None:
    pool = make_pool(PK_LIKE)
    exact, within, items = _score([level], PK_LIKE, pool, learners=40)
    assert within >= 0.9, (level, exact, within)
    assert exact >= 0.6, (level, exact, within)
    assert items <= gp.CatConfig().max_items


def test_a_wrong_declared_grade_aims_the_first_question_but_does_not_decide_the_result() -> None:
    pool = make_pool(PK_LIKE)
    # The learner truly sits in G2 but was enrolled as G8 (and vice versa).
    _, within_low, _ = _score([2.5], PK_LIKE, pool, learners=40, declared_offset=6)
    _, within_high, _ = _score([8.5], PK_LIKE, pool, learners=40, declared_offset=-6)
    assert within_low >= 0.85 and within_high >= 0.85
    first = gp.place_subject("math", PK_LIKE, pool, [], declared_grade="G8").next_item
    assert first is not None and first.grade_key in ("G7", "G8", "G9")


def test_grade_keys_and_their_order_come_only_from_the_pack() -> None:
    # A pack with its own names and order (no "G" keys, no KG): the engine still places.
    order = ("Reception", "Year 1", "Year 2", "Year 3", "Year 4", "Year 5", "Year 6")
    pool = make_pool(order)
    exact, within, _ = _score([1.5, 4.5], order, pool, learners=30)
    assert within >= 0.9 and exact >= 0.6
    rng = random.Random(3)  # noqa: S311
    result = simulate(4.5, order, pool, rng)
    assert result.grade_key in order
    # Items of grades the pack does not list are never asked.
    stray = gp.PlacementItem("stray", "math", "G99", "math.u0", "X", 0, 1, ORAL_WRITTEN, GUESS)
    asked = simulate(3.5, order, [*pool, stray], _rng(1)).responses
    assert all(r.item.item_ref != "stray" for r in asked)


def test_deterministic_for_the_same_answers() -> None:
    pool = make_pool(PK_LIKE)
    a = simulate(6.2, PK_LIKE, pool, _rng(11))
    b = simulate(6.2, PK_LIKE, pool, _rng(11))
    assert [r.item.item_ref for r in a.responses] == [r.item.item_ref for r in b.responses]
    assert (a.grade_key, a.unit_key, a.confidence) == (b.grade_key, b.unit_key, b.confidence)


def test_result_carries_unit_confidence_and_estimate() -> None:
    pool = make_pool(PK_LIKE)
    result = simulate(5.6, PK_LIKE, pool, _rng(5))
    assert result.done and result.grade_key == "G5"
    assert result.unit_key in {f"math.u{u}" for u in range(4)}
    assert 0.0 < result.confidence <= 1.0
    assert 5.0 <= result.theta < 6.5 and result.se > 0
    as_dict = gp.result_dict(result)
    assert as_dict["grade_key"] == "G5" and as_dict["stop_reason"] in ("precision", "max_items")


# ---------------------------------------------------------------------------- stopping rules


def test_stops_at_max_items() -> None:
    cfg = gp.CatConfig(max_items=3, min_items=1, target_se=0.0)
    pool = make_pool(PK_LIKE)
    responses: list[gp.Response] = []
    for _ in range(3):
        result = gp.place_subject("math", PK_LIKE, pool, responses, config=cfg)
        assert not result.done and result.next_item is not None
        responses.append(gp.Response(result.next_item, True, float(len(responses))))
    final = gp.place_subject("math", PK_LIKE, pool, responses, config=cfg)
    assert final.done and final.stop_reason is gp.StopReason.MAX_ITEMS and final.next_item is None


def test_precision_stop_needs_min_items() -> None:
    cfg = gp.CatConfig(min_items=4, target_se=5.0)  # any SD is "precise enough"
    pool = make_pool(PK_LIKE)
    responses: list[gp.Response] = []
    for _ in range(4):
        result = gp.place_subject("math", PK_LIKE, pool, responses, config=cfg)
        assert not result.done, "never stops before min_items"
        assert result.next_item is not None
        responses.append(gp.Response(result.next_item, False, float(len(responses))))
    final = gp.place_subject("math", PK_LIKE, pool, responses, config=cfg)
    assert final.stop_reason is gp.StopReason.PRECISION


def test_stops_when_items_run_out_and_reports_no_items() -> None:
    order = ("A", "B")
    pool = make_pool(order, units=1, objectives=1, per=1)  # two items in all
    responses: list[gp.Response] = []
    for _ in range(2):
        result = gp.place_subject("math", order, pool, responses)
        assert result.next_item is not None
        responses.append(gp.Response(result.next_item, True, float(len(responses))))
    final = gp.place_subject("math", order, pool, responses)
    assert final.stop_reason is gp.StopReason.ITEMS_EXHAUSTED and final.grade_key == "B"
    empty = gp.place_subject("science", order, pool, [])
    assert empty.done and empty.stop_reason is gp.StopReason.NO_ITEMS and empty.grade_key is None


def test_precision_is_reached_before_the_cap_for_a_consistent_learner() -> None:
    pool = make_pool(PK_LIKE, per=6)
    rng = random.Random(2)  # noqa: S311
    stops = [simulate(4.5, PK_LIKE, pool, rng).stop_reason for _ in range(20)]
    assert gp.StopReason.PRECISION in stops


# ------------------------------------------------------------------------------ early years


def test_early_years_never_asks_a_written_only_item_and_is_shorter() -> None:
    oral = make_pool(PK_LIKE[:5], modalities=ORAL_WRITTEN)
    written = [
        gp.PlacementItem(f"w-{i.item_ref}", i.subject_key, i.grade_key, i.unit_key,
                         i.objective_code, i.unit_index, i.unit_count, WRITTEN, 0.0)
        for i in oral
    ]  # fmt: skip
    pool = [*written, *oral]
    rng = random.Random(4)  # noqa: S311
    for level in (0.4, 1.5, 3.2):
        result = simulate(level, PK_LIKE, pool, rng, mode=gp.PlacementMode.EARLY_YEARS)
        assert all(r.item.modalities & gp.EARLY_YEARS_MODALITIES for r in result.responses)
        assert all(not r.item.item_ref.startswith("w-") for r in result.responses)
        assert result.items_used <= gp.CatConfig().early_years_max_items


def test_early_years_places_young_learners_from_picture_and_oral_items() -> None:
    order = PK_LIKE[:6]
    pool = make_pool(order, modalities=frozenset({gp.Modality.PICTURE}))
    exact, within, items = _score(
        [0.5, 1.5, 2.5], order, pool, learners=30, mode=gp.PlacementMode.EARLY_YEARS
    )
    assert within >= 0.85 and exact >= 0.5
    assert items <= gp.CatConfig().early_years_max_items


def test_early_years_with_only_written_items_has_nothing_to_ask() -> None:
    pool = make_pool(PK_LIKE[:3], modalities=WRITTEN)
    assert gp.subjects_in(pool, gp.PlacementMode.EARLY_YEARS) == ()
    assert gp.subjects_in(pool, gp.PlacementMode.STANDARD) == ("math",)
    result = gp.place_subject("math", PK_LIKE, pool, [], mode=gp.PlacementMode.EARLY_YEARS)
    assert result.stop_reason is gp.StopReason.NO_ITEMS


# ------------------------------------------------------------------- gaps and several subjects


def test_a_consistently_missed_objective_below_the_placement_is_a_gap() -> None:
    pool = make_pool(PK_LIKE)
    index = {g: i for i, g in enumerate(PK_LIKE)}
    gap_code = "MATH-G3-U1-O0"
    responses: list[gp.Response] = []
    # Answers of a G6 learner who never got the G3 unit-1 objective.
    for item in [i for i in pool if i.objective_code == gap_code][:2]:
        responses.append(gp.Response(item, False, float(len(responses))))
    while True:
        result = gp.place_subject("math", PK_LIKE, pool, responses)
        if result.done:
            break
        assert result.next_item is not None
        b = gp.difficulty(result.next_item, index)
        assert b is not None
        responses.append(gp.Response(result.next_item, b < 6.5, float(len(responses))))
    assert result.grade_key == "G6"
    assert [g.objective_code for g in result.gaps] == [gap_code]
    assert result.gaps[0].misses == 2 and result.gaps[0].grade_key == "G3"


def test_several_subjects_are_placed_one_after_another() -> None:
    pool = [*make_pool(PK_LIKE, subject="math"), *make_pool(PK_LIKE, subject="english")]
    subjects = gp.subjects_in(pool, gp.PlacementMode.STANDARD)
    assert subjects == ("math", "english")
    index = {g: i for i, g in enumerate(PK_LIKE)}
    truth = {"math": 7.5, "english": 3.5}
    responses: list[gp.Response] = []
    rng = random.Random(9)  # noqa: S311
    while True:
        placed = gp.place(subjects, PK_LIKE, pool, responses)
        if placed.done:
            break
        item = placed.next_item
        assert item is not None and placed.current is not None
        assert item.subject_key == placed.current.subject_key
        b = gp.difficulty(item, index)
        assert b is not None
        ok = rng.random() < (1 - SLIP if b < truth[item.subject_key] else GUESS)
        responses.append(gp.Response(item, ok, float(len(responses))))
    by_subject = {s.subject_key: s.grade_key for s in placed.subjects}
    assert abs(PK_LIKE.index(by_subject["math"] or "") - 7) <= 1
    assert abs(PK_LIKE.index(by_subject["english"] or "") - 3) <= 1


def test_record_round_trips_without_an_answer_key() -> None:
    item = make_pool(("A",), units=1, objectives=1, per=1)[0]
    stored = gp.RecordedResponse(item, True, 12.5, by="guardian", response_time_ms=900)
    data = stored.to_dict()
    assert gp.RecordedResponse.from_dict(data) == stored
    assert not {"correct_option", "accepted_answers", "correct_order", "correct_pairs"} & set(data)
    assert gp.RecordedResponse.from_dict({**data, "by": "teacher"}).by == "learner"


# ---------------------------------------------------------------------------- path seeding


def _lesson(lesson_id: str, code: str) -> PathLesson:
    view = LessonView(
        lesson_id=lesson_id,
        objective_code=code,
        title={"en": lesson_id},
        explanation={},
        practice_items=(ItemView(f"{lesson_id}-q", code, {"en": "?"}, ("a", "b")),),
    )
    return PathLesson(lesson_id, {"en": lesson_id}, (code,), view)


def _grade_path(grade: str, units: int) -> GradePath:
    unit_rows = tuple(
        PathUnit(
            unit_id=f"PK-NCP/{grade}/math/u{u}",
            key=f"u{u}",
            subject_key="math",
            title={"en": f"{grade} unit {u}"},
            lessons=(
                _lesson(f"{grade}-L{u}a", f"MATH-{grade}-U{u}-O0"),
                _lesson(f"{grade}-L{u}b", f"MATH-{grade}-U{u}-O1"),
            ),
        )
        for u in range(units)
    )
    return GradePath("PK-NCP", grade, (PathSubject("math", {"en": "Maths"}, unit_rows),))


def _placed(grade: str, unit: str, gaps: tuple[gp.Gap, ...] = ()) -> gp.SubjectPlacement:
    return gp.SubjectPlacement(
        subject_key="math",
        done=True,
        stop_reason=gp.StopReason.PRECISION,
        items_used=8,
        max_items=14,
        next_item=None,
        theta=5.6,
        se=0.4,
        grade_key=grade,
        unit_key=unit,
        confidence=0.8,
        gaps=gaps,
    )


def test_seed_starts_at_the_placed_unit_and_queues_gaps_as_remediation() -> None:
    paths = {"G3": _grade_path("G3", 4), "G5": _grade_path("G5", 4)}
    gap = gp.Gap("G3", "math.u1", "MATH-G3-U1-O1", 2)
    seed = seed_subject(_placed("G5", "math.u2", (gap,)), paths)
    assert seed.grade_key == "G5" and seed.grade == 5
    assert seed.grade_title == {"en": "Grade 5", "ur": "جماعت 5"}
    assert seed.start is not None and seed.start.reason == "placement"
    assert (seed.start.unit_key, seed.start.lesson_id) == ("math.u2", "G5-L2a")
    assert seed.placed_out == ("math.u0", "math.u1")
    (step,) = seed.remediation
    assert (step.reason, step.grade_key, step.unit_key, step.lesson_id) == (
        "remediation",
        "G3",
        "math.u1",
        "G3-L1b",
    )
    assert step.objective_code == "MATH-G3-U1-O1"
    as_dict = seed.to_dict()
    assert as_dict["start"]["lesson_id"] == "G5-L2a"  # type: ignore[index]


def test_seed_handles_an_unpublished_unit_and_unpublished_gap_lesson() -> None:
    paths = {"G5": _grade_path("G5", 2)}
    gap = gp.Gap("G2", "math.u0", "MATH-G2-U0-O0", 2)
    seed = seed_subject(_placed("G5", "math.u9", (gap,)), paths)
    assert seed.start is not None and seed.start.unit_key == "math.u0"
    assert seed.placed_out == ()
    (step,) = seed.remediation
    assert step.lesson_id is None and step.objective_code == "MATH-G2-U0-O0"


def test_seed_skips_subjects_that_were_not_placed() -> None:
    unplaced = gp.SubjectPlacement("art", True, gp.StopReason.NO_ITEMS, 0, 14, None, 0.0, 1.0,
                                   None, None, 0.0)  # fmt: skip
    assert seed_path([unplaced], {}) == ()
    assert len(seed_path([_placed("G5", "math.u0")], {"G5": _grade_path("G5", 1)})) == 1
