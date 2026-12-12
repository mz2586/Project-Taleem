"""Grade placement and promotion drive the learner's path (pure policy + composed app).

Covers: the promotion chain through the pack's grade order (``domain.learner_path``), reading a
stored placement seed, which grade a placed subject is taught at (climbing from below to the
learner's grade), the AI teacher following the path (``decision.follow_path``), and end to end:
no placement leaves the path as it was; a real placement starts the subject at its placed unit
with earlier units placed out (never mastered); remediation comes first; a placed subject climbs
a grade once its units are done; unit checks are sat at the subject's grade; a promotion moves the
path (and the examinations overview) to the next grade and supersedes an older placement.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taleem_core.contexts.curriculum_studio.adapters.persistence import unit_of_work as cs_uow
from taleem_core.contexts.curriculum_studio.application.service import CurriculumStudioService
from taleem_core.contexts.curriculum_studio.domain.packs import default_pack
from taleem_core.contexts.learning.adapters.persistence.models import UnitCheckSittingRow
from taleem_core.contexts.learning.domain.decision import (
    CurriculumGraph,
    Decision,
    DecisionKind,
    ObjectiveInfo,
    follow_path,
)
from taleem_core.contexts.learning.domain.examination import GradePromotion
from taleem_core.contexts.learning.domain.grade_placement import (
    PlacementMode,
    PlacementRecord,
    RecordStatus,
)
from taleem_core.contexts.learning.domain.knowledge import StudentKnowledge
from taleem_core.contexts.learning.domain.learner_path import (
    GradeStanding,
    grade_standing,
    next_grade,
    placed_subjects,
    placement_applies,
    subject_grade,
    subject_grades,
)
from taleem_core.main import create_app
from taleem_core.platform.config import Settings
from tests.test_grade_placement_api import LESSONS, PACK, W, _hierarchy, _run
from tests.test_progression_api import make_lesson, publish
from tests.test_school_api import _SECRET, Family, _family

ORDER = ("KG", "G1", "G2", "G3", "G4", "G5")


def _promotion(grade_key: str, at: float, pid: str = "") -> GradePromotion:
    return GradePromotion(pid or f"gpr_{grade_key}", "s1", PACK, grade_key, at, 80.0, ())


# ------------------------------------------------------------------------------- pure policy


def test_promotions_move_the_learner_along_the_packs_grade_order() -> None:
    assert next_grade("G3", ORDER) == "G4" and next_grade("G5", ORDER) is None
    assert next_grade("Y4", ORDER) is None  # not a grade of the pack
    plain = grade_standing("G3", [], ORDER)
    assert plain == GradeStanding("G3", "G3", None) and plain.promoted_from_dict() is None
    one = grade_standing("G3", [_promotion("G3", 10.0)], ORDER)
    assert one.grade_key == "G4" and one.promoted_at == 10.0
    assert one.promoted_from_dict() == {
        "promotion_id": "gpr_G3",
        "grade_key": "G3",
        "promoted_at": 10.0,
    }
    chained = grade_standing("G3", [_promotion("G4", 20.0), _promotion("G3", 10.0)], ORDER)
    assert chained.grade_key == "G5" and chained.promoted_at == 20.0
    # A promotion from a grade the learner is not at changes nothing; nothing moves them back.
    assert grade_standing("G4", [_promotion("G2", 5.0)], ORDER).grade_key == "G4"
    # Promoted from the pack's last grade: nothing after it, the learner stays.
    last = grade_standing("G5", [_promotion("G5", 30.0)], ORDER)
    assert last.grade_key == "G5" and last.promotion is None


def test_the_stored_seed_is_read_back_per_subject() -> None:
    seed = [
        {
            "subject_key": "math",
            "grade_key": "G3",
            "start": {"unit_key": "math.u2", "lesson_id": "L2"},
            "placed_out": ["math.u1"],
            "remediation": [
                {
                    "grade_key": "G2",
                    "unit_key": "math.u4",
                    "lesson_id": "L9",
                    "objective_code": "O9",
                    "title": {"en": "Nine"},
                },
                "junk",
            ],
        },
        {"subject_key": "science", "grade_key": "Y9"},  # not a grade of the pack
        {"grade_key": "G3"},  # no subject
    ]
    placed = placed_subjects(seed, ORDER)
    assert set(placed) == {"math"}
    math = placed["math"]
    assert (math.grade_key, math.start_unit_key, math.placed_out) == ("G3", "math.u2", {"math.u1"})
    (step,) = math.remediation
    assert (step.grade_key, step.lesson_id, step.objective_code) == ("G2", "L9", "O9")
    assert step.to_dict()["reason"] == "remediation" and step.to_dict()["kind"] == "lesson"
    assert placed_subjects(None, ORDER) == {}


def test_a_placed_subject_climbs_from_below_and_a_promotion_supersedes_the_placement() -> None:
    assert subject_grades("G2", "G4", ORDER) == ("G2", "G3", "G4")
    assert subject_grades("G4", "G4", ORDER) == ("G4",)
    assert subject_grades("G5", "G4", ORDER) == ("G5",)  # placed above: stays at its grade
    assert subject_grades("Y1", "G4", ORDER) == ()
    done = {"G2"}
    assert subject_grade(("G2", "G3", "G4"), lambda g: g in done) == "G3"
    assert subject_grade(("G2", "G3"), lambda g: True) == "G3"
    assert subject_grade((), lambda g: True) is None
    standing = grade_standing("G3", [_promotion("G3", 100.0)], ORDER)
    assert placement_applies(50.0, GradeStanding("G3", "G3")) is True
    assert placement_applies(None, GradeStanding("G3", "G3")) is False
    assert placement_applies(50.0, standing) is False  # placed before the promotion
    assert placement_applies(150.0, standing) is True  # placed again after it


def test_the_ai_teacher_follows_the_path_only_for_new_learning() -> None:
    graph = CurriculumGraph((ObjectiveInfo("A", "LA", (), 1), ObjectiveInfo("B", "LB", ("A",), 2)))
    knowledge = StudentKnowledge(student_ref="s1")
    teach_a = Decision(DecisionKind.TEACH, "A", lesson_ref="LA")
    followed = follow_path(teach_a, knowledge, graph, "B")
    assert followed.kind is DecisionKind.TEACH and followed.objective_code == "B"
    assert followed.lesson_ref == "LB" and followed.rationale[0].rule_id == "learner_path"
    assert followed.rationale[0].reasons[0].code.value == "ready_for_new"
    # No focus (no placement or promotion), an unknown objective, or another kind: unchanged.
    assert follow_path(teach_a, knowledge, graph, None) is teach_a
    assert follow_path(teach_a, knowledge, graph, "Z") is teach_a
    review = Decision(DecisionKind.REVIEW, "A")
    assert follow_path(review, knowledge, graph, "B") is review


# ------------------------------------------------------------------------------- end to end


@pytest.fixture
def w() -> Iterator[W]:
    app = create_app(Settings(database_url="", kdf_iterations=1_000, jwt_dev_secret=_SECRET))
    with cs_uow(app.state.studio_session_factory) as uow:
        CurriculumStudioService(uow.lessons, uow.publish, hierarchy=uow.hierarchy).upsert_hierarchy(
            PACK, _hierarchy()
        )
        uow.commit()
    for grade, chapter, key, code in LESSONS:
        lesson = make_lesson(key, code, chapter, "t1", summative=0)
        lesson.metadata.grade_key = grade
        publish(app, lesson)
    client = TestClient(app)
    yield W(client, app, _family(client, "lp@example.com"), _family(client, "lp2@example.com"))


def _path(w: W, fam: Family | None = None) -> dict[str, Any]:
    fam = fam or w.fam
    res = w.client.get(f"/v1/learning/students/{fam.student_ref}/path", headers=fam.learner)
    assert res.status_code == 200, res.text
    return dict(res.json())


def _math(path: dict[str, Any]) -> dict[str, Any]:
    (math,) = [s for s in path["subjects"] if s["subject_key"] == "math"]
    return dict(math)


def _session_pick(w: W) -> str | None:
    """What the AI teacher teaches next in a fresh session (no lesson chosen)."""
    sid = w.client.post(
        "/v1/learning/sessions", json={"student_ref": w.fam.student_ref}, headers=w.fam.learner
    ).json()["session_id"]
    res = w.client.post(f"/v1/learning/sessions/{sid}:next", headers=w.fam.learner)
    assert res.status_code == 200, res.text
    return res.json()["objective_code"]  # type: ignore[no-any-return]


def _practise(w: W, code: str) -> None:
    sid = w.client.post(
        "/v1/learning/sessions", json={"student_ref": w.fam.student_ref}, headers=w.fam.learner
    ).json()["session_id"]
    w.client.post(f"/v1/learning/sessions/{sid}:next", headers=w.fam.learner)
    taught = w.client.post(
        f"/v1/learning/sessions/{sid}:teach", json={"objective_code": code}, headers=w.fam.learner
    )
    assert taught.status_code == 200, taught.text
    for item in taught.json()["items"]:
        res = w.client.post(
            f"/v1/learning/sessions/{sid}:answer",
            json={"objective_code": code, "item_ref": item["item_ref"], "option": 0},
            headers=w.fam.learner,
        )
        assert res.status_code == 200, res.text


def _pass_check(w: W, unit_key: str) -> str:
    url = f"/v1/learning/students/{w.fam.student_ref}/units/{unit_key}/checks"
    start = w.client.post(url, headers=w.fam.learner)
    assert start.status_code == 201, start.text
    sid, item = start.json()["sitting_id"], start.json()["item"]
    while item is not None:
        res = w.client.post(
            f"{url}/{sid}:answer",
            json={"item_ref": item["item_ref"], "option": 0},
            headers=w.fam.learner,
        )
        assert res.status_code == 200, res.text
        item = res.json()["next_item"]
    done = w.client.post(f"{url}/{sid}:finish", headers=w.fam.learner)
    assert done.status_code == 200 and done.json()["passed"] is True, done.text
    return str(sid)


def _store_placement(w: W, seed: list[dict[str, Any]], completed_at: float, pid: str) -> None:
    record = PlacementRecord(
        placement_id=pid,
        student_ref=w.fam.student_ref,
        pack_id=PACK,
        mode=PlacementMode.STANDARD,
        assisted=False,
        declared_grade_key="G4",
        subjects=("math",),
        started_at=completed_at - 60,
        status=RecordStatus.COMPLETED,
        completed_at=completed_at,
        results=[],
        path_seed=seed,
    )
    with w.app.state.progression_service._uow() as uow:
        uow.grade_placements.add(record)
        uow.commit()


def _store_promotion(w: W, grade_key: str, at: float) -> GradePromotion:
    promotion = GradePromotion(
        f"gpr_test_{grade_key}", w.fam.student_ref, PACK, grade_key, at, 90.0, ()
    )
    with w.app.state.progression_service._uow() as uow:
        uow.promotions.add(promotion)
        uow.commit()
    return promotion


def test_without_placement_or_promotion_the_path_is_the_enrolment_grade(w: W) -> None:
    path = _path(w)
    assert path["grade"] == 4 and path["grade_key"] == "G4" and path["enrolled_grade_key"] == "G4"
    assert path["placement"] is None and path["promoted_from"] is None
    math = _math(path)
    assert math["grade_key"] == "G4" and math["placed"] is False and math["remediation"] == []
    assert [u["unit_key"] for u in math["units"]] == ["math.u1"]
    assert all(u["placed_out"] is False and u["placement_start"] is False for u in math["units"])
    assert path["next_step"]["lesson_id"] == "GP-G4-A"
    assert w.app.state.progression_service.focus_objective(w.fam.student_ref) is None


def test_a_completed_placement_starts_each_subject_at_its_placed_unit(w: W) -> None:
    url = f"/v1/learning/students/{w.fam.student_ref}/grade-placement"
    started = w.client.post(url, json={"mode": "standard"}, headers=w.fam.learner).json()
    # Before the placement completes, the path is unchanged.
    assert _path(w)["placement"] is None
    done = _run(w, started, w.fam.learner)
    (seed,) = done["path_seed"]
    path = _path(w)
    assert path["placement"]["placement_id"] == done["placement_id"]
    # The learner's grade is still their enrolment grade; math is taught at its placed grade.
    assert path["grade_key"] == "G4" and path["grade"] == 4
    math = _math(path)
    assert math["grade_key"] == seed["grade_key"] == "G5" and math["grade"] == 5
    assert math["placed"] is True
    units = {u["unit_key"]: u for u in math["units"]}
    assert list(units) == ["math.u1", "math.u2"]
    start = seed["start"]["unit_key"]
    assert units[start]["placement_start"] is True
    for key in seed["placed_out"]:
        # Placed out is not mastery: the unit and its lessons keep their evidence-derived state.
        assert units[key]["placed_out"] is True and units[key]["state"] == "not_started"
        assert all(lesson["state"] == "not_started" for lesson in units[key]["lessons"])
    assert path["next_step"]["kind"] == "lesson"
    assert path["next_step"]["unit_key"] == start
    assert path["next_step"]["lesson_id"] == seed["start"]["lesson_id"]
    # The AI teacher teaches the same lesson the path recommends.
    focus = path["next_step"]["objective_code"]
    assert w.app.state.progression_service.focus_objective(w.fam.student_ref) == focus
    assert _session_pick(w) == focus
    plan = w.client.get(
        f"/v1/learning/students/{w.fam.student_ref}/ai-teacher/plan", headers=w.fam.learner
    )
    assert plan.status_code == 200 and plan.json()["next_action"]["objective_code"] == focus
    # Another learner's path is untouched by this learner's placement.
    assert _path(w, w.other)["placement"] is None


def test_remediation_first_then_the_subject_climbs_and_promotion_moves_the_grade(w: W) -> None:
    now = w.app.state.progression_service._now()
    seed = [
        {
            "subject_key": "math",
            "grade_key": "G3",
            "grade": 3,
            "start": {"unit_key": "math.u1", "lesson_id": "GP-G3-A"},
            "placed_out": [],
            "remediation": [
                {
                    "kind": "lesson",
                    "reason": "remediation",
                    "grade_key": "G3",
                    "unit_key": "math.u1",
                    "lesson_id": "GP-G3-B",
                    "objective_code": "GP-G3-B",
                    "title": {"en": "B"},
                }
            ],
        }
    ]
    _store_placement(w, seed, now - 100, "gpl_test_1")
    path = _path(w)
    math = _math(path)
    assert math["grade_key"] == "G3" and math["grade"] == 3
    assert [(r["lesson_id"], r["done"]) for r in math["remediation"]] == [("GP-G3-B", False)]
    step = path["next_step"]
    assert (step["kind"], step["reason"], step["lesson_id"]) == ("lesson", "remediation", "GP-G3-B")
    assert step["grade_key"] == "G3"
    assert _session_pick(w) == "GP-G3-B"

    _practise(w, "GP-G3-B")
    path = _path(w)
    assert [r["done"] for r in _math(path)["remediation"]] == [True]
    assert path["next_step"]["lesson_id"] == "GP-G3-A"
    assert path["next_step"]["reason"] == "practice"
    assert _session_pick(w) == "GP-G3-A"

    _practise(w, "GP-G3-A")
    assert _path(w)["next_step"]["kind"] == "unit_check"
    sid = _pass_check(w, "math.u1")
    with w.app.state.learning_session_factory() as s:
        row = s.get(UnitCheckSittingRow, sid)
        assert row is not None and row.grade_key == "G3" and "/G3/" in row.unit_id
    # Every G3 math unit done: math climbs to the learner's grade.
    path = _path(w)
    math = _math(path)
    assert math["grade_key"] == "G4" and [u["unit_id"] for u in math["units"]] == [
        f"{PACK}/G4/math/u1"
    ]
    assert math["units"][0]["state"] == "not_started"
    assert path["next_step"]["lesson_id"] == "GP-G4-A"
    record = w.client.get(
        f"/v1/learning/students/{w.fam.student_ref}/record", headers=w.fam.learner
    )
    assert record.status_code == 200 and record.json()["grade_key"] == "G4"

    # A promotion from G4 moves the path to the pack's next grade and supersedes the placement.
    promotion = _store_promotion(w, "G4", now)
    path = _path(w)
    order = default_pack().grade_keys
    assert path["grade_key"] == order[order.index("G4") + 1] == "G5" and path["grade"] == 5
    assert path["enrolled_grade_key"] == "G4"
    assert path["promoted_from"]["promotion_id"] == promotion.promotion_id
    assert path["placement"] is None
    math = _math(path)
    assert math["grade_key"] == "G5" and math["placed"] is False
    assert [u["unit_key"] for u in math["units"]] == ["math.u1", "math.u2"]
    assert w.app.state.progression_service.focus_objective(w.fam.student_ref) == "GP-G5-A"
    exams = w.client.get(f"/v1/learning/students/{w.fam.student_ref}/exams", headers=w.fam.learner)
    assert exams.status_code == 200, exams.text
    assert exams.json()["grade_key"] == "G5"
    assert exams.json()["promotion"]["promotion_id"] == promotion.promotion_id
    assert w.app.state.progression_service.current_grade_key(w.fam.student_ref) == "G5"

    # A placement completed after the promotion applies again (placed above: stays there).
    _store_placement(
        w,
        [{"subject_key": "math", "grade_key": "G6", "start": {"unit_key": "math.u1"}}],
        now + 50,
        "gpl_test_2",
    )
    math = _math(_path(w))
    assert math["grade_key"] == "G6" and math["placed"] is True
