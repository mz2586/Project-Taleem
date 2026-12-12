"""Grade placement end to end on the composed app (GradePlacementService + router + 0030 table).

Covers: a learner placed across grades from published lessons (grade order from the pack, the
enrolment grade only aiming the first question), the per-subject result and the path seed
(starting unit, placed-out units), answer-key-free responses, idempotent answers, the wrong-item
and finished conflicts, early-years mode (assisted only; a guardian answering for their child is
recorded), the authorization matrix (learner self, linked guardian, everyone else denied), the
live consent gate on the guardian path, and privacy export / erasure of the new table.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from taleem_core.contexts.curriculum_studio.adapters.persistence import unit_of_work as cs_uow
from taleem_core.contexts.curriculum_studio.application.service import CurriculumStudioService
from taleem_core.contexts.curriculum_studio.domain.hierarchy import (
    Chapter,
    EducationSystem,
    Grade,
    Subject,
    Topic,
)
from taleem_core.contexts.curriculum_studio.domain.packs import default_pack
from taleem_core.contexts.learning.adapters.persistence.models import GradePlacementRow
from taleem_core.contexts.learning.domain.curriculum_view import SECRET_ITEM_FIELDS
from taleem_core.contexts.privacy.domain.policy import RetainedSet
from taleem_core.main import create_app
from taleem_core.platform.config import Settings
from tests.test_progression_api import _loc, make_lesson, publish
from tests.test_school_api import _SECRET, Family, _family, _h, _token

PACK = "PK-NCP"
# (grade, chapter, lesson key, objective) — math only; G5 has two units.
LESSONS = (
    ("G3", "u1", "GP-G3-A", "GP-G3-A"),
    ("G3", "u1", "GP-G3-B", "GP-G3-B"),
    ("G4", "u1", "GP-G4-A", "GP-G4-A"),
    ("G4", "u1", "GP-G4-B", "GP-G4-B"),
    ("G5", "u1", "GP-G5-A", "GP-G5-A"),
    ("G5", "u2", "GP-G5-B", "GP-G5-B"),
    ("G6", "u1", "GP-G6-A", "GP-G6-A"),
    ("G6", "u1", "GP-G6-B", "GP-G6-B"),
)
KNOWN = {"G3", "G4"}  # the synthetic learner knows G3, G4 and G5's first unit


def _hierarchy() -> EducationSystem:
    grades = sorted({g for g, *_ in LESSONS})
    return EducationSystem(
        system_id="",
        key=PACK,
        name="",
        grades=[
            Grade(
                grade_id="",
                key=g,
                subjects=[
                    Subject(
                        subject_id="",
                        key="math",
                        title=_loc("Mathematics"),
                        chapters=[
                            Chapter("", c, _loc(f"{g} {c}"), [Topic("", "t1", _loc("Topic"))])
                            for c in sorted({c for gg, c, *_ in LESSONS if gg == g})
                        ],
                    )
                ],
            )
            for g in grades
        ],
    )


@dataclass
class W:
    client: TestClient
    app: FastAPI
    fam: Family
    other: Family

    def url(self, fam: Family | None = None) -> str:
        return f"/v1/learning/students/{(fam or self.fam).student_ref}/grade-placement"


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
    yield W(client, app, _family(client, "gp@example.com"), _family(client, "gp2@example.com"))


def _knows(w: W, item_ref: str) -> bool:
    """The synthetic learner's truth: G3, G4 and the first unit of G5."""
    grade = item_ref.split("-")[1]
    return grade in KNOWN or item_ref.startswith("GP-G5-A")


def _secret_free(payload: Any) -> None:
    text = json.dumps(payload)
    for name in SECRET_ITEM_FIELDS:
        assert f'"{name}"' not in text, name
    assert '"correct"' not in json.dumps(payload.get("next_item") or {})


def _run(w: W, view: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    steps = 0
    while view["status"] == "in_progress":
        item = view["next_item"]
        assert item is not None and item["kind"] == "choose"
        _secret_free(view)
        option = 0 if _knows(w, item["item_ref"]) else 1  # option 0 is the key in every item
        res = w.client.post(
            f"{w.url()}/{view['placement_id']}:answer",
            json={"item_ref": item["item_ref"], "option": option},
            headers=headers,
        )
        assert res.status_code == 200, res.text
        assert res.json()["duplicate"] is False
        view = res.json()
        steps += 1
        assert steps <= 20
    return view


def test_unavailable_before_anything_is_published() -> None:
    app = create_app(Settings(database_url="", kdf_iterations=1_000, jwt_dev_secret=_SECRET))
    client = TestClient(app)
    fam = _family(client, "empty@example.com")
    url = f"/v1/learning/students/{fam.student_ref}/grade-placement"
    view = client.get(url, headers=fam.learner).json()
    assert view["status"] == "unavailable" and view["modes_available"] == []
    # The pack's order, not a hard-coded one (pack schema 2 starts at early childhood).
    assert view["grade_order"] == list(default_pack().grade_keys)
    res = client.post(url, json={"mode": "standard"}, headers=fam.learner)
    assert res.status_code == 409 and res.json()["code"] == "PLACEMENT_UNAVAILABLE"


def test_learner_is_placed_across_grades_and_the_path_is_seeded(w: W) -> None:
    before = w.client.get(w.url(), headers=w.fam.learner).json()
    assert before["status"] == "not_started"
    assert before["declared_grade_key"] == "G4"
    assert set(before["modes_available"]) == {"standard", "early_years"}
    assert before["subject_titles"]["math"]["en"] == "Mathematics"
    started = w.client.post(w.url(), json={"mode": "standard"}, headers=w.fam.learner)
    assert started.status_code == 201, started.text
    view = started.json()
    assert view["status"] == "in_progress" and view["resumed"] is False
    assert view["current_subject"] == "math" and view["subjects"][0]["done"] is False
    assert view["next_item"]["read_aloud"] is True and view["next_item"]["position"] == 1
    # The first question is aimed at the declared grade (G4), not at a fixed grade.
    assert view["next_item"]["item_ref"].split("-")[1] in ("G4", "G5")
    again = w.client.post(w.url(), json={"mode": "standard"}, headers=w.fam.learner)
    assert again.status_code == 200 and again.json()["resumed"] is True
    assert again.json()["placement_id"] == view["placement_id"]

    done = _run(w, view, w.fam.learner)
    assert done["status"] == "completed" and done["next_item"] is None
    (math,) = done["subjects"]
    assert math["grade_key"] == "G5" and math["unit_key"] in ("math.u1", "math.u2")
    assert 0 < math["confidence"] <= 1 and math["stop_reason"] in ("precision", "max_items")
    (seed,) = done["path_seed"]
    assert seed["grade_key"] == "G5" and seed["grade"] == 5
    assert seed["grade_title"]["en"] == "Grade 5"
    first = {"math.u1": "GP-G5-A", "math.u2": "GP-G5-B"}
    assert seed["start"]["unit_key"] == math["unit_key"]
    assert seed["start"]["lesson_id"] == first[math["unit_key"]]
    assert seed["start"]["reason"] == "placement"
    assert seed["placed_out"] == (["math.u1"] if math["unit_key"] == "math.u2" else [])
    _secret_free(done)
    # The stored responses: the item's tags and the outcome, never an answer key.
    with w.app.state.learning_session_factory() as s:
        row = s.get(GradePlacementRow, done["placement_id"])
        assert row is not None and row.status == "completed" and row.mode == "standard"
        assert all(r["by"] == "learner" for r in row.responses)
        assert all(set(r) >= {"grade_key", "unit_key", "objective_code"} for r in row.responses)
        assert not set(SECRET_ITEM_FIELDS) & {k for r in row.responses for k in r}
    # Re-reading gives the stored result; starting again starts a fresh placement.
    assert w.client.get(w.url(), headers=w.fam.learner).json()["path_seed"] == done["path_seed"]
    fresh = w.client.post(w.url(), json={"mode": "standard"}, headers=w.fam.learner)
    assert fresh.status_code == 201 and fresh.json()["placement_id"] != done["placement_id"]


def test_answers_are_idempotent_and_out_of_order_answers_conflict(w: W) -> None:
    view = w.client.post(w.url(), json={}, headers=w.fam.learner).json()
    pid, item = view["placement_id"], view["next_item"]["item_ref"]
    url = f"{w.url()}/{pid}:answer"
    first = w.client.post(url, json={"item_ref": item, "option": 0}, headers=w.fam.learner)
    assert first.status_code == 200 and first.json()["duplicate"] is False
    replay = w.client.post(url, json={"item_ref": item, "option": 1}, headers=w.fam.learner)
    assert replay.status_code == 200 and replay.json()["duplicate"] is True
    assert replay.json()["subjects"][0]["items_used"] == 1
    nxt = first.json()["next_item"]["item_ref"]
    other = next(
        ref for *_, key, _ in LESSONS if (ref := f"{key}-p1-one-of-four") not in (nxt, item)
    )
    wrong = w.client.post(url, json={"item_ref": other, "option": 0}, headers=w.fam.learner)
    assert wrong.status_code == 409 and wrong.json()["code"] == "PLACEMENT_ITEM_MISMATCH"
    kind = w.client.post(url, json={"item_ref": nxt, "text": "1/4"}, headers=w.fam.learner)
    assert kind.status_code == 422 and kind.json()["code"] == "ANSWER_KIND_MISMATCH"
    unknown = w.client.post(
        f"{w.url()}/gpl_nope:answer", json={"item_ref": nxt, "option": 0}, headers=w.fam.learner
    )
    assert unknown.status_code == 404
    done = _run(w, w.client.get(w.url(), headers=w.fam.learner).json(), w.fam.learner)
    late = w.client.post(
        f"{w.url()}/{done['placement_id']}:answer",
        json={"item_ref": "never-asked", "option": 0},
        headers=w.fam.learner,
    )
    assert late.status_code == 409 and late.json()["code"] == "PLACEMENT_COMPLETE"


def test_early_years_needs_a_grown_up_and_records_the_guardian_answering(w: W) -> None:
    alone = w.client.post(w.url(), json={"mode": "early_years"}, headers=w.fam.learner)
    assert alone.status_code == 422 and alone.json()["code"] == "ASSISTANCE_REQUIRED"
    started = w.client.post(
        w.url(), json={"mode": "early_years", "assisted": True}, headers=w.fam.guardian
    )
    assert started.status_code == 201, started.text
    view = started.json()
    assert view["mode"] == "early_years" and view["assisted"] is True
    assert view["subjects"][0]["max_items"] == 8
    # The guardian answers the first question for the child; the child (own token) the rest.
    item = view["next_item"]
    assert item["read_aloud"] is True
    res = w.client.post(
        f"{w.url()}/{view['placement_id']}:answer",
        json={"item_ref": item["item_ref"], "option": 0},
        headers=w.fam.guardian,
    )
    assert res.status_code == 200, res.text
    done = _run(w, res.json(), w.fam.learner)
    assert done["status"] == "completed"
    assert done["subjects"][0]["items_used"] <= 8
    with w.app.state.learning_session_factory() as s:
        row = s.get(GradePlacementRow, done["placement_id"])
        assert row is not None and row.assisted is True
        assert [r["by"] for r in row.responses][0] == "guardian"
        assert {r["by"] for r in row.responses[1:]} == {"learner"}
        # Early years: only items that can be read aloud / shown and answered by tapping.
        assert all({"oral", "picture"} & set(r["modalities"]) for r in row.responses)


# ------------------------------------------------------------------------- authorization


def _roles(w: W) -> dict[str, tuple[dict[str, str], int]]:
    """Each caller and the status they get on the first family's placement."""
    return {
        "learner (self)": (w.fam.learner, 200),
        "learner (other)": (w.other.learner, 403),
        "guardian (own child)": (w.fam.guardian, 200),
        "guardian (other child)": (w.other.guardian, 404),
        "teacher": (_h(_token("teacher", "t-1")), 403),
        "mentor": (_h(_token("mentor", "m-1")), 403),
        "system": (_h(_token("system", "ops")), 403),
        "subject_author": (_h(_token("subject_author", "a-1")), 403),
        "safeguarding_lead": (_h(_token("safeguarding_lead", "sg-1")), 403),
        "no token": ({}, 401),
    }


def test_authorization_matrix_read_start_answer(w: W) -> None:
    pid = w.client.post(w.url(), json={}, headers=w.fam.learner).json()["placement_id"]
    for name, (headers, expected) in _roles(w).items():
        read = w.client.get(w.url(), headers=headers)
        assert read.status_code == expected, (name, "read", read.text)
        start = w.client.post(w.url(), json={}, headers=headers)
        assert start.status_code == expected, (name, "start", start.text)
        answer = w.client.post(
            f"{w.url()}/{pid}:answer", json={"item_ref": "x", "option": 0}, headers=headers
        )
        # An allowed caller reaches the placement (409: "x" is not the current question).
        assert answer.status_code == (409 if expected == 200 else expected), (name, answer.text)


def test_guardian_path_follows_the_childs_live_consent(w: W) -> None:
    assert w.client.get(w.url(), headers=w.fam.guardian).status_code == 200
    withdrawn = w.client.post(
        "/v1/identity/consents:withdraw",
        json={"studentRef": w.fam.student_ref},
        headers=w.fam.guardian,
    )
    assert withdrawn.status_code in (200, 204), withdrawn.text
    for headers in (w.fam.guardian, w.fam.learner):
        res = w.client.get(w.url(), headers=headers)
        assert res.status_code == 403 and res.json()["code"] == "CONSENT_REQUIRED", res.text


# ------------------------------------------------------------------------------- privacy


def test_privacy_export_and_erasure_cover_grade_placements(w: W) -> None:
    done = _run(w, w.client.post(w.url(), json={}, headers=w.fam.learner).json(), w.fam.learner)
    learning = next(p for p in w.app.state.privacy_service._stores if p.name == "learning")
    assert "learning.grade_placement" in learning.covers()
    exported = learning.export(w.fam.student_ref)["grade_placements"]
    assert [r["placement_id"] for r in exported] == [done["placement_id"]]
    assert learning.remaining(w.fam.student_ref)["grade_placement"] == 1
    erased = learning.erase(w.fam.student_ref, RetainedSet())
    assert erased["grade_placement"] == 1
    with w.app.state.learning_session_factory() as s:
        count = s.scalar(
            select(func.count())
            .select_from(GradePlacementRow)
            .where(GradePlacementRow.student_ref == w.fam.student_ref)
        )
        assert count == 0
