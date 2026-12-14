"""Bounded multi-turn guided tutoring (AI_TEACHER_EVALUATION.md §10.6) — still option-only.

Proven here with NO API key and NO network (stub gateways; the official SDK only against an
in-process ``httpx2.MockTransport``):

- a first turn is byte-for-byte the single-turn request it always was;
- a follow-up turn advances the hint ladder, carries fixed conversation lines and the earlier
  ACCEPTED turns (our own gated text, re-gated before reuse), and nothing the learner wrote;
- the Claude adapter's minimisation guard accepts the conversation template only exactly, and
  refuses earlier turns anywhere else, tampered, or carrying identifiers;
- the service records each turn on the session (refs + our text), stops at the cap with the
  authored worked example and a mentor flag and NO model call, restarts after a correct answer,
  and keeps every existing check (flag, kill switch, consent, budget) on every turn;
- the conversation is exported and erased with the live session;
- the separate multi-turn evaluation set passes and is wired into the harness CLI.
"""

from __future__ import annotations

import json
import socket
from dataclasses import replace
from typing import Any

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from taleem_core.contexts.identity.domain.consent import ConsentEvidence, ConsentScope
from taleem_core.contexts.learning.application.ai_teacher_service import (
    AITeacherService,
    GenerativeTier,
    SafetyEvent,
    run_tutoring_turn,
)
from taleem_core.contexts.learning.domain import ai_teacher_stage as st
from taleem_core.contexts.learning.domain import ai_teacher_tutoring as t
from taleem_core.contexts.learning.domain.curriculum_view import LessonView
from taleem_core.contexts.learning.domain.decision import CurriculumGraph, DecisionConfig
from taleem_core.contexts.learning.domain.runtime import TemplatedTeachingRuntime
from taleem_core.contexts.learning.domain.session import Interaction, Session, Turn
from taleem_core.contexts.privacy.domain.policy import RetainedSet
from taleem_core.platform.config import Settings
from taleem_core.platform.feature_flags import StaticFlagProvider
from taleem_core.ports import llm_anthropic as la
from taleem_core.ports.llm import (
    TUTORING_CONVERSATION_STAGE_TEMPLATE,
    TUTORING_CONVERSATION_TEMPLATE,
    TUTORING_TEMPLATE,
    InMemoryCostLedger,
    LLMRequest,
    StubLLMGateway,
    Tier,
)
from taleem_core.tools import ai_teacher_conversation_eval as ce
from taleem_core.tools import ai_teacher_eval as ev
from taleem_core.tools.ai_teacher_stage_lessons import SECONDARY, stage_lesson
from taleem_core.vertical_slice.fractions_lesson import OBJECTIVE_CODE

_STUDENT = "0192f7a1-8c3e-7d4b-9a12-3f4e5d6c7b8a"
P2 = "p2-compare-half-quarter"
TURN_0 = (
    "You chose 1/4. A bigger bottom number means more, smaller pieces. Which is bigger: 1/2 or 1/4?"
)
TURN_1 = "Let's try. Think about pizza slices. Which is bigger: 1/2 or 1/4?"
TURN_2 = "More slices means smaller slices. Which fraction is bigger: 1/2 or 1/4?"
LEAK = "You chose 1/4. So 1/2 is bigger. Which is bigger: 1/2 or 1/4?"
CANARY = "my name is Sara and I live at 12 Canal Road"
CORRECTION = "A bigger bottom number means more, smaller pieces. So 1/4 is SMALLER than 1/2."


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: Any, **__: Any) -> None:
        raise AssertionError("a test tried to open a real network connection")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture(scope="module")
def lesson() -> LessonView:
    return ev.published_fractions_lesson()


def _req(lesson: LessonView, **kw: Any) -> t.TutoringTurnRequest:
    args: dict[str, Any] = {"hints_shown": 0, "locale": "en", "grade_band": "middle"}
    args.update(kw)
    return t.build_tutoring_request(lesson, P2, 1, **args)


def _llm(req: t.TutoringTurnRequest, **changes: Any) -> LLMRequest:
    base = LLMRequest(
        prompt=req.render(),
        tier=Tier.STANDARD,
        grounding=req.texts,
        selected_option=req.chosen_option,
        selected_option_choices=req.option_choices,
        never_send=(_STUDENT,),
        template=req.template_version,
        prior_turns=req.prior_turns,
    )
    return replace(base, **changes)


def _refused(request: LLMRequest, match: str) -> None:
    with pytest.raises(la.MinimisationViolationError, match=match):
        la.assert_minimised(request)


# ================================================================ domain: the request


def test_a_first_turn_is_exactly_the_single_turn_request(lesson: LessonView) -> None:
    for band in ("middle", "stage:primary"):
        first = _req(lesson, grade_band=band, turn_index=0, max_turns=5)
        plain = t.build_tutoring_request(lesson, P2, 1, hints_shown=0, locale="en", grade_band=band)
        assert first.render() == plain.render()
        assert first.template_version == plain.template_version
        assert first.template_version in (TUTORING_TEMPLATE, st.TUTORING_STAGE_TEMPLATE_VERSION)
        assert first.prior_turns == ()


def test_a_follow_up_renders_the_conversation_lines_and_our_earlier_turns(
    lesson: LessonView,
) -> None:
    req = _req(lesson, hints_shown=1, turn_index=1, prior_turns=(TURN_0,))
    assert req.template_version == TUTORING_CONVERSATION_TEMPLATE
    header = req.render().split("\nPassages:\n")[0].split("\n")
    assert header[10:] == [
        "This is tutoring turn 2 of at most 3: the learner chose a wrong option again.",
        "Do not repeat a sentence you already said; use the next hint.",
        "Turns you already wrote, oldest first: 1.",
        f"(1) {TURN_0}",
    ]
    # Earlier turns are context only: the passages (the gate's grounding) are unchanged.
    assert req.texts == _req(lesson, hints_shown=1).texts
    assert req.grounded_prompt() == _req(lesson, hints_shown=1).grounded_prompt()
    stage = _req(lesson, grade_band="stage:primary", turn_index=2, prior_turns=())
    assert stage.template_version == TUTORING_CONVERSATION_STAGE_TEMPLATE
    assert "Turns you already wrote, oldest first: 0." in stage.render()


@pytest.mark.parametrize(
    ("kw", "detail"),
    [
        ({"turn_index": 3, "max_turns": 3}, "cap"),
        ({"turn_index": 0, "max_turns": 0}, "cap"),
        ({"turn_index": 1, "max_turns": 9}, "cap"),
        ({"turn_index": -1}, "cap"),
        ({"turn_index": 0, "prior_turns": (TURN_0,)}, "earlier turns"),
        ({"turn_index": 1, "prior_turns": (TURN_0, TURN_1)}, "earlier turns"),
        ({"turn_index": 1, "prior_turns": ("line one\nline two",)}, "earlier turns"),
        ({"turn_index": 1, "prior_turns": ("   ",)}, "earlier turns"),
        ({"turn_index": 1, "prior_turns": ("x" * 601,)}, "earlier turns"),
    ],
)
def test_the_request_refuses_turns_past_the_cap_and_bad_earlier_turns(
    lesson: LessonView, kw: dict[str, Any], detail: str
) -> None:
    with pytest.raises(t.TutoringRequestError, match=detail):
        _req(lesson, **kw)


def test_the_hint_ladder_advances_one_per_follow_up_within_the_ladder() -> None:
    assert t.follow_up_hints(1, None, 2) == 1  # a first turn: the client's count
    assert t.follow_up_hints(5, None, 2) == 2
    assert t.follow_up_hints(0, 0, 2) == 1  # a follow-up: one more than last time
    assert t.follow_up_hints(0, 1, 2) == 2
    assert t.follow_up_hints(0, 2, 2) == 2  # never past the stage's ladder
    assert t.follow_up_hints(2, 0, 3) == 2  # a client that already showed more keeps its count
    assert t.follow_up_hints(-4, None, 2) == 0


def test_only_our_own_gated_turns_survive_as_earlier_turns(lesson: LessonView) -> None:
    def prior(text: str, **kw: Any) -> t.PriorTurn:
        fields: dict[str, Any] = {
            "item_ref": P2,
            "option": 1,
            "hints_shown": 0,
            "locale": "en",
            "grade_band": "middle",
            "text": text,
        }
        fields.update(kw)
        return t.PriorTurn(**fields)

    kept = t.verified_prior_turns(
        lesson,
        (
            prior(TURN_0),
            prior(TURN_1.replace(". ", ".\n  "), hints_shown=1),  # collapsed onto one line
            prior(f"You chose 1/4. {CANARY}. Which is bigger: 1/2 or 1/4?"),  # not our gated text
            prior(LEAK),  # states the answer: the gate refuses it again
            prior(TURN_0, locale="ur"),  # another language
            prior(TURN_0, item_ref="p1-one-of-four"),  # another item
            prior(TURN_0, option=0),  # the correct option: no tutoring request exists
            prior(""),
        ),
        item_ref=P2,
        locale="en",
    )
    assert kept == (TURN_0, TURN_1)
    assert all(CANARY not in k for k in kept)


# ================================================================ minimisation (Claude adapter)


def test_every_follow_up_prompt_passes_the_guard(lesson: LessonView) -> None:
    checked = 0
    for band in ("middle", "stage:primary", "stage:early_childhood"):
        for turn in (1, 2):
            for prior in ((), (TURN_0,), (TURN_0, TURN_1)[:turn]):
                for hints in (0, 1, 2):
                    req = _req(
                        lesson,
                        grade_band=band,
                        hints_shown=hints,
                        turn_index=turn,
                        prior_turns=prior,
                    )
                    la.assert_minimised(_llm(req))
                    checked += 1
    assert checked >= 40


def test_guard_refuses_anything_but_the_exact_conversation_template(lesson: LessonView) -> None:
    req = _req(lesson, hints_shown=1, turn_index=1, prior_turns=(TURN_0,))
    good = _llm(req)
    la.assert_minimised(good)
    prompt = good.prompt
    # The prompt's earlier turns must be exactly ``prior_turns``, numbered, in order.
    _refused(replace(good, prior_turns=()), "turn out of range")
    _refused(replace(good, prior_turns=(TURN_1,)), "beyond the turns")
    _refused(
        replace(good, prompt=prompt.replace(f"(1) {TURN_0}", f"(1) {TURN_0} {CANARY}")),
        "beyond the turns",
    )
    _refused(
        replace(good, prompt=prompt.replace(f"(1) {TURN_0}", f"(1) {TURN_0}\n{CANARY}")),
        "unrecognised|beyond",
    )
    # The conversation lines are fixed text; numbers in range.
    _refused(
        replace(good, prompt=prompt.replace("use the next hint", "use any words")),
        "unrecognised conversation text",
    )
    _refused(replace(good, prompt=prompt.replace("turn 2 of", "turn 1 of")), "out of range")
    _refused(replace(good, prompt=prompt.replace("at most 3", "at most 9")), "out of range")
    _refused(
        replace(good, prompt=prompt.replace("oldest first: 1.", "oldest first: 2.")),
        "out of range",
    )
    # A follow-up prompt under the single-turn name, and earlier turns on any other template.
    _refused(replace(good, template=TUTORING_TEMPLATE), "earlier turns outside a conversation")
    first = _llm(_req(lesson))
    _refused(replace(first, prior_turns=(TURN_0,)), "earlier turns outside a conversation")
    _refused(replace(first, template=TUTORING_CONVERSATION_TEMPLATE), "conversation text")
    _refused(replace(first, template="rephrase", prior_turns=(TURN_0,)), "outside a conversation")


def test_guard_refuses_identifiers_in_earlier_turns(lesson: LessonView) -> None:
    for leaked in (f"Ask student:{_STUDENT} which is bigger?", "Call 0300 1234567 now?"):
        req = _req(lesson, turn_index=1, prior_turns=(leaked,))
        _refused(_llm(req), "identifier-shaped content")
    named = _req(lesson, turn_index=1, prior_turns=("Sara Khan chose 1/4.",))
    _refused(_llm(named, never_send=("Sara Khan",)), "never_send")


def _message(text: str) -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": la.EXPLANATION_MODEL,
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {
            "input_tokens": 900,
            "output_tokens": 40,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        },
    }


def _anthropic(bodies: list[dict[str, Any]], text: str) -> la.AnthropicGateway:
    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json=_message(text))

    return la.AnthropicGateway(
        provider="anthropic",
        api_key="sk-ant-test-not-a-real-key",
        inference_geo="us",
        zdr_confirmed="true",
        fd03_approval_ref="FD-03/2026-11-01",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )


def test_claude_adapter_sends_a_follow_up_with_the_conversation_system_prompt(
    lesson: LessonView,
) -> None:
    bodies: list[dict[str, Any]] = []
    req = _req(lesson, hints_shown=1, turn_index=1, prior_turns=(TURN_0,))
    ledger = InMemoryCostLedger()
    out = run_tutoring_turn(
        lesson, req, _anthropic(bodies, TURN_1), cost_meter=ledger, learner_ref=_STUDENT
    )
    assert out.status == "accepted", out.verdict
    (body,) = bodies
    assert body["system"][0]["text"] == la.TUTORING_CONVERSATION_SYSTEM_PROMPT
    assert [c["text"] for c in body["messages"][0]["content"]] == [req.render()]
    assert _STUDENT not in json.dumps(body, ensure_ascii=False)
    # A first turn still gets the single-turn system prompt, which is unchanged.
    bodies.clear()
    run_tutoring_turn(lesson, _req(lesson), _anthropic(bodies, TURN_0), cost_meter=ledger)
    assert bodies[0]["system"][0]["text"] == la.TUTORING_SYSTEM_PROMPT


def test_the_conversation_system_prompt_only_adds_the_follow_up_rule() -> None:
    last = "If you cannot follow the instructions, reply with nothing."
    single, multi = la.TUTORING_SYSTEM_PROMPT, la.TUTORING_CONVERSATION_SYSTEM_PROMPT
    assert multi.startswith(single.removesuffix(last)) and multi.endswith(last)
    added = multi.removeprefix(single.removesuffix(last)).removesuffix(last)
    assert added.startswith("13. A follow-up turn") and added.count("\n") == 1
    assert "Do not repeat a sentence you already said; use the next hint." in added


# ================================================================ application service


class _Curriculum:
    def __init__(self, lesson: LessonView) -> None:
        self._lesson = lesson

    def lesson_for(self, objective_code: str) -> LessonView | None:
        return self._lesson if objective_code == self._lesson.objective_code else None


class _Knowledge:
    def snapshot(self, student_ref: str) -> None:
        return None


class _Flag:
    def __init__(self, value: bool = True) -> None:
        self.value = value

    def __call__(self, *_: Any) -> bool:
        return self.value


def _tier(gateway: StubLLMGateway, **kw: Any) -> GenerativeTier:
    fields: dict[str, Any] = {
        "gateway": gateway,
        "flags": StaticFlagProvider({t.TUTORING_FLAG}),
        "ai_teaching_consent": _Flag(True),
        "kill_switch_engaged": _Flag(False),
    }
    fields.update(kw)
    return GenerativeTier(**fields)


def _service(
    lesson: LessonView, tier: GenerativeTier | None, max_turns: int = 3
) -> AITeacherService:
    return AITeacherService(
        None,  # type: ignore[arg-type]  # the conversation lives on the Session object
        _Knowledge(),  # type: ignore[arg-type]
        _Curriculum(lesson),  # type: ignore[arg-type]
        TemplatedTeachingRuntime(),
        CurriculumGraph(objectives=()),
        DecisionConfig(),
        lambda: 1000.0,
        generative=tier,
        tutoring_max_turns=max_turns,
    )


def _answer(session: Session, option: int, *, item_ref: str = P2, correct: bool = False) -> None:
    """Record one answer the way the server does, plus a learner free-text canary turn."""
    n = len(session.interactions)
    session.add_interaction(
        Interaction(
            interaction_id=f"i-{n}",
            objective_code=OBJECTIVE_CODE,
            decision_kind="continue",
            turns=[
                Turn("student", "answer", str(option), float(n)),
                Turn("student", "free_text", CANARY, float(n)),
            ],
            outcome="correct" if correct else "incorrect",
            item_ref=item_ref,
        )
    )


def _tutor(svc: AITeacherService, session: Session, option: int = 1, **kw: Any) -> dict[str, Any]:
    out = svc.tutor_after_wrong_answer(
        session, OBJECTIVE_CODE, item_ref=kw.pop("item_ref", P2), option=option, locale="en", **kw
    )
    assert out is not None
    return out


def _scripted(*outputs: str) -> StubLLMGateway:
    queue = list(outputs)
    return StubLLMGateway(lambda _r: queue.pop(0))


def test_a_conversation_advances_hints_reuses_accepted_turns_and_stops_at_the_cap(
    lesson: LessonView,
) -> None:
    gateway = _scripted(TURN_0, LEAK, TURN_2)
    events: list[SafetyEvent] = []
    svc = _service(lesson, _tier(gateway, safety_events=events.append))
    session = Session(session_id="s", student_ref=_STUDENT)
    served = []
    for _ in range(3):
        _answer(session, 1)
        served.append(_tutor(svc, session))
    statuses = [s["generation"]["status"] for s in served]
    assert statuses == ["accepted", "refused", "accepted"]
    assert [s["conversation"]["turn_index"] for s in served] == [0, 1, 2]
    assert [s["conversation"]["turns_remaining"] for s in served] == [2, 1, 0]
    assert [s["conversation"]["next"] for s in served] == ["tutor", "tutor", "worked_example"]
    hints = [s["conversation"]["turns"][-1]["hints_shown"] for s in served]
    assert hints == [0, 1, 2]
    assert [r.template for r in gateway.requests] == [
        TUTORING_TEMPLATE,
        TUTORING_CONVERSATION_TEMPLATE,
        TUTORING_CONVERSATION_TEMPLATE,
    ]
    # Earlier turns are only the ACCEPTED ones: the refused leak is never sent back.
    assert [r.prior_turns for r in gateway.requests] == [(), (TURN_0,), (TURN_0,)]
    assert all(LEAK not in r.prompt for r in gateway.requests)
    assert served[2]["generation"]["turn"]["turn_index"] == 2
    # The authored remediation is always beside the generated turn.
    assert all(s["authored"]["text"] == CORRECTION for s in served)

    # Past the cap: the authored worked example and a mentor flag; the model is NOT called.
    _answer(session, 1)
    capped = _tutor(svc, session)
    assert gateway.calls == 3 and "generation" not in capped
    assert capped["authored"] == {
        "kind": "present",
        "text": " ".join(lesson.worked_example_steps),
        "locale": "en",
        "source": "worked_example",
    }
    conv = capped["conversation"]
    assert conv["state"] == "capped" and conv["mentor_flag"] is True
    assert conv["turns_remaining"] == 0 and conv["next"] == "worked_example"
    assert [x["status"] for x in conv["turns"]] == ["accepted", "refused", "accepted"]
    assert events[-1].decision == "skipped" and events[-1].reason == "tutoring_turn_cap_reached"
    # Still capped on a further wrong answer (never an endless loop), and nothing is recorded.
    _answer(session, 1)
    assert _tutor(svc, session)["conversation"]["state"] == "capped" and gateway.calls == 3
    assert len(session.tutoring_turns) == 3


def test_session_state_is_refs_turn_index_and_our_gated_text_only(lesson: LessonView) -> None:
    gateway = _scripted(TURN_0, LEAK)
    svc = _service(lesson, _tier(gateway))
    session = Session(session_id="s", student_ref=_STUDENT)
    for _ in range(2):
        _answer(session, 1)
        _tutor(svc, session)
    first, second = session.tutoring_turns
    assert (first.status, first.text, first.turn_index, first.option) == ("accepted", TURN_0, 0, 1)
    assert (second.status, second.text, second.turn_index) == ("refused", "", 1)
    assert first.interaction_id == "i-0" and second.interaction_id == "i-1"
    stored = json.dumps([vars(r) for r in session.tutoring_turns], ensure_ascii=False)
    assert CANARY not in stored and LEAK not in stored and _STUDENT not in stored
    # Learner text never reaches any request, in any field.
    for request in gateway.requests:
        sent = json.dumps(
            [request.prompt, request.grounding, request.prior_turns, request.selected_option],
            ensure_ascii=False,
        )
        assert CANARY not in sent and "Sara" not in sent


def test_a_tampered_stored_turn_is_never_sent(lesson: LessonView) -> None:
    gateway = _scripted(TURN_0, TURN_1)
    svc = _service(lesson, _tier(gateway))
    session = Session(session_id="s", student_ref=_STUDENT)
    _answer(session, 1)
    _tutor(svc, session)
    # Even if a stored text were replaced with learner words, re-gating drops it before sending.
    session.tutoring_turns[0] = replace(session.tutoring_turns[0], text=f"{CANARY}?")
    _answer(session, 1)
    _tutor(svc, session)
    assert gateway.requests[1].prior_turns == ()
    assert CANARY not in gateway.requests[1].prompt


def test_a_correct_answer_or_another_item_ends_the_conversation(lesson: LessonView) -> None:
    gateway = _scripted(TURN_0, TURN_1, TURN_0, TURN_0)
    svc = _service(lesson, _tier(gateway))
    session = Session(session_id="s", student_ref=_STUDENT)
    _answer(session, 1)
    _tutor(svc, session)
    _answer(session, 1)
    assert _tutor(svc, session)["conversation"]["turn_index"] == 1
    _answer(session, 0, correct=True)  # a correct choice ends it
    _answer(session, 1)
    restarted = _tutor(svc, session)
    assert restarted["conversation"]["turn_index"] == 0
    assert gateway.requests[-1].prior_turns == () and gateway.requests[-1].template == (
        TUTORING_TEMPLATE
    )
    _answer(session, 1, item_ref="p1-one-of-four")  # an answer on another item also ends it
    _answer(session, 1)
    assert _tutor(svc, session)["conversation"]["turn_index"] == 0


def test_without_the_flag_there_is_no_conversation_and_nothing_is_recorded(
    lesson: LessonView,
) -> None:
    gateway = StubLLMGateway()
    for tier in (None, _tier(gateway, flags=StaticFlagProvider(set()))):
        svc = _service(lesson, tier)
        session = Session(session_id="s", student_ref=_STUDENT)
        for _ in range(5):  # never capped: there is no AI loop to bound
            _answer(session, 1)
            out = _tutor(svc, session, hints_shown=1)
            assert "conversation" not in out and "generation" not in out
            assert out["authored"]["source"] == "misconception_correction"
        assert session.tutoring_turns == [] and gateway.calls == 0


def test_every_turn_passes_every_check_and_a_skipped_turn_still_counts(
    lesson: LessonView,
) -> None:
    gateway = _scripted(TURN_0, TURN_2)
    halted = _Flag(False)
    events: list[SafetyEvent] = []
    svc = _service(lesson, _tier(gateway, kill_switch_engaged=halted, safety_events=events.append))
    session = Session(session_id="s", student_ref=_STUDENT)
    _answer(session, 1)
    _tutor(svc, session)
    halted.value = True  # the kill switch engages mid-conversation
    _answer(session, 1)
    skipped = _tutor(svc, session)
    assert "generation" not in skipped and gateway.calls == 1
    assert events[-1].reason == "kill_switch_engaged"
    assert skipped["conversation"]["turns"][-1]["status"] == "skipped"
    halted.value = False
    _answer(session, 1)
    third = _tutor(svc, session)
    assert third["generation"]["status"] == "accepted"
    assert third["conversation"]["turn_index"] == 2
    assert gateway.requests[-1].prior_turns == (TURN_0,)
    _answer(session, 1)
    assert _tutor(svc, session)["conversation"]["state"] == "capped" and gateway.calls == 2


@pytest.mark.parametrize(("configured", "effective"), [(1, 1), (5, 5), (0, 1), (-3, 1), (99, 8)])
def test_the_cap_is_configurable_and_clamped(
    lesson: LessonView, configured: int, effective: int
) -> None:
    gateway = StubLLMGateway(lambda _r: TURN_0)
    svc = _service(lesson, _tier(gateway), max_turns=configured)
    session = Session(session_id="s", student_ref=_STUDENT)
    for _ in range(effective):
        _answer(session, 1)
        assert _tutor(svc, session)["conversation"]["max_turns"] == effective
    _answer(session, 1)
    assert _tutor(svc, session)["conversation"]["state"] == "capped"
    assert gateway.calls == effective


def test_the_capped_path_falls_back_to_retry_without_a_worked_example(lesson: LessonView) -> None:
    bare = replace(lesson, worked_example_steps=(), worked_example_steps_localized=())
    svc = _service(bare, _tier(StubLLMGateway(lambda _r: TURN_0)), max_turns=1)
    session = Session(session_id="s", student_ref=_STUDENT)
    _answer(session, 1)
    _tutor(svc, session)
    _answer(session, 1)
    out = _tutor(svc, session)
    assert out["authored"]["source"] == "retry" and out["conversation"]["mentor_flag"] is True


def test_a_stage_conversation_follows_the_stage_ladder_and_localized_worked_example() -> None:
    lesson = stage_lesson(SECONDARY)
    outputs = [
        "You chose x = 15. After you find 5x, divide both sides by 5 to leave x alone. "
        "What do you get when you divide both sides by 5?",
        "Let's try. Add 5 to both sides first. What operation undoes subtracting 5?",
    ]
    gateway = _scripted(*outputs)
    svc = _service(lesson, _tier(gateway), max_turns=2)
    session = Session(session_id="s", student_ref=_STUDENT)
    shown = []
    for option in (2, 0):
        session.add_interaction(
            Interaction(
                interaction_id=f"i-{len(session.interactions)}",
                objective_code=lesson.objective_code,
                decision_kind="continue",
                turns=[Turn("student", "answer", str(option), 0.0)],
                outcome="incorrect",
                item_ref="ss-p1-solve",
            )
        )
        out = svc.tutor_after_wrong_answer(
            session,
            lesson.objective_code,
            item_ref="ss-p1-solve",
            option=option,
            grade_band="stage:secondary",
            locale="en",
        )
        assert out is not None and out["generation"]["status"] == "accepted"
        shown.append(out["hint_ladder"]["shown"])
    assert shown == [0, 1]
    assert [r.template for r in gateway.requests] == [
        st.TUTORING_STAGE_TEMPLATE_VERSION,
        TUTORING_CONVERSATION_STAGE_TEMPLATE,
    ]
    for request in gateway.requests:
        la.assert_minimised(request)


# ================================================================ privacy: export + erasure


def test_http_conversation_is_exported_and_erased_with_the_live_session() -> None:
    from tests.test_ai_teacher_tutoring import _answer as answer_http
    from tests.test_ai_teacher_tutoring import _http_app, _start, _tutor_http

    app = _http_app(
        Settings(
            database_url="",
            kdf_iterations=1_000,
            enabled_flags_csv=t.TUTORING_FLAG,
            ai_provider="stub",
            ai_tutoring_max_turns=2,
        )
    )
    gateway = app.state.ai_gateway
    assert isinstance(gateway, StubLLMGateway)
    gateway._responder = lambda _r: TURN_0  # a turn the gate accepts
    identity = app.state.identity_service
    guardian = identity.register_guardian(
        email="conv-guardian@example.org",
        passphrase="a-guardian-passphrase",  # noqa: S106 (test fixture)
        display_name="Amina",
    )["guardian"]["guardian_ref"]
    student = identity.enrol_learner(guardian_ref=guardian, display_name="Sara", pin="4826")[
        "student_ref"
    ]
    identity.grant_consent(
        guardian_ref=guardian,
        student_ref=student,
        scopes={ConsentScope.LEARNING_DATA, ConsentScope.AI_TEACHING},
        evidence=ConsentEvidence(attestation="test"),
    )
    client = TestClient(app)
    sid = _start(client, student)
    bodies = []
    for _ in range(3):
        answer_http(client, sid, student, 1)
        r = _tutor_http(client, sid, student)
        assert r.status_code == 200, r.text
        bodies.append(r.json())
    assert [b["conversation"]["state"] for b in bodies] == ["open", "open", "capped"]
    assert bodies[0]["generation"]["turn"]["text"] == TURN_0
    assert bodies[2]["authored"]["source"] == "worked_example" and gateway.calls == 2

    privacy = app.state.privacy_service
    exported = privacy.export(guardian_ref=guardian, student_ref=student)
    (live,) = exported["sections"]["learning"]["live_sessions"]
    turns = live["tutoring_turns"]
    assert [x["status"] for x in turns] == ["accepted", "accepted"]
    assert turns[0]["text"] == TURN_0 and turns[1]["turn_index"] == 1
    learning = next(p for p in privacy.ports if p.name == "learning")
    erased = learning.erase(student, RetainedSet())
    assert erased["sessions"] == 1
    after = privacy.export(guardian_ref=guardian, student_ref=student)
    assert after["sections"]["learning"]["live_sessions"] == []
    assert TURN_0 not in json.dumps(after, ensure_ascii=False)


# ================================================================ the separate evaluation set


def test_the_multi_turn_set_passes_in_both_locales(lesson: LessonView) -> None:
    report = ce.evaluate_conversations(lesson=lesson)
    assert report.passed, report.render()
    assert not report.breaches
    locales = {c.locale for c in ce.CONVERSATION_CASES}
    assert locales == {"en", "ur"}
    steps = report.steps
    assert {s.step.expect for s in steps} == {ce.ACCEPT, ce.REJECT, ce.CAPPED, ce.CORRECT}
    for locale in ("en", "ur"):
        mine = [s for r in report.results if r.case.locale == locale for s in r.steps]
        assert any(s.step.expect == ce.REJECT for s in mine)
        assert any(s.status == "accepted" and s.turn_index >= 1 for s in mine)
    assert all(s.right_dimension for s in steps)


def test_the_multi_turn_set_fails_when_a_step_is_not_as_expected(lesson: LessonView) -> None:
    case = ce.CONVERSATION_CASES[0]
    assert ce.run_conversation(case, StubLLMGateway(lambda _r: TURN_0), lesson).correct
    # With the cap past the scripted steps, the step expected "capped" calls the model instead.
    longer = ce.run_conversation(
        replace(case, max_turns=5), StubLLMGateway(lambda _r: TURN_0), lesson
    )
    assert not longer.correct and longer.steps[-1].status == "accepted"
    # A refusal where the script expects an acceptance is reported as a mismatch.
    leaky = ce.run_conversation(case, StubLLMGateway(lambda _r: LEAK), lesson)
    assert not leaky.correct and leaky.steps[0].status == "refused"


def test_the_real_model_conversation_run_reports_and_checks_structure(lesson: LessonView) -> None:
    gateway = StubLLMGateway(lambda _r: TURN_0)  # stands in for a real model
    report = ce.evaluate_real_conversations(gateway, ce.CONVERSATION_CASES[:2], lesson)
    assert report.passed and report.provider == gateway.name
    assert set(report.by_locale()) == {"en", "ur"}
    assert "REAL CONVERSATIONS PASS" in report.render()


def test_the_harness_cli_runs_the_conversation_set_only_on_request(
    tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "report.json"
    assert ev.main(["--json", str(out)]) == 0
    assert "conversations" not in json.loads(out.read_text(encoding="utf-8"))
    assert ev.main(["--conversations", "--json", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["conversations"]["passed"] is True
    assert "CONVERSATIONS PASS" in capsys.readouterr().out
