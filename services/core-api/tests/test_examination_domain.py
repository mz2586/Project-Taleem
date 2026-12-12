"""End-of-grade examinations, pure domain (EXAMINATION_CONTRACT.md).

Blueprint (coverage per objective, uncovered objectives listed, item counts, difficulty mix, time
limit, pass rules), paper assembly (pinned versions, shuffled per sitting, a different draw on a
retake where the bank allows), the sitting (one answer per item, no early submit, expiry is
incomplete, deterministic scoring), timing (recorded, idle gaps capped), retakes (cool-down, never
after a pass) and promotion (every examinable subject passed + the overall rule).
"""

from __future__ import annotations

import pytest

from taleem_core.contexts.learning.domain.curriculum_view import ItemView, LessonView
from taleem_core.contexts.learning.domain.examination import (
    EXAM_LABEL_LOCALIZED,
    EXAM_NOTICE,
    IDLE_CAP_S,
    ExamBlueprint,
    ExaminationError,
    ExamKind,
    ExamPaperItem,
    ExamSettings,
    ExamSitting,
    GradePromotion,
    active_seconds,
    assemble_paper,
    band_of,
    build_blueprint,
    correct_answer,
    exam_retake,
    promotion_decision,
)
from taleem_core.contexts.learning.domain.progression import (
    GradePath,
    PathLesson,
    PathSubject,
    PathUnit,
    SittingAnswer,
    SittingStatus,
)


def _item(ref: str, code: str, *, kind: str = "choose") -> ItemView:
    if kind == "fill":
        return ItemView(ref, code, {"en": ref}, kind="fill", accepted_answers=("3/4",))
    if kind == "written":
        return ItemView(ref, code, {"en": ref}, kind="written", max_chars=200)
    return ItemView(ref, code, {"en": ref}, options=("a", "b", "c"), correct_option=0)


def _lesson(
    lid: str,
    code: str,
    *,
    summative: int = 0,
    formative: int = 0,
    practice: int = 0,
    difficulty: str = "intro",
    version: int = 1,
    written: int = 0,
) -> PathLesson:
    view = LessonView(
        lesson_id=lid,
        objective_code=code,
        title={"en": lid},
        explanation={},
        practice_items=tuple(_item(f"{lid}-p{i}", code) for i in range(practice)),
        assessment_formative=tuple(_item(f"{lid}-f{i}", code) for i in range(formative)),
        assessment_summative=(
            *(_item(f"{lid}-s{i}", code) for i in range(summative)),
            *(_item(f"{lid}-w{i}", code, kind="written") for i in range(written)),
        ),
        version=version,
        difficulty=difficulty,
    )
    return PathLesson(lid, {"en": lid}, (code,), view)


def _path(*subjects: tuple[str, list[PathLesson]]) -> GradePath:
    return GradePath(
        pack_id="PK-NCP",
        grade_key="G4",
        subjects=tuple(
            PathSubject(
                key, {"en": key}, (PathUnit(f"PK-NCP/G4/{key}/u1", "u1", key, {}, tuple(ls)),)
            )
            for key, ls in subjects
        ),
    )


def _math() -> GradePath:
    return _path(
        (
            "math",
            [
                _lesson("L-A", "A", summative=6, formative=2, practice=3),
                _lesson("L-B", "B", summative=6, practice=3, difficulty="developing"),
                _lesson("L-C", "C", summative=6, difficulty="secure"),
                _lesson("L-D", "D", written=3),  # nothing auto-scored: uncovered
            ],
        )
    )


# ------------------------------------------------------------------------------- blueprint


def test_blueprint_covers_every_objective_and_lists_the_uncovered() -> None:
    bp = build_blueprint(_math(), "math", ExamSettings(min_items=12, max_per_objective=4))
    assert bp is not None and bp.available
    assert [o.objective_code for o in bp.objectives] == ["A", "B", "C"]
    assert bp.uncovered == ("D",)
    assert all(o.items >= 1 for o in bp.objectives)
    assert bp.item_count == 12
    assert bp.time_limit_s == 12 * 90
    assert bp.pass_percent == 60 and bp.overall_pass_percent == 60
    public = bp.to_dict()
    assert public["uncovered_objectives"] == ["D"]
    assert "pool" not in str(public.keys()) and "-s0" not in str(public)  # no item refs


def test_blueprint_follows_the_difficulty_mix() -> None:
    bp = build_blueprint(_math(), "math", ExamSettings(min_items=10, max_per_objective=6))
    assert bp is not None
    assert bp.difficulty_counts() == {"intro": 3, "developing": 4, "secure": 3}
    assert dict(bp.difficulty_targets) == {"intro": 3, "developing": 4, "secure": 3}


def test_blueprint_never_exceeds_the_bank_or_the_per_objective_cap() -> None:
    small = _path(("math", [_lesson("L-A", "A", summative=2), _lesson("L-B", "B", summative=1)]))
    bp = build_blueprint(small, "math", ExamSettings(min_items=20, max_per_objective=3))
    assert bp is not None and bp.item_count == 3
    assert {o.objective_code: o.items for o in bp.objectives} == {"A": 2, "B": 1}


def test_coverage_wins_over_the_maximum_length() -> None:
    many = _path(("math", [_lesson(f"L{i}", f"O{i}", summative=2) for i in range(5)]))
    bp = build_blueprint(many, "math", ExamSettings(min_items=2, max_items=3))
    assert bp is not None and bp.item_count == 5  # every objective at least once


def test_a_subject_with_no_auto_scored_item_is_not_examinable_and_unknown_is_none() -> None:
    p = _path(("art", [_lesson("L-W", "W", written=2)]))
    bp = build_blueprint(p, "art")
    assert bp is not None and not bp.available and bp.item_count == 0 and bp.uncovered == ("W",)
    assert build_blueprint(p, "nope") is None


def test_subject_pass_mark_override_and_band_of() -> None:
    s = ExamSettings(subject_pass_percent=(("math", 75),))
    assert s.pass_for("math") == 75 and s.pass_for("urdu") == 60
    assert band_of("secure") == "secure" and band_of("") == "intro" and band_of("x") == "intro"


# ----------------------------------------------------------------------------------- paper


def _bp(**kw: int) -> ExamBlueprint:
    bp = build_blueprint(_math(), "math", ExamSettings(min_items=9, max_per_objective=3, **kw))
    assert bp is not None
    return bp


def test_paper_is_pinned_assessment_first_reproducible_and_shuffled() -> None:
    bp = _bp()
    one = assemble_paper(bp, seed="exs_1")
    assert len(one) == 9
    assert one == assemble_paper(bp, seed="exs_1")  # same seed, same paper and order
    assert all(p.lesson_version == 1 for p in one)
    assert all("-s" in p.item_ref for p in one)  # summative before formative / practice
    assert {p.objective_code for p in one} == {"A", "B", "C"}
    grouped = sorted(one, key=lambda p: p.objective_code)
    orders = {tuple(p.item_ref for p in assemble_paper(bp, seed=f"exs_{i}")) for i in range(8)}
    assert len(orders) > 1  # the order differs per sitting
    assert any(
        tuple(p.item_ref for p in assemble_paper(bp, seed=f"exs_{i}"))
        != tuple(p.item_ref for p in grouped)
        for i in range(8)
    )


def test_a_retake_draws_items_not_on_an_earlier_paper_where_the_bank_allows() -> None:
    bp = _bp()
    first = assemble_paper(bp, seed="exs_1")
    second = assemble_paper(bp, seed="exs_2", seen_on_exam={p.item_ref for p in first})
    assert not {p.item_ref for p in first} & {p.item_ref for p in second}
    used = {p.item_ref for p in first} | {p.item_ref for p in second}
    third = assemble_paper(bp, seed="exs_3", seen_on_exam=used)
    # 6 summative per objective: the bank is spent, so items repeat (formative first for A).
    assert len(third) == 9
    assert any(p.source == "formative" for p in third)


def test_paper_item_round_trips_with_difficulty_and_source() -> None:
    p = ExamPaperItem("r", "A", "L-A", 3, difficulty="secure", source="formative")
    assert ExamPaperItem.from_dict(p.to_dict()) == p
    legacy = ExamPaperItem.from_dict({"item_ref": "r", "objective_code": "A", "lesson_id": "L"})
    assert legacy.difficulty == "intro" and legacy.lesson_version is None


# --------------------------------------------------------------------------------- sitting


def _sitting(bp: ExamBlueprint | None = None, now: float = 1000.0) -> ExamSitting:
    bp = bp or _bp()
    return ExamSitting(
        sitting_id="exs_1",
        student_ref="stu",
        pack_id="PK-NCP",
        grade_key="G4",
        subject_key="math",
        subject_title={"en": "math"},
        kind=ExamKind.END_OF_GRADE,
        items=assemble_paper(bp, seed="exs_1"),
        pass_percent=bp.pass_percent,
        time_limit_s=bp.time_limit_s,
        started_at=now,
        expires_at=now + bp.window_s,
        blueprint=bp.to_dict(),
    )


def _answer_all(s: ExamSitting, wrong: set[str] = frozenset(), step: float = 30.0) -> None:  # type: ignore[assignment]
    t = s.started_at
    for p in s.items:
        t += step
        ok = p.objective_code not in wrong
        s.record(SittingAnswer(p.item_ref, {"option": 0 if ok else 1}, ok, (), "ev", t))


def test_sitting_answers_once_refuses_early_submit_and_scores_deterministically() -> None:
    s = _sitting()
    first = s.items[0]
    s.record(SittingAnswer(first.item_ref, {"option": 0}, True, (), "e", 1010.0))
    with pytest.raises(ExaminationError) as again:
        s.record(SittingAnswer(first.item_ref, {"option": 1}, False, (), "e", 1011.0))
    assert again.value.code == "ALREADY_ANSWERED"
    with pytest.raises(ExaminationError) as stranger:
        s.record(SittingAnswer("nope", {"option": 0}, True, (), "e", 1011.0))
    assert stranger.value.code == "ITEM_NOT_IN_EXAM"
    with pytest.raises(ExaminationError) as early:
        s.submit(1100.0)
    assert early.value.code == "EXAM_UNANSWERED" and early.value.detail["unanswered"] == 8
    s.answers.clear()
    _answer_all(s, wrong={"C"})
    result = s.submit(2000.0, objective_order=["A", "B", "C"])
    assert (result.correct, result.total, result.score_percent) == (6, 9, 66.7)
    assert result.passed and s.status is SittingStatus.PASSED
    assert [o.objective_code for o in result.breakdown] == ["A", "B", "C"]
    assert result.missed_objectives == ("C",)
    with pytest.raises(ExaminationError) as twice:
        s.submit(2001.0)
    assert twice.value.code == "EXAM_SUBMITTED"


def test_below_the_pass_mark_fails_and_a_withdrawn_item_is_excluded() -> None:
    s = _sitting()
    _answer_all(s, wrong={"B", "C"})
    withdrawn = s.items[0]
    s.answers[withdrawn.item_ref] = SittingAnswer(withdrawn.item_ref, {}, None, (), "", 1001.0)
    result = s.submit(2000.0)
    assert result.total == 8 and not result.passed and s.status is SittingStatus.FAILED


def test_an_unsubmitted_sitting_past_its_window_is_incomplete_not_failed() -> None:
    s = _sitting()
    assert s.effective_status(s.expires_at - 1) is SittingStatus.IN_PROGRESS
    assert s.expire_if_due(s.expires_at) and s.status is SittingStatus.INCOMPLETE
    with pytest.raises(ExaminationError) as late:
        s.require_open(s.expires_at + 1)
    assert late.value.code == "EXAM_EXPIRED"


def test_timing_is_recorded_with_idle_gaps_capped_and_over_time_flagged() -> None:
    assert active_seconds(0.0, [10.0, 20.0], 30.0) == 30.0
    assert active_seconds(0.0, [10.0, 10.0 + 3 * IDLE_CAP_S], None) == 10.0 + IDLE_CAP_S
    s = _sitting()
    _answer_all(s, step=30.0)
    s.submit(s.started_at + 9 * 30.0)
    timing = s.timing()
    assert timing["time_used_s"] == 270.0 and timing["time_limit_s"] == 810
    assert timing["over_time"] is False
    slow = _sitting()
    _answer_all(slow, step=200.0)  # 9 × 200 s > 9 × 90 s: recorded, not failed
    slow.submit(slow.started_at + 1800.0)
    assert slow.timing()["over_time"] is True and slow.status is SittingStatus.PASSED


# --------------------------------------------------------------------------------- retakes


def test_retake_rules() -> None:
    wait = 7 * 86400.0
    assert exam_retake([], 0.0, wait).reason == "first"
    live = _sitting()
    assert exam_retake([live], 1001.0, wait).reason == "in_progress"
    assert exam_retake([live], live.expires_at + 1, wait).reason == "after_incomplete"
    failed = _sitting()
    _answer_all(failed, wrong={"A", "B", "C"})
    failed.submit(5000.0)
    blocked = exam_retake([failed], 5001.0, wait)
    assert not blocked.allowed and blocked.reason == "cooling_down"
    assert blocked.allowed_after == 5000.0 + wait
    assert exam_retake([failed], 5000.0 + wait, wait).reason == "waited"
    passed = _sitting()
    _answer_all(passed)
    passed.submit(6000.0)
    assert exam_retake([failed, passed], 10**9, wait).reason == "passed"


# ------------------------------------------------------------------------------- promotion


def _passed(subject: str, correct_wrong: set[str] = frozenset()) -> ExamSitting:  # type: ignore[assignment]
    s = _sitting()
    s.subject_key = subject
    _answer_all(s, wrong=correct_wrong)
    s.submit(9000.0)
    return s


def test_promotion_needs_every_examinable_subject_and_the_overall_rule() -> None:
    two = _path(
        ("math", [_lesson("L-A", "A", summative=6)]),
        ("urdu", [_lesson("L-U", "U", summative=6)]),
        ("art", [_lesson("L-W", "W", written=1)]),
    )
    bps = [b for k in ("math", "urdu", "art") if (b := build_blueprint(two, k)) is not None]
    math = _passed("math")
    pending = promotion_decision(bps, [math], 60)
    assert not pending.promoted and pending.reason == "subjects_pending"
    assert pending.unexamined == ("art",)
    urdu = _passed("urdu", {"A"})  # 6/9 on the urdu paper
    done = promotion_decision(bps, [math, urdu], 60)
    assert done.promoted and done.reason == "promoted" and done.overall_percent == 83.3
    strict = promotion_decision(bps, [math, urdu], 90)
    assert not strict.promoted and strict.reason == "below_overall"
    assert promotion_decision(bps[2:], [], 60).reason == "no_examinable_subject"


def test_labels_and_the_promotion_event_say_internal_and_not_accredited() -> None:
    assert "not an accredited qualification" in EXAM_NOTICE
    assert "not an accredited" in EXAM_LABEL_LOCALIZED["en"] and EXAM_LABEL_LOCALIZED["ur"]
    event = GradePromotion("gpr_1", "stu", "PK-NCP", "G4", 1.0, 80.0, ({"subject_key": "m"},))
    body = event.to_dict({"en": "Grade 4", "ur": "جماعت 4"})
    assert body["accredited"] is False
    assert "Grade 4" in body["label"]["en"] and "not an accredited" in body["label"]["en"]


def test_correct_answer_display_per_kind() -> None:
    assert correct_answer(_item("r", "A")) == {"option": 0, "text": "a"}
    assert correct_answer(_item("r", "A", kind="fill")) == {"text": "3/4"}
    order = ItemView("o", "A", {}, kind="order", options=("x", "y"), correct_order=(1, 0))
    assert correct_answer(order) == {"order": [1, 0], "texts": ["y", "x"]}
    match = ItemView(
        "m",
        "A",
        {},
        kind="match",
        options=("a", "b", "1", "2"),
        left_count=2,
        correct_pairs=frozenset({(1, 3), (0, 2)}),
    )
    assert correct_answer(match) == {"pairs": [[0, 2], [1, 3]]}
