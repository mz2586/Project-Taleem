"""The school as ONE product, without a browser: the cross-role journey over the composed app.

The same flow the Playwright suite (``apps/web/e2e``) drives through the UI, here through the HTTP
API in-process (``TestClient``) so it runs in the normal pytest gate:

1. **Guardian** signs in and sees the demo child; enrols a new synthetic child, whose sign-in is
   refused until consent is given, then allowed.
2. **Learner** signs in by family code + PIN; studies a chosen lesson with the deterministic AI
   Teacher (``:explain`` is grounded and non-generative, ``:ask`` quotes the lesson) and answers
   every practice item.
3. **Homework**: a written answer carrying a phone number and an email is stored without them and
   the response says so (``contact_details_removed``).
4. **Unit check**: finishing that lesson opens the unit check; it is sat and scored.
5. **Guardian progress** reflects the new work.
6. **Studio**: an author's title-only draft is refused for review; a complete draft is submitted;
   the author cannot approve it; a subject expert approves the stage.
7. **Safeguarding**: a child's concern is visible to the safeguarding lead only.

Synthetic data only: the reserved ``@example.org`` demo cohort (``tools/demo_cohort.py``) in a
temporary SQLite database, plus synthetic staff accounts and one synthetic Studio draft.
"""

from __future__ import annotations

import copy
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taleem_core.auth.jwt_verifier import sign_hs256
from taleem_core.contexts.curriculum_studio.adapters.persistence import unit_of_work
from taleem_core.contexts.curriculum_studio.application.service import (
    CurriculumStudioService,
)
from taleem_core.contexts.curriculum_studio.domain.content import Locale, LocalizedText
from taleem_core.contexts.identity.domain.credentials import SecretHasher
from taleem_core.main import create_app
from taleem_core.platform.config import Settings
from taleem_core.tools import demo_cohort as ds

_SECRET = "e2e-journey-test-jwt-secret-0123456789abcdef"  # noqa: S105 (test fixture)
GUARDIAN_PASS = "synthetic journey guardian passphrase 7719"  # noqa: S105 (synthetic)
LEARNER_PIN = "4826"
NEW_CHILD = "Journey Child (synthetic)"
NEW_CHILD_PIN = "5831"
CHOSEN_LESSON = "MATH-G4-GE-01"  # the one math lesson the seed leaves unfinished
MATH_UNIT = "math._unplaced"
DRAFT_ID = "E2E-SYNTHETIC-STUDIO-REVIEW-01"
HASHER = SecretHasher(iterations=1_000)
STAFF = {
    "subject_author": (
        "journey.author@example.org",
        "synthetic journey author passphrase 5150",
    ),
    "subject_expert": (
        "journey.expert@example.org",
        "synthetic journey expert passphrase 6261",
    ),
    "safeguarding_lead": (
        "journey.lead@example.org",
        "synthetic journey lead passphrase 7372",
    ),
}


def _h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@dataclass
class Journey:
    client: TestClient
    family_code: str
    guardian: dict[str, str]
    learner: dict[str, str]
    student_ref: str
    staff: dict[str, dict[str, str]]
    notes: dict[str, Any] = field(default_factory=dict)


def _complete_draft(lesson_id: str) -> Any:
    """A complete synthetic draft: the demo seeder's merged Grade 4 lesson, renamed, unpublished."""
    _, merged = ds.merged_lessons(("MATH-G4-NB-01",))
    lesson = copy.deepcopy(ds.demo_lesson(merged["MATH-G4-NB-01"], "MATH-G4-NB-01"))
    lesson.lesson_id = lesson_id
    lesson.title = LocalizedText(
        text={
            Locale.UR: "[مصنوعی] جائزے کا سبق",
            Locale.EN: "[synthetic] Lesson for review",
        }
    )
    lesson.metadata.chapter_key = ""
    lesson.metadata.topic_key = ""
    return lesson


@pytest.fixture(scope="module")
def journey(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Journey]:
    url = f"sqlite:///{tmp_path_factory.mktemp('journey') / 'taleem.db'}"
    secrets = ds.DemoSecrets(guardian_passphrase=GUARDIAN_PASS, learner_pin=LEARNER_PIN)
    ds.seed_demo(url, secrets, env={}, hasher=HASHER)
    app = create_app(Settings(database_url=url, kdf_iterations=1_000, jwt_dev_secret=_SECRET))
    with TestClient(app) as client:
        with unit_of_work(app.state.studio_session_factory) as uow:
            CurriculumStudioService(uow.lessons, uow.publish, on_commit=uow.commit).create(
                _complete_draft(DRAFT_ID)
            )
        system = _h(
            sign_hs256({"sub": "ops", "role": "system", "exp": int(time.time()) + 600}, _SECRET)
        )
        staff: dict[str, dict[str, str]] = {}
        for role, (email, passphrase) in STAFF.items():
            made = client.post(
                "/v1/identity/staff",
                json={
                    "email": email,
                    "passphrase": passphrase,
                    "displayName": role,
                    "role": role,
                },
                headers=system,
            )
            assert made.status_code == 201, made.text
            signed = client.post(
                "/v1/identity/staff:signin",
                json={"email": email, "passphrase": passphrase},
            )
            assert signed.status_code == 200, signed.text
            staff[role] = _h(signed.json()["session"]["access_token"])

        g = client.post(
            "/v1/identity/guardians:signin",
            json={"email": ds.GUARDIAN_EMAIL, "passphrase": GUARDIAN_PASS},
        )
        assert g.status_code == 200, g.text
        family_code = str(g.json()["guardian"]["family_code"])
        learner = _learner_signin(client, family_code, ds.LEARNER_NAME, LEARNER_PIN)
        assert learner.status_code == 200, learner.text
        yield Journey(
            client=client,
            family_code=family_code,
            guardian=_h(g.json()["session"]["access_token"]),
            learner=_h(learner.json()["session"]["access_token"]),
            student_ref=str(learner.json()["learner"]["student_ref"]),
            staff=staff,
        )


def _learner_signin(c: TestClient, family_code: str, name: str, pin: str) -> Any:
    return c.post(
        "/v1/identity/learners:signin",
        json={
            "familyCode": family_code,
            "displayName": name,
            "pin": pin,
            "deviceId": "e2e-dev",
        },
    )


def _fitting_answer(item: dict[str, Any]) -> dict[str, Any]:
    """Any answer that fits the item's kind (right or wrong does not matter to the journey)."""
    kind = item["kind"]
    options = item.get("options") or []
    if kind == "choose":
        return {"option": 0}
    if kind == "fill":
        return {"text": "3"}
    if kind == "order":
        return {"order": list(range(len(options)))}
    left = int(item.get("left_count") or 1)
    right = max(len(options) - left, 1)
    return {"pairs": [[i, left + (i % right)] for i in range(left)]}


def _math_unit(j: Journey) -> dict[str, Any]:
    path = j.client.get(f"/v1/learning/students/{j.student_ref}/path", headers=j.learner)
    assert path.status_code == 200, path.text
    units = [u for s in path.json()["subjects"] for u in s["units"]]
    return next(u for u in units if u["unit_key"] == MATH_UNIT)


def _study_chosen_lesson(j: Journey) -> dict[str, Any]:
    """One learning session on the chosen lesson, every practice item answered once."""
    if "lesson" in j.notes:
        return dict(j.notes["lesson"])
    c, base = j.client, "/v1/learning/sessions"
    started = c.post(base, json={"student_ref": j.student_ref}, headers=j.learner)
    assert started.status_code == 201, started.text
    sid = started.json()["session_id"]
    taught = c.post(
        f"{base}/{sid}:teach",
        json={"objective_code": CHOSEN_LESSON, "learner_chosen": True},
        headers=j.learner,
    )
    assert taught.status_code == 200, taught.text
    explained = c.post(
        f"{base}/{sid}:explain",
        json={"objective_code": CHOSEN_LESSON, "locale": "en"},
        headers=j.learner,
    )
    asked = c.post(
        f"{base}/{sid}:ask",
        json={"objective_code": CHOSEN_LESSON, "intent": "recap", "locale": "en"},
        headers=j.learner,
    )
    outcomes = []
    for item in taught.json()["items"]:
        answered = c.post(
            f"{base}/{sid}:answer",
            json={
                "objective_code": CHOSEN_LESSON,
                "item_ref": item["item_ref"],
                **_fitting_answer(item),
            },
            headers=j.learner,
        )
        assert answered.status_code == 200, answered.text
        outcomes.append(answered.json()["outcome"])
    ended = c.post(f"{base}/{sid}:end", headers=j.learner)
    assert ended.status_code == 200, ended.text
    j.notes["lesson"] = {
        "items": taught.json()["items"],
        "explain": explained,
        "ask": asked,
        "outcomes": outcomes,
    }
    return dict(j.notes["lesson"])


# ------------------------------------------------------------------------------------ guardian


def test_guardian_sees_the_demo_child(journey: Journey) -> None:
    dash = journey.client.get("/v1/guardian/dashboard", headers=journey.guardian)
    assert dash.status_code == 200, dash.text
    refs = [child["student_ref"] for child in dash.json()["children"]]
    assert journey.student_ref in refs


def test_consent_gates_a_new_childs_sign_in(journey: Journey) -> None:
    c = journey.client
    enrol = c.post(
        "/v1/identity/learners",
        json={"displayName": NEW_CHILD, "pin": NEW_CHILD_PIN, "gradeLevel": 4},
        headers=journey.guardian,
    )
    assert enrol.status_code == 201, enrol.text
    ref = str(enrol.json()["student_ref"])

    refused = _learner_signin(c, journey.family_code, NEW_CHILD, NEW_CHILD_PIN)
    assert refused.status_code in (401, 403), refused.text  # no consent, no sign-in

    consent = c.post(
        "/v1/identity/consents",
        json={
            "studentRef": ref,
            "scopes": ["learning_data"],
            "attestation": "I agree.",
        },
        headers=journey.guardian,
    )
    assert consent.status_code == 200, consent.text
    assert _learner_signin(c, journey.family_code, NEW_CHILD, NEW_CHILD_PIN).status_code == 200


# ------------------------------------------------------------------------------------- learner


def test_lesson_with_the_deterministic_ai_teacher(journey: Journey) -> None:
    lesson = _study_chosen_lesson(journey)
    explained = lesson["explain"]
    assert explained.status_code == 200, explained.text
    body = explained.json()
    assert body["utterances"], "the AI Teacher explained the lesson"
    assert body["guardrail"]["grounded"] is True
    assert body["guardrail"]["generative"] is False  # no LLM: re-explained from the lesson only
    assert body["guardrail"]["reveals_answer"] is False

    asked = lesson["ask"]
    assert asked.status_code == 200, asked.text
    assert asked.json()["outcome"] == "answered"
    assert asked.json()["grounded"] is True and asked.json()["generative"] is False
    assert asked.json()["answer"], "the answer is quoted from the lesson"

    assert lesson["items"], "the lesson has practice items"
    assert len(lesson["outcomes"]) == len(lesson["items"])
    assert set(lesson["outcomes"]) <= {"correct", "incorrect", "partial"}


def test_homework_does_not_store_contact_details(journey: Journey) -> None:
    c, ref = journey.client, journey.student_ref
    hw = c.get(f"/v1/school/learners/{ref}/homework", headers=journey.learner)
    assert hw.status_code == 200, hw.text
    open_items = [
        (a, item)
        for a in hw.json()["assignments"]
        if a["source"] == "assignment"
        for item in a["items"]
        if item["state"] == "not_started"
    ]
    assert open_items, "the seed leaves class homework to do"
    assignment, item = open_items[0]
    sent = c.post(
        f"/v1/school/learners/{ref}/homework/{assignment['assignment_id']}"
        f"/items/{item['item_ref']}:submit",
        json={"text": "Patterns repeat. Call me on 0300 1234567 or mail kid@example.com please."},
        headers=journey.learner,
    )
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert set(body["contact_details_removed"]) == {"phone", "email"}
    stored = body["submission"]["text"]
    assert "1234567" not in stored and "kid@example.com" not in stored
    assert stored.startswith("Patterns repeat.")


def test_unit_check_opens_after_the_lesson_and_is_scored(journey: Journey) -> None:
    _study_chosen_lesson(journey)
    unit = _math_unit(journey)
    assert unit["state"] == "ready_for_check"
    assert unit["check"]["available"] is True

    c = journey.client
    checks = f"/v1/learning/students/{journey.student_ref}/units/{MATH_UNIT}/checks"
    started = c.post(checks, headers=journey.learner)
    assert started.status_code == 201, started.text
    sitting = started.json()
    sid, item = sitting["sitting_id"], sitting["item"]
    for _ in range(int(sitting["total"])):
        assert item is not None
        answered = c.post(
            f"{checks}/{sid}:answer",
            json={"item_ref": item["item_ref"], **_fitting_answer(item)},
            headers=journey.learner,
        )
        assert answered.status_code == 200, answered.text
        assert answered.json()["accepted"] is True
        item = answered.json()["next_item"]
    finished = c.post(f"{checks}/{sid}:finish", headers=journey.learner)
    assert finished.status_code == 200, finished.text
    result = finished.json()
    assert result["status"] in ("passed", "failed")  # the sitting is scored either way
    assert result["score_percent"] is not None and result["total"] == sitting["total"]
    assert result["passed"] is (result["status"] == "passed")
    assert _math_unit(journey)["check"]["last_sitting_id"] == sid


def test_examinations_are_internal_and_open_once_practice_is_done(journey: Journey) -> None:
    c, base = journey.client, f"/v1/learning/students/{journey.student_ref}/exams"
    _study_chosen_lesson(journey)  # every math lesson's practice is now done
    overview = c.get(base, headers=journey.learner)
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["accredited"] is False and body["online_only"] is True
    status = {s["subject_key"]: s["status"] for s in body["subjects"]}
    assert status["math"] == "available"
    assert status["science"] == "not_ready"  # a subject whose practice is unfinished stays closed
    assert c.post(f"{base}/science/sittings", headers=journey.learner).status_code >= 400

    started = c.post(f"{base}/math/sittings", headers=journey.learner)
    assert started.status_code == 201, started.text
    sitting = started.json()
    sid, item = sitting["sitting_id"], sitting["item"]
    for _ in range(int(sitting["total"])):
        assert item is not None
        answered = c.post(
            f"{base}/math/sittings/{sid}:answer",
            json={"item_ref": item["item_ref"], **_fitting_answer(item)},
            headers=journey.learner,
        )
        assert answered.status_code == 200, answered.text
        item = answered.json()["next_item"]
    assert item is None
    submitted = c.post(f"{base}/math/sittings/{sid}:submit", headers=journey.learner)
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["score_percent"] is not None and result["total"] == sitting["total"]
    after = {s["subject_key"]: s for s in c.get(base, headers=journey.learner).json()["subjects"]}
    assert after["math"]["status"] in ("passed", "retake_later")
    assert after["math"]["last_sitting_id"] == sid


def test_grade_placement_runs_every_subject_to_a_starting_point(journey: Journey) -> None:
    c, url = journey.client, f"/v1/learning/students/{journey.student_ref}/grade-placement"
    assert c.get(url, headers=journey.learner).json()["status"] == "not_started"
    started = c.post(url, json={"mode": "standard"}, headers=journey.learner)
    assert started.status_code == 201, started.text
    state = started.json()
    pid, asked = state["placement_id"], 0
    while state["status"] == "in_progress":
        item = state["next_item"]
        assert item is not None and asked < 200, "placement never stopped asking"
        answered = c.post(
            f"{url}/{pid}:answer",
            json={"item_ref": item["item_ref"], **_fitting_answer(item)},
            headers=journey.learner,
        )
        assert answered.status_code == 200, answered.text
        state, asked = answered.json(), asked + 1
    assert state["status"] == "completed" and asked > 0
    assert state["subjects"] and all(s.get("done", True) for s in state["subjects"])


def test_offline_curriculum_packages_cover_the_learners_grade(journey: Journey) -> None:
    listed = journey.client.get("/v1/offline/curriculum", headers=journey.learner)
    assert listed.status_code == 200, listed.text
    packages = listed.json()["packages"]
    g4 = {p["subject"] for p in packages if p["grade"] == "G4"}
    assert {"math", "science", "urdu"} <= g4
    assert all(p["content_hash"] and p["totals"]["lesson_count"] > 0 for p in packages)


def test_guardian_progress_reflects_the_new_work(journey: Journey) -> None:
    _study_chosen_lesson(journey)
    child = journey.client.get(
        f"/v1/guardian/children/{journey.student_ref}", headers=journey.guardian
    )
    assert child.status_code == 200, child.text
    overview = child.json()["progress_overview"]
    # 103 seeded answers + 12 placement answers + this run's practice.
    assert overview["total_attempts"] > 115
    assert CHOSEN_LESSON in overview["objective_mastery"]


# -------------------------------------------------------------------------------------- studio


def test_studio_author_submits_and_a_different_reviewer_approves(
    journey: Journey,
) -> None:
    c = journey.client
    author, expert = journey.staff["subject_author"], journey.staff["subject_expert"]

    # A title-only draft from the create form is honestly not submittable.
    created = c.post(
        "/v1/studio/lessons",
        json={
            "lesson_id": "E2E-JOURNEY-TITLE-ONLY",
            "title": {"en": "[synthetic] Title only"},
            "grade": "G4",
            "subject": "math",
            "learning_outcomes": ["MATH-G4-NB-01"],
            "provenance": {"aligned_slo_codes": ["MATH-G4-NB-01"]},
        },
        headers=author,
    )
    assert created.status_code == 201, created.text
    refused = c.post("/v1/studio/lessons/E2E-JOURNEY-TITLE-ONLY:submit", json={}, headers=author)
    assert refused.status_code == 422, refused.text

    # The complete draft goes to review; its author cannot also review it.
    validated = c.post(f"/v1/studio/lessons/{DRAFT_ID}:validate", headers=author)
    assert validated.status_code == 200 and validated.json()["ok"] is True, validated.text
    submitted = c.post(
        f"/v1/studio/lessons/{DRAFT_ID}:submit",
        json={"note": "synthetic"},
        headers=author,
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["state"] == "subject_expert"
    self_review = c.post(
        f"/v1/studio/lessons/{DRAFT_ID}:review",
        json={"action": "approve", "note": "approving my own work"},
        headers=author,
    )
    assert self_review.status_code in (403, 422), self_review.text

    approved = c.post(
        f"/v1/studio/lessons/{DRAFT_ID}:review",
        json={"action": "approve", "note": "synthetic review: checked against the SLO"},
        headers=expert,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["state"] == "educational_qa"


# -------------------------------------------------------------------------------- safeguarding


def test_a_childs_concern_reaches_the_safeguarding_lead_only(journey: Journey) -> None:
    c = journey.client
    raised = c.post(
        "/v1/safeguarding/concerns",
        json={"category": "bullying"},
        headers=journey.learner,
    )
    assert raised.status_code == 201, raised.text
    assert raised.json()["received"] is True

    queue = c.get("/v1/safeguarding/queue", headers=journey.staff["safeguarding_lead"])
    assert queue.status_code == 200, queue.text
    mine = [
        x
        for x in queue.json()["concerns"]
        if x["subject_ref"] == journey.student_ref and x["category"] == "bullying"
    ]
    assert mine and mine[0]["raised_by_role"] == "student" and mine[0]["status"] == "open"

    for who in (journey.learner, journey.guardian, journey.staff["subject_author"]):
        assert c.get("/v1/safeguarding/queue", headers=who).status_code == 403
