"""End-of-grade examinations end to end on the composed app (EXAMINATION_CONTRACT.md).

Covers: the overview (blueprint, readiness, labels: internal, not accredited, online only), one
examination at a time, start / resume / answer once with no feedback / submit, the review revealed
only after submission, scoring against the pinned lesson version after a republish, expiry ->
incomplete, failing -> remediation + retake date (429 until the cool-down, then a different draw),
promotion when every subject is passed (record + outbox event, once), the guardian's view (own
child only), the academic record and the report card, the consent gate and privacy
export / erasure.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from taleem_core.contexts.curriculum_studio.adapters.persistence import unit_of_work as cs_uow
from taleem_core.contexts.curriculum_studio.application.service import CurriculumStudioService
from taleem_core.contexts.curriculum_studio.domain.workflow import WorkflowState
from taleem_core.contexts.learning.adapters.persistence.models import (
    AssessmentEvidenceRow,
    ExamSittingRow,
    GradePromotionRow,
    LearningOutboxRow,
)
from taleem_core.contexts.privacy.domain.policy import RetainedSet
from taleem_core.main import create_app
from taleem_core.platform.config import Settings
from tests.test_progression_api import (
    OBJ_A,
    OBJ_B,
    OBJ_C,
    Clock,
    _practise,
    _secret_free,
    make_lesson,
    publish,
    store_hierarchy,
)
from tests.test_school_api import _SECRET, Family, _family

OBJ_E = "TST-G4-E"


@dataclass
class X:
    client: TestClient
    app: FastAPI
    fam: Family
    other: Family
    clock: Clock


@pytest.fixture
def x() -> X:
    app = create_app(Settings(database_url="", kdf_iterations=1_000, jwt_dev_secret=_SECRET))
    store_hierarchy(app)
    publish(app, make_lesson("L-A", OBJ_A, "u-fractions", "t1"))
    publish(app, make_lesson("L-B", OBJ_B, "u-fractions", "t2"))
    publish(app, make_lesson("L-C", OBJ_C, "u-measure", "t1"))
    publish(app, make_lesson("L-D", "TST-G4-D", "u-demo", "t1", audience="demo"))
    science = make_lesson("L-E", OBJ_E, "", "")
    science.metadata.subject_key = "science"
    publish(app, science)
    client = TestClient(app)
    fam = _family(client, "exam@example.com")
    other = _family(client, "other-exam@example.com")
    clock = Clock()
    clock.now = time.time() - 120  # results land in the (real) past: report cards can cite them
    app.state.examination_service._now = clock
    app.state.progression_service._now = clock
    return X(client, app, fam, other, clock)


def _base(x: X, fam: Family | None = None) -> str:
    return f"/v1/learning/students/{(fam or x.fam).student_ref}/exams"


def _overview(x: X) -> dict[str, Any]:
    res = x.client.get(_base(x), headers=x.fam.learner)
    assert res.status_code == 200, res.text
    return dict(res.json())


def _subject(view: dict[str, Any], key: str) -> dict[str, Any]:
    return next(s for s in view["subjects"] if s["subject_key"] == key)


def _start(x: X, subject: str = "math") -> Any:
    return x.client.post(f"{_base(x)}/{subject}/sittings", headers=x.fam.learner)


def _url(x: X, subject: str, sid: str) -> str:
    return f"{_base(x)}/{subject}/sittings/{sid}"


def _row(x: X, sid: str) -> ExamSittingRow:
    with x.app.state.learning_session_factory() as s:
        row = s.get(ExamSittingRow, sid)
        assert row is not None
        return row


def _sit(x: X, start: dict[str, Any], subject: str = "math", *, wrong: bool = False) -> None:
    """Answer every item in the order served (option 0 is right; ``wrong``: option 1)."""
    sid = start["sitting_id"]
    item = start["item"]
    n = 0
    while item is not None:
        n += 1
        assert item["position"] == n
        res = x.client.post(
            f"{_url(x, subject, sid)}:answer",
            json={"item_ref": item["item_ref"], "option": int(wrong)},
            headers=x.fam.learner,
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert "correct" not in body and "outcome" not in body
        _secret_free(body)
        item = body["next_item"]
    assert n == start["total"]


def _submit(x: X, sid: str, subject: str = "math") -> Any:
    return x.client.post(f"{_url(x, subject, sid)}:submit", headers=x.fam.learner)


def _ready(x: X, *codes: str) -> None:
    for code in codes or (OBJ_A, OBJ_B, OBJ_C):
        _practise(x, code)  # type: ignore[arg-type]


def _pass(x: X, subject: str = "math") -> dict[str, Any]:
    start = _start(x, subject).json()
    _sit(x, start, subject)
    res = _submit(x, start["sitting_id"], subject)
    assert res.status_code == 200, res.text
    return dict(res.json())


# -------------------------------------------------------------------------------- overview


def test_overview_shows_the_blueprint_readiness_and_honest_labels(x: X) -> None:
    view = _overview(x)
    assert view["grade_key"] == "G4" and view["accredited"] is False
    assert view["online_only"] is True and "online only" in view["online_only_notice"]
    assert "not an accredited qualification" in view["notice"]
    assert view["label_localized"]["ur"]
    assert [s["subject_key"] for s in view["subjects"]] == ["math", "science"]
    math = _subject(view, "math")
    assert math["status"] == "not_ready" and math["can_start"] is False
    bp = math["blueprint"]
    assert [o["objective_code"] for o in bp["objectives"]] == [OBJ_A, OBJ_B, OBJ_C]
    assert bp["item_count"] == 9 and bp["pass_mark"] == 60 and bp["time_limit_s"] == 9 * 90
    assert bp["uncovered_objectives"] == []
    assert "TST-G4-D" not in json.dumps(view)  # a real learner never sees the demo lesson
    _secret_free(view)
    standing = view["promotion_standing"]
    assert standing["promoted"] is False and standing["reason"] == "subjects_pending"
    assert view["promotion"] is None


def test_overview_is_the_learners_own(x: X) -> None:
    assert x.client.get(_base(x), headers=x.other.learner).status_code == 403
    assert x.client.get(_base(x), headers=x.fam.guardian).status_code == 403
    assert _start(x, "nope").status_code in (403, 404)


def test_start_needs_every_lesson_practised(x: X) -> None:
    _ready(x, OBJ_A)
    res = _start(x)
    assert res.status_code == 409 and res.json()["code"] == "EXAM_NOT_READY"
    missing = x.client.post(f"{_base(x)}/history/sittings", headers=x.fam.learner)
    assert missing.status_code == 404 and missing.json()["code"] == "EXAM_SUBJECT_NOT_FOUND"


# -------------------------------------------------------------------------------- sittings


def test_a_sitting_is_frozen_keyless_resumable_and_answered_once(x: X) -> None:
    _ready(x)
    assert _subject(_overview(x), "math")["status"] == "available"
    started = _start(x)
    assert started.status_code == 201, started.text
    view = started.json()
    sid = view["sitting_id"]
    assert sid.startswith("exs_") and view["total"] == 9 and view["answered"] == 0
    assert view["accredited"] is False and view["expires_at"] - view["started_at"] == 48 * 3600
    assert view["timing"]["time_limit_s"] == 810
    _secret_free(view)
    items = _row(x, sid).items
    assert all(i["lesson_version"] == 1 and "-s" in i["item_ref"] for i in items)
    assert {i["objective_code"] for i in items} == {OBJ_A, OBJ_B, OBJ_C}
    assert view["item"]["item_ref"] == items[0]["item_ref"]

    again = _start(x)
    assert (
        again.status_code == 200 and again.json()["sitting_id"] == sid and again.json()["resumed"]
    )
    resumed = x.client.get(_url(x, "math", sid), headers=x.fam.learner)
    assert resumed.status_code == 200 and resumed.json()["item"] == view["item"]

    first = view["item"]["item_ref"]
    one = x.client.post(
        f"{_url(x, 'math', sid)}:answer",
        json={"item_ref": first, "option": 0},
        headers=x.fam.learner,
    )
    assert one.status_code == 200 and one.json()["duplicate"] is False
    two = x.client.post(
        f"{_url(x, 'math', sid)}:answer",
        json={"item_ref": first, "option": 1},
        headers=x.fam.learner,
    )
    assert two.json()["duplicate"] is True and two.json()["answered"] == 1
    early = _submit(x, sid)
    assert early.status_code == 409 and early.json()["code"] == "EXAM_UNANSWERED"
    wrong_kind = x.client.post(
        f"{_url(x, 'math', sid)}:answer",
        json={"item_ref": one.json()["next_item"]["item_ref"], "text": "x"},
        headers=x.fam.learner,
    )
    assert wrong_kind.status_code == 422
    stranger = x.client.post(
        f"{_url(x, 'math', sid)}:answer",
        json={"item_ref": "nope", "option": 0},
        headers=x.fam.learner,
    )
    assert stranger.status_code == 404
    with x.app.state.learning_session_factory() as s:
        ev = s.scalars(
            select(AssessmentEvidenceRow).where(AssessmentEvidenceRow.session_id == sid)
        ).all()
    assert [(e.context, e.lesson_version) for e in ev] == [("summative", 1)]


def test_other_learners_cannot_touch_a_sitting(x: X) -> None:
    _ready(x)
    sid = _start(x).json()["sitting_id"]
    url = _url(x, "math", sid)
    assert x.client.get(url, headers=x.other.learner).status_code == 403
    other_url = f"{_base(x, x.other)}/math/sittings/{sid}"
    assert x.client.get(other_url, headers=x.other.learner).status_code == 404
    assert x.client.get(_url(x, "science", sid), headers=x.fam.learner).status_code == 404


def test_one_examination_at_a_time(x: X) -> None:
    _ready(x, OBJ_A, OBJ_B, OBJ_C, OBJ_E)
    sid = _start(x).json()["sitting_id"]
    blocked = _start(x, "science")
    assert blocked.status_code == 409 and blocked.json()["code"] == "ANOTHER_EXAM_OPEN"
    assert blocked.json()["open_sitting_id"] == sid
    sci = _subject(_overview(x), "science")
    assert sci["can_start"] is False and _overview(x)["open_subject_key"] == "math"


def test_submit_reveals_the_review_and_passing_every_subject_promotes_once(x: X) -> None:
    _ready(x, OBJ_A, OBJ_B, OBJ_C, OBJ_E)
    result = _pass(x)
    assert result["status"] == "passed" and result["passed"] is True
    assert (result["correct"], result["total"], result["score_percent"]) == (9, 9, 100.0)
    assert result["accredited"] is False and result["remediation"] == []
    assert result["promotion"] is None  # science still to pass
    review = result["review"]
    assert len(review) == 9 and all(r["correct"] is True for r in review)
    assert review[0]["correct_answer"]["option"] == 0 and review[0]["your_answer"] == {"option": 0}
    assert [o["objective_code"] for o in result["per_objective"]] == [OBJ_A, OBJ_B, OBJ_C]
    assert result["timing"]["time_used_s"] >= 0 and "over_time" in result["timing"]
    assert _subject(_overview(x), "math")["status"] == "passed"
    again = _start(x)
    assert again.status_code == 409 and again.json()["code"] == "EXAM_ALREADY_PASSED"
    # Idempotent submit; a finished sitting resumes as its result.
    assert _submit(x, result["sitting_id"]).json()["score_percent"] == 100.0
    assert (
        x.client.get(_url(x, "math", result["sitting_id"]), headers=x.fam.learner).json()["item"]
        is None
    )

    sci = _pass(x, "science")
    promotion = sci["promotion"]
    assert promotion is not None and promotion["grade_key"] == "G4"
    assert promotion["accredited"] is False and "not an accredited" in promotion["label"]["en"]
    assert {s["subject_key"] for s in promotion["subjects"]} == {"math", "science"}
    assert _overview(x)["promotion"]["promotion_id"] == promotion["promotion_id"]
    with x.app.state.learning_session_factory() as s:
        rows = s.scalars(select(GradePromotionRow)).all()
        events = s.scalars(
            select(LearningOutboxRow).where(LearningOutboxRow.event_type == "GradePromoted")
        ).all()
    assert len(rows) == 1 and rows[0].accredited is False
    assert len(events) == 1 and events[0].payload["accredited"] is False
    assert x.app.state.examination_service._promote_if_due(x.fam.student_ref, "G4") is None


def test_failing_routes_to_remediation_then_a_retake_with_a_different_draw(x: X) -> None:
    _ready(x)
    start = _start(x).json()
    first_items = {i["item_ref"] for i in _row(x, start["sitting_id"]).items}
    _sit(x, start, wrong=True)
    result = _submit(x, start["sitting_id"]).json()
    assert result["status"] == "failed" and result["passed"] is False
    assert result["score_percent"] == 0.0
    assert {r["objective_code"] for r in result["remediation"]} == {OBJ_A, OBJ_B, OBJ_C}
    assert {r["lesson_id"] for r in result["remediation"]} == {"L-A", "L-B", "L-C"}
    assert all(r["correct"] is False and r["correct_answer"] for r in result["review"])
    assert result["can_retake"] is False
    assert result["retake_after"] == pytest.approx(result["finished_at"] + 7 * 86400)
    blocked = _start(x)
    assert blocked.status_code == 429 and blocked.json()["code"] == "RETAKE_NOT_YET"
    assert blocked.json()["retake_after"] == pytest.approx(result["retake_after"])
    assert _subject(_overview(x), "math")["status"] == "retake_later"

    x.clock.now = result["retake_after"] + 1
    retake = _start(x)
    assert retake.status_code == 201
    second_items = {i["item_ref"] for i in _row(x, retake.json()["sitting_id"]).items}
    assert not first_items & second_items


def test_an_unsubmitted_sitting_expires_as_incomplete(x: X) -> None:
    _ready(x)
    sid = _start(x).json()["sitting_id"]
    x.clock.now = x.clock.now + 48 * 3600 + 1
    gone = x.client.get(_url(x, "math", sid), headers=x.fam.learner)
    assert gone.status_code == 410 and gone.json()["code"] == "EXAM_EXPIRED"
    assert _submit(x, sid).status_code == 410
    assert _subject(_overview(x), "math")["status"] == "available"
    record = x.client.get(
        f"/v1/learning/students/{x.fam.student_ref}/record", headers=x.fam.learner
    ).json()
    (entry,) = record["examinations"]
    assert entry["state"] == "incomplete" and entry["passed"] is None
    assert _start(x).status_code == 201  # no penalty for running out


def test_answers_are_scored_against_the_pinned_version_after_a_republish(x: X) -> None:
    _ready(x)
    start = _start(x).json()
    sf = x.app.state.studio_session_factory
    with cs_uow(sf) as uow:  # v2 of L-A: every summative item's right answer is now option 1
        lesson = uow.lessons.get("L-A")
        assert lesson is not None
        for item in lesson.assessment.summative:
            item.answer_key = {"correct_option": 1}
        lesson.workflow.state = WorkflowState.APPROVED
        uow.lessons.save(lesson)
        uow.commit()
    with cs_uow(sf) as uow:
        published = CurriculumStudioService(
            uow.lessons, uow.publish, hierarchy=uow.hierarchy
        ).publish("L-A", "curriculum_architect", "v2")
        uow.commit()
    assert published.version == 2
    _sit(x, start)  # option 0 everywhere: right at v1, the version on the paper
    result = _submit(x, start["sitting_id"]).json()
    assert result["score_percent"] == 100.0
    a_items = [r for r in result["review"] if r["objective_code"] == OBJ_A]
    assert a_items and all(r["correct_answer"]["option"] == 0 for r in a_items)


# ------------------------------------------------------------- guardian, record, report card


def test_guardian_sees_their_own_childs_results_labelled_not_accredited(x: X) -> None:
    _ready(x)
    _pass(x)
    url = f"/v1/guardian/children/{x.fam.student_ref}/exams"
    res = x.client.get(url, headers=x.fam.guardian)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["accredited"] is False and "not an accredited" in body["notice"]
    (entry,) = body["examinations"]
    assert (
        entry["state"] == "submitted" and entry["passed"] is True and entry["accredited"] is False
    )
    assert entry["subject_key"] == "math" and entry["per_objective"]
    _secret_free(body)
    assert x.client.get(url, headers=x.other.guardian).status_code == 404
    assert x.client.get(url, headers=x.fam.learner).status_code == 404
    record = x.client.get(
        f"/v1/guardian/children/{x.fam.student_ref}/record", headers=x.fam.guardian
    ).json()
    assert record["examinations"][0]["sitting_id"] == entry["sitting_id"]
    assert record["promotions"] == [] and "not an accredited" in record["examination_notice"]


def test_the_report_card_lists_the_examination(x: X) -> None:
    _ready(x)
    result = _pass(x)
    end = int(time.time())
    card = x.client.post(
        f"/v1/reporting/children/{x.fam.student_ref}/report-cards:generate",
        json={"period_start": end - 3600, "period_end": end},
        headers=x.fam.guardian,
    )
    assert card.status_code == 201, card.text
    body = card.json()
    assert body["derivation"] == "taleem.reporting.derive/3"
    (exam,) = body["examinations"]
    assert exam["sitting_id"] == result["sitting_id"] and exam["passed"] is True
    assert exam["accredited"] is False and "not an accredited" in exam["label"]["en"]


def test_consent_withdrawal_closes_the_examination_routes(x: X) -> None:
    _ready(x)
    sid = _start(x).json()["sitting_id"]
    withdrawn = x.client.post(
        "/v1/identity/consents:withdraw",
        json={"studentRef": x.fam.student_ref},
        headers=x.fam.guardian,
    )
    assert withdrawn.status_code == 200
    assert x.client.get(_base(x), headers=x.fam.learner).status_code == 403
    assert x.client.get(_url(x, "math", sid), headers=x.fam.learner).status_code == 403


def test_kill_switch_covers_the_learner_exam_routes_not_the_guardian_view(x: X) -> None:
    from taleem_core.platform.kill_switch import is_child_facing

    assert is_child_facing(f"{_base(x)}/math/sittings")
    assert not is_child_facing(f"/v1/guardian/children/{x.fam.student_ref}/exams")


def test_report_card_lists_only_examinations_submitted_in_the_period() -> None:
    from taleem_core.contexts.reporting.domain.report_card import (
        ExamRecord,
        LearnerRecords,
        Period,
        derive_body,
    )

    def exam(sid: str, at: float) -> ExamRecord:
        return ExamRecord(sid, "G4", "math", {"en": "Maths"}, at, 80.0, 60, True)

    body = derive_body(
        records=LearnerRecords(
            "stu",
            examinations=(
                exam("exs_b", 150),
                exam("exs_a", 120),
                exam("exs_old", 99),
                exam("exs_end", 200),
            ),
        ),
        lessons={},
        period=Period(100, 200),
        context=None,
        learner_display_name="Zara",
        issued_by="system",
        issued_by_name="Taleem",
        issued_at=300.0,
        card_id="rpc_1",
        supersedes=None,
        comment=None,
    )
    assert [e["sitting_id"] for e in body["examinations"]] == ["exs_a", "exs_b"]
    assert all(e["accredited"] is False for e in body["examinations"])


def test_privacy_export_and_erasure_cover_sittings_and_promotions(x: X) -> None:
    _ready(x, OBJ_A, OBJ_B, OBJ_C, OBJ_E)
    _pass(x)
    _pass(x, "science")
    privacy = x.app.state.privacy_service
    learning = next(s for s in privacy._stores if s.name == "learning")
    assert {"learning.exam_sitting", "learning.grade_promotion"} <= set(learning.covers())
    exported = learning.export(x.fam.student_ref)
    assert len(exported["exam_sittings"]) == 2 and len(exported["grade_promotions"]) == 1
    _secret_free(exported["exam_sittings"])
    remaining = learning.remaining(x.fam.student_ref)
    assert (remaining["exam_sitting"], remaining["grade_promotion"]) == (2, 1)
    erased = learning.erase(x.fam.student_ref, RetainedSet())
    assert (erased["exam_sitting"], erased["grade_promotion"]) == (2, 1)
    remaining = learning.remaining(x.fam.student_ref)
    assert (remaining["exam_sitting"], remaining["grade_promotion"]) == (0, 0)
