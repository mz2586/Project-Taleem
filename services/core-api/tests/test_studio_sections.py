"""Completing a draft through the Studio API: list sections, audio refs and the AI teaching object.

A draft created through the API used to be impossible to submit: nothing could add diagrams,
activities or practice questions to it. These tests drive a draft from creation to submission
through the API only, and pin the rules on the way: every auto-graded item kind the scorer
supports, answer keys checked on save (and never echoed back), diagrams that must be registered,
clean assets, author-only and own-draft-only edits, If-Match, and nothing auto-approved.
"""

from __future__ import annotations

import base64
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taleem_core.auth.jwt_verifier import sign_hs256
from taleem_core.contexts.curriculum_studio.application.repository import (
    InMemoryLessonRepository,
    RecordingPublishPort,
)
from taleem_core.contexts.curriculum_studio.application.service import (
    CurriculumStudioService,
    StudioError,
    StudioForbiddenError,
)
from taleem_core.contexts.curriculum_studio.domain import authoring
from taleem_core.contexts.curriculum_studio.domain.assessment import (
    AssessmentItem,
    Competency,
    ItemType,
)
from taleem_core.contexts.curriculum_studio.domain.content import Hint, LocalizedText, MediaRef
from taleem_core.main import create_app
from taleem_core.platform.config import Settings
from tests.studio_helpers import loc, make_valid_lesson

_SECRET = "dev-only-not-secret"  # noqa: S105 (local-env dev secret)
SLO = "MATH-G4-NB-01"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle r="4"/></svg>'
MP3 = b"ID3" + b"\x00" * 64
ANSWER_FIELDS = ("answer_key", "accepted_variants", "auto_marking_guidance")


def _auth(role: str, sub: str) -> dict[str, str]:
    token = sign_hs256({"sub": sub, "role": role, "exp": int(time.time()) + 3600}, _SECRET)
    return {"Authorization": f"Bearer {token}"}


AUTHOR = _auth("subject_author", "staff-author-7")
OTHER_AUTHOR = _auth("subject_author", "staff-author-8")
EXPERT = _auth("subject_expert", "staff-se-7")


def t(ur: str, en: str) -> dict[str, str]:
    return {"ur": ur, "en": en}


def _client() -> TestClient:
    return TestClient(create_app(Settings(database_url="")))


def _create(c: TestClient, lesson_id: str = "UI-1") -> None:
    r = c.post(
        "/v1/studio/lessons",
        json={
            "lesson_id": lesson_id,
            "title": {"en": "Big numbers"},
            "grade": "G4",
            "subject": "math",
            "curriculum_pack": "PK-NCP",
            "learning_outcomes": [SLO],
            "provenance": {"aligned_slo_codes": [SLO]},
        },
        headers=AUTHOR,
    )
    assert r.status_code == 201, r.text


def _etag(c: TestClient, lesson_id: str = "UI-1") -> str:
    return str(c.get(f"/v1/studio/lessons/{lesson_id}", headers=AUTHOR).headers["ETag"])


def _add(
    c: TestClient,
    section: str,
    body: dict[str, Any],
    lesson_id: str = "UI-1",
    who: dict[str, str] | None = None,
) -> Any:
    headers = {**(who or AUTHOR), "If-Match": _etag(c, lesson_id)}
    return c.post(f"/v1/studio/lessons/{lesson_id}/sections/{section}", json=body, headers=headers)


def _register(c: TestClient, kind: str, mime: str, data: bytes) -> dict[str, Any]:
    r = c.post(
        "/v1/studio/media",
        json={
            "kind": kind,
            "mime": mime,
            "content_base64": base64.b64encode(data).decode(),
            "origin": "authored",
            "license": "Taleem original",
            "alt_text": t("ایک دائرہ", "A circle") if kind != "audio" else {},
        },
        headers=AUTHOR,
    )
    assert r.status_code in (200, 201), r.text
    return dict(r.json())


def _item(kind: str, **over: Any) -> dict[str, Any]:
    """One item of each kind the learner scorer supports (ITEM_INTERACTION_CONTRACT §1)."""
    base: dict[str, Any] = {"objective_ref": SLO, "competency": "application"}
    if kind == "mcq":
        base |= {
            "type": "mcq",
            "stem": t("سب سے بڑا عدد کون سا ہے؟", "Which number is biggest?"),
            "options": [t("۱۲", "12"), t("۴۵", "45"), t("۳۰", "30")],
            "answer_key": {"correct_option": 1},
        }
    elif kind == "true_false":
        base |= {
            "type": "true_false",
            "stem": t("۱۰۰ بڑا ہے ۹۹ سے۔", "100 is bigger than 99."),
            "options": [t("درست", "True"), t("غلط", "False")],
            "answer_key": {"correct_option": 0},
        }
    elif kind == "fill":
        base |= {
            "type": "fill_blank",
            "stem": t("۴۰ کے بعد کیا آتا ہے؟", "What comes after 40?"),
            "answer_key": {"answer": "41"},
            "accepted_variants": ["forty-one"],
        }
    elif kind == "order":
        base |= {
            "type": "ordering",
            "stem": t("چھوٹے سے بڑا ترتیب دیں۔", "Order from smallest."),
            "options": [t("۳۰", "30"), t("۱۰", "10"), t("۲۰", "20")],
            "answer_key": {"order": [1, 2, 0]},
        }
    elif kind == "match":
        base |= {
            "type": "matching",
            "stem": t("جوڑے بنائیں۔", "Match them."),
            "options": [t("دس", "ten"), t("بیس", "twenty"), t("۲۰", "20"), t("۱۰", "10")],
            "answer_key": {"left_count": 2, "pairs": [[0, 3], [1, 2]]},
        }
    elif kind == "sort":
        base |= {
            "type": "interactive",
            "stem": t("جفت اور طاق الگ کریں۔", "Sort even and odd."),
            "options": [t("۲", "2"), t("۳", "3"), t("۴", "4"), t("جفت", "even"), t("طاق", "odd")],
            "answer_key": {"mode": "sort", "left_count": 3, "pairs": [[0, 3], [1, 4], [2, 3]]},
        }
    return base | over


def _answer_fields(value: Any) -> list[str]:
    if isinstance(value, dict):
        found = [k for k in value if k in ANSWER_FIELDS]
        return found + [x for v in value.values() for x in _answer_fields(v)]
    if isinstance(value, list):
        return [x for v in value for x in _answer_fields(v)]
    return []


def _complete(c: TestClient, lesson_id: str = "UI-1") -> None:
    """Fill every section the gates require, through the API only."""
    diagram = _register(c, "diagram", "image/svg+xml", SVG)
    audio = _register(c, "audio", "audio/mpeg", MP3)
    prose = {
        name: t(f"{name} کا متن۔", f"Text for {name}.")
        for name in (
            "description",
            "teacher_script",
            "revision_notes",
            "summary",
            "parent_notes",
            "mentor_notes",
            "accessibility_notes",
        )
    }
    r = c.patch(
        f"/v1/studio/lessons/{lesson_id}",
        json={
            "title": t("بڑے اعداد", "Big numbers"),
            **prose,
            "student_explanation": t(
                "ہم بڑے اعداد پڑھتے ہیں۔ دس دس کا گروہ۔", "We read big numbers."
            ),
            "audio": {"student_explanation": {"ur": audio["storage_key"]}},
            "keywords": ["numbers"],
            "offline_package": f"pkg/{lesson_id}",
            "ai_teaching": {
                "learning_goals": [SLO],
                "teaching_strategy": "concrete first",
                "questioning_strategy": "socratic",
                "hint_policy": "graduated; never answer-first",
                "escalation_rules": ["distress -> mentor"],
                "forbidden_behaviours": ["give the answer"],
            },
        },
        headers={**AUTHOR, "If-Match": _etag(c, lesson_id)},
    )
    assert r.status_code == 200, r.text
    steps = [
        ("visual_concepts", {"media_id": diagram["id"]}),
        ("interactive_activities", _item("sort")),
        ("practice_questions", _item("mcq")),
        ("practice_questions", _item("fill")),
        ("practice_questions", _item("order")),
        ("practice_questions", _item("match")),
        ("homework", _item("true_false")),
        ("hints", {"trigger": "first_wrong", "hint": t("دہائیاں گنیں۔", "Count the tens.")}),
        (
            "common_misconceptions",
            {
                "misconception": t("لمبا عدد بڑا", "longer is bigger"),
                "correction": t("قدر", "value"),
            },
        ),
        ("adaptive_remediation", {"signal": "miss:place-value", "remediation_ref": "MATH-G3-N-01"}),
    ]
    for section, body in steps:
        r = _add(c, section, body, lesson_id)
        assert r.status_code == 200, (section, r.text)


# ------------------------------------------------------------------------------ the journey


def test_a_draft_created_through_the_api_can_be_completed_and_submitted() -> None:
    c = _client()
    _create(c)
    v = c.post("/v1/studio/lessons/UI-1:validate", headers=AUTHOR).json()
    assert not v["ok"]
    _complete(c)
    v = c.post("/v1/studio/lessons/UI-1:validate", headers=AUTHOR).json()
    assert v["ok"], v
    lesson = c.get("/v1/studio/lessons/UI-1", headers=AUTHOR).json()
    assert lesson["state"] == "draft"
    assert len(lesson["practice_questions"]) == 4
    assert lesson["visual_concepts"][0]["kind"] == "diagram"
    # The diagram's alt text came from its registration (the author left it empty).
    assert lesson["visual_concepts"][0]["alt_text"]["text"] == t("ایک دائرہ", "A circle")
    assert _answer_fields(lesson) == []  # authors never read answer keys back
    r = c.post("/v1/studio/lessons/UI-1:submit", json={"note": "ready"}, headers=AUTHOR)
    assert r.status_code == 200, r.text
    # Submitted into human review; nothing is approved or published by completing a draft.
    assert r.json()["state"] == "subject_expert"
    assert {g["mode"] for g in r.json()["gates"]} == {"auto"}
    # The reviewer sees the keys the author wrote.
    seen = c.get("/v1/studio/lessons/UI-1", headers=EXPERT).json()
    assert seen["practice_questions"][1]["answer_key"] == {"answer": "41"}
    assert seen["interactive_activities"][0]["answer_key"]["mode"] == "sort"


# ------------------------------------------------------------------------- item and entry rules


@pytest.mark.parametrize(
    ("section", "body", "fragment"),
    [
        ("practice_questions", _item("mcq", answer_key={}), "correct_option"),
        ("practice_questions", _item("mcq", answer_key={"correct_option": 9}), "index an option"),
        ("practice_questions", _item("fill", answer_key={"answer": " "}), "non-empty"),
        ("practice_questions", _item("order", answer_key={"order": [0, 0, 1]}), "permutation"),
        (
            "practice_questions",
            _item("match", answer_key={"left_count": 2, "pairs": [[0, 2], [1, 2]]}),
            "used once",
        ),
        (
            "interactive_activities",
            _item("sort", answer_key={"mode": "sort", "left_count": 3, "pairs": [[0, 3]]}),
            "exactly once",
        ),
        ("homework", _item("true_false", options=[t("درست", "True")]), "exactly 2"),
        ("practice_questions", _item("mcq", stem={"en": "  "}), "stem"),
        ("visual_concepts", {"media_id": "media/diagram/not-registered.svg"}, "registered"),
        ("hints", {"hint": {"en": ""}}, "hint needs text"),
    ],
)
def test_entries_breaking_a_rule_are_refused_on_save(
    section: str, body: dict[str, Any], fragment: str
) -> None:
    c = _client()
    _create(c)
    r = _add(c, section, body)
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "STUDIO_RULE_VIOLATION"
    assert fragment in r.json()["detail"]


@pytest.mark.parametrize(
    ("section", "body", "status", "code"),
    [
        ("practice_questions", _item("mcq", stem={"fr": "Quel?"}), 422, "BAD_LOCALE"),
        ("practice_questions", _item("mcq", type="essay"), 422, "BAD_SECTION_ENTRY"),
        ("practice_questions", {**_item("mcq"), "secret": 1}, 422, "BAD_SECTION_ENTRY"),
        ("adaptive_remediation", {"signal": "x"}, 422, "BAD_SECTION_ENTRY"),
        ("vocabulary_cards", {"x": 1}, 404, None),
    ],
)
def test_malformed_entries_are_refused(
    section: str, body: dict[str, Any], status: int, code: str | None
) -> None:
    c = _client()
    _create(c)
    r = _add(c, section, body)
    assert r.status_code == status, r.text
    if code:
        assert r.json()["code"] == code


def test_item_ids_are_generated_and_must_be_unique() -> None:
    c = _client()
    _create(c)
    first = _add(c, "practice_questions", _item("mcq")).json()["practice_questions"][0]
    assert first["item_id"].startswith("pq-")
    assert _add(c, "homework", _item("fill", item_id="hw-1")).status_code == 200
    dup = _add(c, "practice_questions", _item("mcq", item_id="hw-1"))
    assert dup.status_code == 422 and "already used" in dup.json()["detail"]


def test_replace_keeps_the_hidden_answer_key_unless_a_new_one_is_sent() -> None:
    c = _client()
    _create(c)
    _add(c, "practice_questions", _item("order"))
    url = "/v1/studio/lessons/UI-1/sections/practice_questions/0"
    reworded = {k: v for k, v in _item("order").items() if k != "answer_key"}
    reworded["stem"] = t("ترتیب دیں۔", "Put in order.")
    r = c.put(url, json=reworded, headers={**AUTHOR, "If-Match": _etag(c)})
    assert r.status_code == 200, r.text
    assert _answer_fields(r.json()) == []
    seen = c.get("/v1/studio/lessons/UI-1", headers=EXPERT).json()["practice_questions"][0]
    assert seen["stem"]["text"]["en"] == "Put in order."
    assert seen["answer_key"] == {"order": [1, 2, 0]}
    # A kept key is still checked against the new options (here: one option fewer).
    short = {**reworded, "options": reworded["options"][:2]}
    r = c.put(url, json=short, headers={**AUTHOR, "If-Match": _etag(c)})
    assert r.status_code == 422 and "permutation" in r.json()["detail"]
    # A new key replaces it.
    r = c.put(
        url,
        json={**reworded, "answer_key": {"order": [0, 1, 2]}},
        headers={**AUTHOR, "If-Match": _etag(c)},
    )
    assert r.status_code == 200
    seen = c.get("/v1/studio/lessons/UI-1", headers=EXPERT).json()["practice_questions"][0]
    assert seen["answer_key"] == {"order": [0, 1, 2]}


def test_remove_and_index_bounds() -> None:
    c = _client()
    _create(c)
    _add(c, "hints", {"hint": t("سوچیں۔", "Think.")})
    url = "/v1/studio/lessons/UI-1/sections/hints"
    r = c.delete(f"{url}/3", headers={**AUTHOR, "If-Match": _etag(c)})
    assert r.status_code == 422 and "no entry 3" in r.json()["detail"]
    r = c.delete(f"{url}/0", headers={**AUTHOR, "If-Match": _etag(c)})
    assert r.status_code == 200 and r.json()["hints"] == []


# ------------------------------------------------------------------- who may edit, and when


def test_only_the_drafts_author_may_edit_it_and_reviewers_never() -> None:
    c = _client()
    _create(c)
    body = {"hint": t("سوچیں۔", "Think.")}
    r = _add(c, "hints", body, who=EXPERT)
    assert r.status_code == 403
    r = _add(c, "hints", body, who=OTHER_AUTHOR)
    assert r.status_code == 403 and "author" in r.json()["detail"]
    r = c.patch(
        "/v1/studio/lessons/UI-1",
        json={"keywords": ["x"]},
        headers={**OTHER_AUTHOR, "If-Match": _etag(c)},
    )
    assert r.status_code == 403
    assert _add(c, "hints", body).status_code == 200


def test_section_edits_need_if_match_and_a_draft() -> None:
    c = _client()
    _create(c)
    url = "/v1/studio/lessons/UI-1/sections/hints"
    body = {"hint": t("سوچیں۔", "Think.")}
    assert c.post(url, json=body, headers=AUTHOR).status_code == 428
    assert c.post(url, json=body, headers={**AUTHOR, "If-Match": '"old"'}).status_code == 412
    missing = "/v1/studio/lessons/nope/sections/hints"
    assert c.post(missing, json=body, headers={**AUTHOR, "If-Match": "x"}).status_code == 404
    _complete(c)
    assert c.post("/v1/studio/lessons/UI-1:submit", json={}, headers=AUTHOR).status_code == 200
    r = _add(c, "hints", body)
    assert r.status_code == 422 and "only draft" in r.json()["detail"]


def test_patch_sets_audio_refs_and_the_ai_teaching_object() -> None:
    c = _client()
    _create(c)
    r = c.patch(
        "/v1/studio/lessons/UI-1",
        json={
            "audio": {"student_explanation": {"ur": "media/audio/abc.mp3", "en": ""}},
            "ai_teaching": {"teaching_strategy": " concrete ", "escalation_rules": ["a", " "]},
        },
        headers={**AUTHOR, "If-Match": _etag(c)},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["student_explanation"]["audio_ref"] == {"ur": "media/audio/abc.mp3"}
    assert body["ai_teaching_object"]["teaching_strategy"] == "concrete"
    assert body["ai_teaching_object"]["escalation_rules"] == ["a"]
    for bad in ({"audio": {"keywords": {"ur": "x"}}}, {"audio": {"summary": {"fr": "x"}}}):
        r = c.patch("/v1/studio/lessons/UI-1", json=bad, headers={**AUTHOR, "If-Match": _etag(c)})
        assert r.status_code == 422, r.text


# ------------------------------------------------------------------------- service and domain


def _service() -> CurriculumStudioService:
    return CurriculumStudioService(InMemoryLessonRepository(), RecordingPublishPort())


def test_service_refuses_another_authors_edit_but_opens_unowned_drafts() -> None:
    svc = _service()
    owned = make_valid_lesson("S1")
    owned.metadata.author_subject = "staff-a"
    svc.create(owned)
    svc.create(make_valid_lesson("S2"))  # no recorded author (seeded/imported)
    hint = Hint(trigger="t", hint=loc("سوچو۔", "Think."))
    with pytest.raises(StudioForbiddenError):
        svc.add_section_entry("S1", "hints", hint, actor_subject="staff-b")
    svc.add_section_entry("S1", "hints", hint, actor_subject="staff-a")
    svc.add_section_entry("S2", "hints", hint, actor_subject="staff-b")
    with pytest.raises(StudioError, match="unknown section"):
        svc.add_section_entry("S2", "title", hint)
    with pytest.raises(StudioError, match="holds Hint"):
        svc.add_section_entry("S2", "hints", MediaRef(media_id="m1", kind="svg"))


def test_service_resolves_visuals_without_a_media_registry() -> None:
    svc = _service()
    svc.create(make_valid_lesson("S3"))
    lesson = svc.add_section_entry("S3", "visual_concepts", MediaRef(media_id="m1", kind=""))
    assert lesson.visual_concepts[-1].kind == "diagram"
    with pytest.raises(StudioError, match="not a registered"):
        svc.add_section_entry("S3", "visual_concepts", MediaRef(media_id="nope", kind=""))


def test_domain_item_rules_cover_every_scored_kind() -> None:
    def item(item_type: ItemType, options: int, key: dict[str, object]) -> AssessmentItem:
        return AssessmentItem(
            item_id="i",
            type=item_type,
            objective_ref=SLO,
            competency=Competency.KNOWLEDGE,
            stem=LocalizedText(text={"en": "Q"}),  # type: ignore[dict-item]
            options=[LocalizedText(text={"en": str(n)}) for n in range(options)],  # type: ignore[dict-item]
            answer_key=key,
        )

    assert authoring.item_errors(item(ItemType.MCQ, 3, {"correct_option": 2})) == []
    assert authoring.item_errors(item(ItemType.FILL_BLANK, 0, {"answer": "4"})) == []
    assert authoring.item_errors(item(ItemType.ORDERING, 2, {"order": [1, 0]})) == []
    match = {"left_count": 1, "pairs": [[0, 1]]}
    assert authoring.item_errors(item(ItemType.MATCHING, 2, match)) == []
    sort = {"mode": "sort", "left_count": 2, "pairs": [[0, 2], [1, 2]]}
    assert authoring.item_errors(item(ItemType.INTERACTIVE, 3, sort)) == []
    assert authoring.item_errors(item(ItemType.MCQ, 1, {"correct_option": 0}))
    assert authoring.item_errors(item(ItemType.MCQ, 3, {}))
