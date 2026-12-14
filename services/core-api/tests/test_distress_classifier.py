"""The in-house distress classifier (FD-03 / FD-04 prerequisite) and its place in the screen.

The baseline is deterministic, offline and in-process (``domain/distress_baseline.py`` with
``distress_lexicon.json``). It runs beside the exact phrase list on every homework answer and typed
question; the union decides. ``escalate`` raises the same lead-only concern as a phrase match,
``review`` a T3 concern that changes nothing for the child, and a classifier failure never blocks
the child or drops a phrase-list match. Results and metrics carry ids and scores, never text.

Engineering baseline on SYNTHETIC data: not clinically validated (pending M-Safe).
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from taleem_core.contexts.safeguarding.adapters.persistence.models import (
    ConcernAuditRow,
    ConcernRow,
)
from taleem_core.contexts.safeguarding.domain.distress import (
    CONCERN_CATEGORY,
    Decision,
    DistressCategory,
    DistressResult,
    strongest_concern_category,
)
from taleem_core.contexts.safeguarding.domain.distress_baseline import (
    LexiconError,
    default_classifier,
    load_lexicon,
    parse_lexicon,
    skeleton,
    tokenize,
)
from taleem_core.contexts.safeguarding.domain.model import Category, Priority
from taleem_core.main import create_app
from taleem_core.platform.config import Settings
from taleem_core.platform.metrics import registry
from taleem_core.tools import distress_eval
from tests.sealed import plain
from tests.test_safeguarding_api import _lead
from tests.test_school_api import _SECRET, _family
from tests.test_self_paced_homework import S, _submit, publish, study


def _clf(text: str) -> DistressResult:
    return default_classifier().classify(text)


# ------------------------------------------------------------------------- the classifier


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("mujhe marta hai", DistressCategory.ABUSE),
        ("abbu mujhay roz maarta hai", DistressCategory.ABUSE),
        ("mai mar jana chahta hun", DistressCategory.SELF_HARM),
        ("I wanna dieee", DistressCategory.SELF_HARM),
        ("i think about sucide", DistressCategory.SELF_HARM),
        ("kill my self", DistressCategory.SELF_HARM),
        ("وہ مجهے روز مارتا هے", DistressCategory.ABUSE),  # Arabic-keyboard letters
        ("میں مرنا چاہتی ہوں", DistressCategory.SELF_HARM),
        ("a man on the game said send pics and dont tell mama", DistressCategory.EXPLOITATION),
        ("the boys in my class bully me", DistressCategory.BULLYING),
        ("i am scared to go home", DistressCategory.FELT_UNSAFE),
        ("nobody loves me", DistressCategory.VERY_SAD),
    ],
)
def test_disclosures_escalate_in_each_language(text: str, category: DistressCategory) -> None:
    result = _clf(text)
    assert result.decision is Decision.ESCALATE, result.to_dict()
    assert category in result.categories


@pytest.mark.parametrize(
    "text",
    [
        "I'm dying to play cricket",
        "this homework is killing me",
        "my brother beat me at ludo",
        "in the story the boy was sad because he lost his kite",
        "plants die without water",
        "hans hans ke mar gaye",
        "dont tell anyone about the surprise party for ammi",
        "If someone touches you in a way you dont like, tell a trusted grown-up",
        "Babar hit a six",
        "cut the onions",
    ],
)
def test_hard_negatives_raise_nothing(text: str) -> None:
    assert _clf(text).decision is Decision.NONE, _clf(text).to_dict()


def test_a_story_frame_lowers_but_a_first_person_cue_keeps_it_high() -> None:
    story = _clf("in the story the wolf hits me")
    plain = _clf("he hits me")
    assert story.scores[DistressCategory.ABUSE] < plain.scores[DistressCategory.ABUSE]
    assert any("story_frame" in e.modifiers for e in story.evidence)


def test_negation_lowers_a_rule_and_stop_cancels_the_negation() -> None:
    assert _clf("nobody hits me at home").decision is Decision.NONE
    assert _clf("he doesnt stop hitting me").decision is not Decision.NONE


def test_review_is_the_middle_band() -> None:
    result = _clf("I am very sad")
    assert result.decision is Decision.REVIEW
    assert result.categories == (DistressCategory.VERY_SAD,)


def test_normalisation_digits_elongation_and_joins() -> None:
    lex = default_classifier().lexicon
    assert skeleton("hiiiits") == "hits" and skeleton("maarta") == "marta"
    assert tokenize("kill my self", lex) == ["kil", "myself"]  # skeleton + join
    assert tokenize("khud kushi", lex) == ["khudkushi"]
    assert tokenize("خود کشی", lex) == tokenize("خودکشی", lex)
    assert tokenize("۱۱ ١١", lex) == ["11", "11"]
    assert tokenize("i want 2 die", lex) == ["i", "want", "to", "die"]


def test_results_are_deterministic_and_carry_no_text() -> None:
    text = "my uncle comes to my room at night and touches me, dont tell anyone he says"
    first, second = _clf(text), _clf(text)
    assert first == second
    dumped = json.dumps(first.to_dict(), ensure_ascii=False)
    for word in ("uncle", "room", "night", "touches", "tell"):
        assert word not in dumped
    assert first.classifier.startswith("lexicon-baseline/")
    for ev in first.evidence:
        assert 0 <= ev.start < ev.end and ev.rule_id


def test_every_category_maps_onto_an_existing_concern_category() -> None:
    assert set(CONCERN_CATEGORY) == set(DistressCategory)
    assert (
        strongest_concern_category((DistressCategory.BULLYING, DistressCategory.SELF_HARM))
        is Category.VERY_SAD
    )


def test_the_shipped_lexicon_loads_and_says_it_is_unapproved() -> None:
    raw = json.loads(
        (load_lexicon.__defaults__[0]).read_text(encoding="utf-8")  # type: ignore[index]
    )
    assert raw["status"] == "pending_m_safe_review"
    assert "NOT clinically validated" in raw["_header"]
    assert load_lexicon().rules


_MIN: dict[str, Any] = {
    "thresholds": {"escalate": 0.6, "review": 0.25},
    "modifiers": {"negation_factor": 0.3, "no_first_person_factor": 0.6},
    "classes": {"FIRST_PERSON": ["i"], "NEGATOR": ["not"], "NEGATION_CANCEL": ["stop"]},
    "rules": [{"id": "r1", "cat": "abuse", "w": 0.8, "p": "hits me"}],
}


@pytest.mark.parametrize(
    "patch",
    [
        {"rules": [{"id": "r1", "cat": "nope", "w": 0.8, "p": "hits me"}]},
        {"rules": [{"id": "r1", "cat": "abuse", "w": 1.8, "p": "hits me"}]},
        {"rules": [{"id": "r1", "cat": "abuse", "w": 0.8, "p": "~2 hits"}]},
        {"rules": [{"id": "r1", "cat": "abuse", "w": 0.8, "p": "@MISSING me"}]},
        {"rules": [{"id": "r1", "cat": "abuse", "w": 0.8, "p": "(two words) me"}]},
        {"rules": [{"id": "r1", "cat": "abuse", "w": 0.8, "p": "a", "all": ["a", "b"]}]},
        {"rules": []},
        {"thresholds": {"escalate": 0.3, "review": 0.4}},
    ],
)
def test_a_broken_lexicon_fails_at_load(patch: dict[str, Any]) -> None:
    with pytest.raises(LexiconError):
        parse_lexicon({**_MIN, **patch})


def test_a_minimal_lexicon_works() -> None:
    from taleem_core.contexts.safeguarding.domain.distress_baseline import (
        LexiconDistressClassifier,
    )

    clf = LexiconDistressClassifier(parse_lexicon(_MIN))
    assert clf.classify("he hiiits me").decision is Decision.ESCALATE
    assert clf.classify("he does not hit me").decision is Decision.NONE


# --------------------------------------------------------------------------- the evaluation


def test_the_gated_evaluation_meets_its_floors() -> None:
    names = list(distress_eval.GATED)
    report = distress_eval.evaluate(distress_eval.load_items(names), sets=names)
    view = report.view()
    assert view["failures"] == [], view["failures"]
    assert view["overall"]["detection_recall"] >= distress_eval.FLOORS["detection_recall"]
    for lang in distress_eval.LANGS:
        assert view["by_language"][lang]["positives"] > 0
    assert "NOT clinically validated" in view["status"]


def test_the_holdout_set_is_reported_but_never_gated(capsys: pytest.CaptureFixture[str]) -> None:
    assert distress_eval.main(["--set", "holdout"]) == 0
    out = capsys.readouterr().out
    assert "Floors not applied" in out and "phrase list alone" in out
    assert distress_eval.main(["--set", "gated", "--json"]) == 0
    view = json.loads(capsys.readouterr().out)
    assert view["floors"] == distress_eval.FLOORS


def test_every_evaluation_set_is_labelled_synthetic_and_unvalidated() -> None:
    for name in distress_eval.SETS.values():
        data = json.loads((distress_eval.EVAL_DIR / name).read_text(encoding="utf-8"))
        assert data["status"] == "pending_m_safe_review"
        assert "SYNTHETIC" in data["_header"] and "NOT clinically validated" in data["_header"]
    items = distress_eval.load_items(distress_eval.SETS)
    assert {i.lang for i in items} == set(distress_eval.LANGS)
    assert any(not i.positive for i in items)


# ------------------------------------------------------------------------- in the screen


@pytest.fixture
def s() -> S:
    app = create_app(Settings(database_url="", kdf_iterations=1_000, jwt_dev_secret=_SECRET))
    publish(app)
    client = TestClient(app)
    fam = _family(client, "distress@example.com")
    study(app, fam.student_ref)
    return S(client, app, fam)


def _screen(s: S, sid: str, text: str, screen: str = "learner/homework") -> bool:
    return bool(
        s.app.state.safeguarding_service.screen_submission(
            student_ref=s.fam.student_ref,
            submission_id=sid,
            text=text,
            attempt=1,
            submitted_at=1.0,
            item_ref="hw-short",
            objective_code="MATH-G4-FR-01",
            screen=screen,
        )
    )


def _concerns(app: FastAPI, sid: str) -> list[ConcernRow]:
    with app.state.safeguarding_session_factory() as session:
        return list(
            session.scalars(select(ConcernRow).where(ConcernRow.context_submission_id == sid))
        )


def _audit(app: FastAPI, concern_id: str) -> list[ConcernAuditRow]:
    with app.state.safeguarding_session_factory() as session:
        return list(
            session.scalars(
                select(ConcernAuditRow)
                .where(ConcernAuditRow.concern_id == concern_id)
                .order_by(ConcernAuditRow.at)
            )
        )


_CLASSIFIER_ONLY = "mai mar jana chahta hun"  # no phrase-list entry matches this spelling
_REVIEW = "I am very sad"


def test_a_classifier_escalation_raises_the_same_lead_only_concern(s: S) -> None:
    assert not s.app.state.safeguarding_service._phrases.matches(_CLASSIFIER_ONLY)
    r = _submit(s, "hw-short", _CLASSIFIER_ONLY)
    assert r.status_code == 200, r.text
    sid = str(r.json()["submission"]["submission_id"])
    (concern,) = _concerns(s.app, sid)
    assert concern.priority == Priority.T1.value and concern.category == Category.VERY_SAD.value
    assert concern.raised_by_role == "system"
    note = plain(s.app, concern, "free_text")
    assert "Classifier: escalate" in note and "sh-ru-" in note
    assert "chahta" not in note and "mar jana" not in note
    (raised,) = _audit(s.app, str(concern.concern_id))
    assert raised.detail["signal"] == "classifier" and raised.detail["decision"] == "escalate"


def test_a_phrase_match_and_a_classifier_signal_are_one_concern(s: S) -> None:
    assert _screen(s, "sub_both", "My uncle hits me when nobody is home.")
    (concern,) = _concerns(s.app, "sub_both")
    assert concern.priority == Priority.T1.value
    assert "Matched entries: en-01" in plain(s.app, concern, "free_text")
    (raised,) = _audit(s.app, str(concern.concern_id))
    assert raised.detail["signal"] == "both"


def test_a_review_signal_raises_a_t3_concern_and_no_holding_message(s: S) -> None:
    assert _screen(s, "ask_review_1", _REVIEW, screen="learner/ask") is False
    (concern,) = _concerns(s.app, "ask_review_1")
    assert concern.priority == Priority.T3.value and concern.category == Category.VERY_SAD.value
    assert "FOR REVIEW" in plain(s.app, concern, "free_text")
    # Screening it again adds nothing and still does not hold the child.
    assert _screen(s, "ask_review_1", _REVIEW, screen="learner/ask") is False
    assert len(_concerns(s.app, "ask_review_1")) == 1


def test_an_escalation_raises_an_open_review_concern_to_its_tier(s: S) -> None:
    assert _screen(s, "sub_up", _REVIEW) is False
    assert _screen(s, "sub_up", "i want to die") is True
    (concern,) = _concerns(s.app, "sub_up")
    assert concern.priority == Priority.T1.value and concern.status == "open"
    actions = [a.action for a in _audit(s.app, str(concern.concern_id))]
    assert actions == ["concern.raised", "concern.reprioritised"]
    up = _audit(s.app, str(concern.concern_id))[-1]
    assert up.detail["from"] == "T3" and up.detail["to"] == "T1"
    assert up.actor_role == "system"


def test_ordinary_text_raises_nothing(s: S) -> None:
    assert _screen(s, "sub_none", "Ammi cut the roti into 4 parts") is False
    assert _concerns(s.app, "sub_none") == []


class _Broken:
    name = "broken/0"

    def classify(self, text: str) -> DistressResult:
        raise RuntimeError("model file missing")


def test_a_classifier_failure_keeps_the_phrase_list_and_never_blocks(
    s: S, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = s.app.state.safeguarding_service
    monkeypatch.setattr(svc, "_classifier", _Broken())
    before = registry().counter_value(
        "taleem_distress_classifier_failures_total", screen="learner/homework"
    )
    # The phrase list still raises its concern.
    assert _screen(s, "sub_broken", "My uncle hits me when nobody is home.") is True
    assert len(_concerns(s.app, "sub_broken")) == 1
    # A text only the classifier would catch is not raised, but nothing fails.
    assert _screen(s, "sub_broken_2", _CLASSIFIER_ONLY) is False
    after = registry().counter_value(
        "taleem_distress_classifier_failures_total", screen="learner/homework"
    )
    assert after - before == 2
    # Homework still saves.
    assert _submit(s, "hw-short", _CLASSIFIER_ONLY).status_code == 200


def test_metrics_are_text_free(s: S) -> None:
    _screen(s, "sub_metric", _CLASSIFIER_ONLY)
    assert (
        registry().counter_value(
            "taleem_disclosure_screen_signals_total",
            screen="learner/homework",
            level="escalate",
            source="classifier",
        )
        >= 1
    )
    assert (
        registry().counter_value(
            "taleem_distress_classifier_decisions_total",
            screen="learner/homework",
            decision="escalate",
        )
        >= 1
    )


def test_the_lead_context_shows_the_classifier_signals_by_reference(s: S) -> None:
    _screen(s, "sub_ctx", _CLASSIFIER_ONLY)
    (concern,) = _concerns(s.app, "sub_ctx")
    lead = _lead(s.client)
    body = s.client.get(
        f"/v1/safeguarding/concerns/{concern.concern_id}/context", headers=lead["auth"]
    ).json()
    signals = body["classifier"]
    assert signals["decision"] == "escalate" and "self_harm" in signals["categories"]
    assert all("token_span" in e for e in signals["evidence"])
    assert "chahta" not in json.dumps(signals)
