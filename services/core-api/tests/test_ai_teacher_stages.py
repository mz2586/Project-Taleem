"""One AI Teacher engine for every school stage, mastery-adaptive items, and the item_ref fix.

Proven here, pure and offline (no provider call; stub gateways only; synthetic lessons only):

- every school stage (early_childhood ... senior_secondary) has an instructional profile; free-text
  input is off for every stage and cannot be turned on; no stage loosens the gate;
- the grade -> stage mapping (TEMPORARY until the pack carries ``stage``);
- the profile reaches prompt building (stage-profiled templates whose strategy lines the Claude
  adapter accepts only from its exact whitelist) and the output gate (per-stage reading load,
  vocabulary, overlap floor, audio-first symbols), for both rephrase and tutoring; the answer-key,
  grounding and minimisation properties hold at every stage;
- the service decides the stage server-side from the enrolment grade;
- the next item is chosen from mastery evidence (remediate, review, introduce, practise, stretch);
- a tutoring turn uses the item the server recorded, so a client item ref is no answer-key oracle;
- the golden set covers every stage on synthetic lessons.
"""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from taleem_core.auth.jwt_verifier import sign_hs256
from taleem_core.contexts.learning.application.ai_teacher_service import (
    ASK_FREE_TEXT_FLAG,
    AITeacherService,
    GenerativeTier,
    TutoringRefusedError,
    run_rephrase,
    run_tutoring_turn,
)
from taleem_core.contexts.learning.domain import adaptive_difficulty as ad
from taleem_core.contexts.learning.domain import ai_teacher as ait
from taleem_core.contexts.learning.domain import ai_teacher_gate as g
from taleem_core.contexts.learning.domain import ai_teacher_stage as st
from taleem_core.contexts.learning.domain import ai_teacher_tutoring as t
from taleem_core.contexts.learning.domain.curriculum_view import MATCH, ORDER, LessonView
from taleem_core.contexts.learning.domain.decision import CurriculumGraph, DecisionConfig
from taleem_core.contexts.learning.domain.knowledge import (
    AssessmentEvidence,
    MisconceptionRecord,
    ObjectiveMastery,
    StudentKnowledge,
)
from taleem_core.contexts.learning.domain.runtime import TemplatedTeachingRuntime
from taleem_core.contexts.learning.domain.session import Interaction, Session, Turn
from taleem_core.contexts.learning.domain.values import (
    InteractionContext,
    Mastery,
    MasteryState,
    MemoryStrength,
    MisconceptionState,
    Outcome,
)
from taleem_core.main import create_app
from taleem_core.platform.config import Settings
from taleem_core.platform.feature_flags import StaticFlagProvider
from taleem_core.ports import llm_anthropic as la
from taleem_core.ports.llm import (
    REPHRASE_STAGE_TEMPLATE,
    TUTORING_STAGE_TEMPLATE,
    InMemoryCostLedger,
    LLMRequest,
    StubLLMGateway,
    Tier,
)
from taleem_core.tools import ai_teacher_eval as ev
from taleem_core.tools import ai_teacher_stage_lessons as sl
from taleem_core.vertical_slice.fractions_lesson import OBJECTIVE_CODE

S = ait.ExplanationStyle
STAGES = list(st.SchoolStage)
_STUDENT = "0192f7a1-8c3e-7d4b-9a12-3f4e5d6c7b8a"
_SECRET = "dev-only-not-secret"  # noqa: S105 (local-env dev secret)
P1, P2, P3 = "p1-one-of-four", "p2-compare-half-quarter", "p3-denominator"


@pytest.fixture(scope="module")
def lesson() -> LessonView:
    return ev.published_fractions_lesson()


def _band(stage: st.SchoolStage) -> str:
    return stage.band_key


# ================================================================ the profiles


def test_every_stage_has_a_profile_and_free_text_is_off_everywhere() -> None:
    assert set(st.PROFILES) == set(st.SchoolStage)
    for stage, profile in st.PROFILES.items():
        assert profile.stage is stage and profile.free_text_input is False
        assert profile.default_style in profile.explanation_styles
        assert profile.hint_ladder_depth >= 1 and profile.question_types
    with pytest.raises(ValueError, match="free-text input stays off"):
        replace(st.PROFILES[st.SchoolStage.SENIOR_SECONDARY], free_text_input=True)


@pytest.mark.parametrize("stage", STAGES)
def test_no_stage_loosens_the_gate(stage: st.SchoolStage) -> None:
    band = g.age_band(_band(stage))
    senior = g.AGE_BANDS["senior"]
    assert band.max_words <= senior.max_words
    assert band.max_sentence_words <= senior.max_sentence_words
    assert band.max_novel_long_words <= senior.max_novel_long_words
    assert band.min_grounding_overlap >= g.MIN_GROUNDING_OVERLAP
    assert t.tutoring_word_cap(_band(stage)) <= t.TUTORING_MAX_WORDS["senior"]
    loose = replace(st.PROFILES[stage].thresholds, min_grounding_overlap=0.5)
    with pytest.raises(ValueError, match="only tighten"):
        replace(st.PROFILES[stage], thresholds=loose)


def test_younger_stages_are_stricter_and_audio_first() -> None:
    bands = [g.age_band(_band(s)) for s in STAGES]
    assert [b.max_sentence_words for b in bands] == sorted(b.max_sentence_words for b in bands)
    assert [b.max_words for b in bands] == sorted(b.max_words for b in bands)
    audio = {s for s in STAGES if st.PROFILES[s].modality is st.Modality.AUDIO_FIRST}
    assert audio == {st.SchoolStage.EARLY_CHILDHOOD, st.SchoolStage.KINDERGARTEN}
    assert {s for s in STAGES if g.age_band(_band(s)).speakable_only} == audio
    depth = [st.PROFILES[s].hint_ladder_depth for s in STAGES]
    assert depth == sorted(depth) and depth[0] == 2


def test_legacy_bands_are_unchanged_and_never_mistaken_for_a_stage() -> None:
    assert g.AGE_BANDS["early"] == g.AgeBand("early", "young (early primary)", 45, 12, 0)
    assert g.AGE_BANDS["middle"] == g.AgeBand("middle", "primary-school", 80, 16, 1)
    assert g.AGE_BANDS["senior"] == g.AgeBand("senior", "older", 130, 22, 3)
    for legacy in ("early", "middle", "senior", "unknown", "", "primary", "stage:nope"):
        assert st.profile_for_band(legacy) is None
    # The legacy "middle" band is the PRIMARY-school band; the middle-school stage is distinct.
    assert g.age_band("middle") != g.age_band(st.SchoolStage.MIDDLE.band_key)
    assert g.age_band("stage:nope") == g.AGE_BANDS["early"]  # unknown: strictest legacy limits


@pytest.mark.parametrize(
    ("grade", "stage"),
    [
        ("ECE", st.SchoolStage.EARLY_CHILDHOOD),
        ("Nursery", st.SchoolStage.EARLY_CHILDHOOD),
        ("PreK", st.SchoolStage.EARLY_CHILDHOOD),
        ("KG", st.SchoolStage.KINDERGARTEN),
        ("G1", st.SchoolStage.PRIMARY),
        ("G4", st.SchoolStage.PRIMARY),
        ("G5", st.SchoolStage.PRIMARY),
        ("G6", st.SchoolStage.MIDDLE),
        ("G8", st.SchoolStage.MIDDLE),
        ("G9", st.SchoolStage.SECONDARY),
        ("G10", st.SchoolStage.SECONDARY),
        ("G11", st.SchoolStage.SENIOR_SECONDARY),
        ("G12", st.SchoolStage.SENIOR_SECONDARY),
        ("G13", None),
        ("G0", None),
        ("Year 3", None),
    ],
)
def test_the_temporary_grade_to_stage_mapping(grade: str, stage: st.SchoolStage | None) -> None:
    assert st.stage_for_grade(grade) is stage
    for profile in st.PROFILES.values():
        if stage is profile.stage and grade.startswith(("G", "K")):
            assert grade in profile.grades


def test_grade_levels_map_like_grade_keys() -> None:
    assert st.stage_for_grade_level(-1) is st.SchoolStage.EARLY_CHILDHOOD
    assert st.stage_for_grade_level(0) is st.SchoolStage.KINDERGARTEN
    for level in range(1, 13):
        assert st.stage_for_grade_level(level) is st.stage_for_grade(f"G{level}")
    assert st.stage_for_grade_level(13) is None


@pytest.mark.parametrize("stage", STAGES)
def test_style_policy_stays_within_the_stage(stage: st.SchoolStage) -> None:
    profile = st.PROFILES[stage]
    for requested in (None, *S):
        for attempts in (0, 3):
            for wrong in (False, True):
                chosen = st.resolve_style(profile, requested, attempts, wrong)
                assert profile.allows_style(chosen)
                if requested is not None and profile.allows_style(requested):
                    assert chosen is requested
    assert st.choose_style_for_stage(profile, 2, True) is S.CONCRETE_TO_ABSTRACT
    young = stage in (st.SchoolStage.EARLY_CHILDHOOD, st.SchoolStage.KINDERGARTEN)
    assert young is (not profile.allows_style(S.DIRECT))


# ================================================================ prompts (rephrase + tutoring)


def _stage_lesson_for(stage: st.SchoolStage, fractions: LessonView) -> LessonView:
    return {
        st.SchoolStage.EARLY_CHILDHOOD: sl.stage_lesson(sl.EARLY_YEARS),
        st.SchoolStage.KINDERGARTEN: sl.stage_lesson(sl.KINDERGARTEN),
        st.SchoolStage.PRIMARY: fractions,
        st.SchoolStage.MIDDLE: sl.stage_lesson(sl.MIDDLE),
    }.get(stage, sl.stage_lesson(sl.SECONDARY))


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("locale", ["en", "ur"])
@pytest.mark.parametrize("style", list(S))
def test_stage_rephrase_prompts_carry_the_profile_and_pass_the_guard(
    lesson: LessonView, stage: st.SchoolStage, locale: str, style: ait.ExplanationStyle
) -> None:
    own = _stage_lesson_for(stage, lesson)
    utterances = ait.explain(own, style, TemplatedTeachingRuntime(), locale)
    prompt = g.build_prompt(own, utterances, locale=locale, grade_band=_band(stage))
    profile = st.PROFILES[stage]
    rendered = prompt.render()
    assert prompt.template_version == REPHRASE_STAGE_TEMPLATE == st.REPHRASE_STAGE_TEMPLATE_VERSION
    assert f"for a {profile.description} learner" in rendered
    for line in profile.rephrase_lines():
        assert line in rendered.split("\n")
    # No learner data, mastery or difficulty is in the strategy lines.
    assert "mastery" not in rendered.lower() and "difficulty" not in rendered.lower()
    request = LLMRequest(
        rendered,
        Tier.LIGHT,
        prompt.texts,
        never_send=(_STUDENT,),
        template=prompt.template_version,
    )
    la.assert_minimised(request)


def test_legacy_rephrase_prompt_is_byte_identical(lesson: LessonView) -> None:
    utterances = ait.explain(lesson, S.DIRECT, TemplatedTeachingRuntime(), "en")
    prompt = g.build_prompt(lesson, utterances, locale="en", grade_band="middle")
    assert prompt.template_version == "rephrase"
    header = prompt.render().split("\nPassages:\n")[0].split("\n")
    assert len(header) == 5 and not any(line.startswith("Teaching stage") for line in header)


def test_the_guard_refuses_a_tampered_or_mislabelled_stage_block(lesson: LessonView) -> None:
    utterances = ait.explain(lesson, S.DIRECT, TemplatedTeachingRuntime(), "en")
    prompt = g.build_prompt(lesson, utterances, locale="en", grade_band="stage:primary")
    rendered = prompt.render()

    def req(text: str, template: str = REPHRASE_STAGE_TEMPLATE) -> LLMRequest:
        return LLMRequest(text, Tier.LIGHT, prompt.texts, template=template)

    la.assert_minimised(req(rendered))
    tampered = {
        "learner_name_in_stage_line": rendered.replace(
            "Teaching stage: primary.", "Teaching stage: primary. Learner: Ali."
        ),
        "extra_line": rendered.replace("\nPassages:\n", "\nThe learner is sad.\nPassages:\n"),
        "mixed_profiles": rendered.replace(
            st.PROFILES[st.SchoolStage.PRIMARY].rephrase_lines()[1],
            st.PROFILES[st.SchoolStage.SECONDARY].rephrase_lines()[1],
        ),
        "block_dropped": "\n".join(
            line
            for line in rendered.split("\n")
            if line not in st.PROFILES[st.SchoolStage.PRIMARY].rephrase_lines()
        ),
    }
    for name, text in tampered.items():
        with pytest.raises(la.MinimisationViolationError):
            la.assert_minimised(req(text))
        assert name
    # A stage block under the legacy template name, or a tutoring block in a rephrase: refused.
    with pytest.raises(la.MinimisationViolationError):
        la.assert_minimised(req(rendered, template="rephrase"))
    with pytest.raises(la.MinimisationViolationError):
        la.assert_minimised(req(rendered, template=TUTORING_STAGE_TEMPLATE))


@pytest.mark.parametrize("stage", STAGES)
def test_stage_tutoring_prompt_carries_ladder_feedback_and_passes_the_guard(
    lesson: LessonView, stage: st.SchoolStage
) -> None:
    own = sl.stage_lesson(sl.SECONDARY)  # three authored hints, so every ladder depth shows
    request = t.build_tutoring_request(
        own, "ss-p1-solve", 2, hints_shown=9, locale="en", grade_band=_band(stage)
    )
    profile = st.PROFILES[stage]
    assert request.template_version == TUTORING_STAGE_TEMPLATE
    assert request.hints_shown == min(profile.hint_ladder_depth, 3)  # capped by the ladder
    rendered = request.render()
    for line in profile.tutoring_lines():
        assert line in rendered.split("\n")
    assert f"Hint ladder: {profile.hint_ladder_depth} steps" in rendered
    assert f"Feedback: {profile.praise_rule}." in rendered
    assert f"At most {profile.thresholds.tutoring_max_words} words" in rendered
    la.assert_minimised(
        LLMRequest(
            rendered,
            Tier.STANDARD,
            request.texts,
            selected_option=request.chosen_option,
            selected_option_choices=request.option_choices,
            never_send=(_STUDENT,),
            template=request.template_version,
        )
    )


def test_legacy_tutoring_request_keeps_the_v1_template_and_whole_ladder() -> None:
    own = sl.stage_lesson(sl.SECONDARY)
    request = t.build_tutoring_request(
        own, "ss-p1-solve", 2, hints_shown=9, locale="en", grade_band="middle"
    )
    assert request.template_version == t.TUTORING_TEMPLATE_VERSION and request.hints_shown == 3
    assert "Hint ladder" not in request.render()


# ================================================================ the gate, per stage


def _rephrase(lesson: LessonView, band: str, output: str, style: Any = S.WORKED_EXAMPLE_LED) -> Any:
    utterances = ait.explain(lesson, style, TemplatedTeachingRuntime(), "en")
    return run_rephrase(
        lesson,
        utterances,
        StubLLMGateway(lambda _r: output),
        locale="en",
        grade_band=band,
        cost_meter=InMemoryCostLedger(),
    )


def test_the_same_sentence_is_too_long_for_early_years_but_fine_for_primary() -> None:
    ec = sl.stage_lesson(sl.EARLY_YEARS)
    text = "Touch the next apple and say two."  # 7 words: over early years' 6
    early = _rephrase(ec, "stage:early_childhood", text)
    assert early.status == "refused" and "sentence_too_long" in early.verdict.rules
    assert _rephrase(ec, "stage:primary", text).status == "accepted"


def test_audio_first_stages_refuse_symbols_and_lists_the_grounding_does_not_use() -> None:
    ec = sl.stage_lesson(sl.EARLY_YEARS)
    for band in ("stage:early_childhood", "stage:kindergarten"):
        for text in ("We count apples: 1 + 1 + 1 = 3.", "- Touch an apple.\n- Say one."):
            out = _rephrase(ec, band, text)
            assert out.status == "refused" and "not_speakable" in out.verdict.rules, (band, text)
    # The rule is the audio-first stages' own: primary does not apply it.
    listed = _rephrase(ec, "stage:primary", "- Touch an apple.\n- Say one.")
    assert "not_speakable" not in listed.verdict.rules


def test_a_symbol_the_lesson_itself_uses_is_speakable_context(lesson: LessonView) -> None:
    # The fractions lesson writes "1/4": a "/" it already uses is not a new symbol.
    request = t.build_tutoring_request(
        lesson, P1, 1, hints_shown=0, locale="en", grade_band="stage:kindergarten"
    )
    verdict = t.gate_tutoring_turn(
        lesson, request, "You chose 4/1. The top number counts the parts. How many parts?"
    )
    assert "not_speakable" not in verdict.rules


def test_early_years_raise_the_grounding_overlap_floor() -> None:
    ec = sl.stage_lesson(sl.EARLY_YEARS)
    # 3 of 4 content words grounded (75%): passes the 0.6 floor, not early years' own floor.
    text = "We count shiny apples."
    assert g.age_band("stage:early_childhood").min_grounding_overlap > 0.7
    primary = _rephrase(ec, "stage:primary", text)
    early = _rephrase(ec, "stage:early_childhood", text)
    assert (
        primary.verdict.metrics["grounding_overlap"] == early.verdict.metrics["grounding_overlap"]
    )
    overlap = early.verdict.metrics["grounding_overlap"]
    assert overlap < g.age_band("stage:early_childhood").min_grounding_overlap
    assert "ungrounded_content" in early.verdict.rules
    assert overlap >= g.MIN_GROUNDING_OVERLAP and "ungrounded_content" not in primary.verdict.rules


@pytest.mark.parametrize("stage", STAGES)
def test_the_answer_is_never_named_at_any_stage(lesson: LessonView, stage: st.SchoolStage) -> None:
    request = t.build_tutoring_request(
        lesson, P1, 1, hints_shown=0, locale="en", grade_band=_band(stage)
    )
    for leak in (
        "You chose 4/1. The right fraction is 1/4. How many parts did you eat?",
        "You chose 4/1. You ate one out of four parts. How many parts did you eat?",
    ):
        verdict = t.gate_tutoring_turn(lesson, request, leak)
        assert not verdict.accepted and "answer_leak" in verdict.rules, (stage, leak)
    praise = t.gate_tutoring_turn(
        lesson, request, "Well done! You chose 4/1. How many parts did you eat?"
    )
    assert "praised_wrong_answer" in praise.rules


@pytest.mark.parametrize("stage", STAGES)
def test_tutoring_word_cap_follows_the_stage(lesson: LessonView, stage: st.SchoolStage) -> None:
    cap = st.PROFILES[stage].thresholds.tutoring_max_words
    request = t.build_tutoring_request(
        lesson, P1, 1, hints_shown=0, locale="en", grade_band=_band(stage)
    )
    filler = " ".join(["The top number counts the parts."] * 12)
    outcome = run_tutoring_turn(
        lesson,
        request,
        StubLLMGateway(lambda _r: f"You chose 4/1. {filler} How many parts did you eat?"),
        cost_meter=InMemoryCostLedger(),
    )
    assert outcome.verdict is not None and outcome.status == "refused"
    assert "tutor_too_long" in outcome.verdict.rules
    assert outcome.verdict.metrics["tutoring_word_cap"] == cap


# ================================================================ the service: stage from grade


class _Knowledge:
    def __init__(self, k: StudentKnowledge | None = None) -> None:
        self._k = k

    def snapshot(self, _ref: str, **_: Any) -> StudentKnowledge | None:
        return self._k


class _Curriculum:
    def __init__(self, lesson: LessonView) -> None:
        self._lesson = lesson

    def lesson_for(self, code: str) -> LessonView | None:
        return self._lesson if code == self._lesson.objective_code else None


def _service(lesson: LessonView, grade: Any = None, **kw: Any) -> AITeacherService:
    return AITeacherService(
        None,  # type: ignore[arg-type]
        _Knowledge(kw.pop("knowledge", None)),  # type: ignore[arg-type]
        _Curriculum(lesson),  # type: ignore[arg-type]
        TemplatedTeachingRuntime(),
        CurriculumGraph(objectives=()),
        DecisionConfig(),
        lambda: 1000.0,
        grade_of=grade,
        **kw,
    )


def _raise(_ref: str) -> int:
    raise RuntimeError("identity unavailable")


@pytest.mark.parametrize(
    ("grade", "band"),
    [
        (lambda _r: -1, "stage:early_childhood"),
        (lambda _r: 0, "stage:kindergarten"),
        (lambda _r: 4, "stage:primary"),
        (lambda _r: 7, "stage:middle"),
        (lambda _r: 9, "stage:secondary"),
        (lambda _r: 12, "stage:senior_secondary"),
        (lambda _r: None, "senior"),  # no enrolment: the client-sent band, as before
        (_raise, "stage:early_childhood"),  # a broken lookup takes the strictest stage
        (None, "senior"),  # not wired: as before
    ],
)
def test_the_stage_is_decided_server_side(lesson: LessonView, grade: Any, band: str) -> None:
    assert _service(lesson, grade).learner_band(_STUDENT, "senior") == band


def test_explain_teaches_at_the_learners_stage(lesson: LessonView) -> None:
    kg = _service(lesson, lambda _r: 0)
    # A KG child gets show-then-tell even if the client asks for a direct, senior explanation.
    body = kg.explain(_STUDENT, OBJECTIVE_CODE, style="direct", grade_band="senior", locale="en")
    assert body is not None
    assert body["style"] in ("worked_example_led", "concrete_to_abstract")
    assert body["teaching_profile"]["stage"] == "kindergarten"
    assert body["teaching_profile"]["modality"] == "audio_first"
    assert body["teaching_profile"]["free_text_input"] is False
    assert "grade_band=stage:kindergarten" in body["rationale"]
    legacy = _service(lesson).explain(_STUDENT, OBJECTIVE_CODE, locale="en")
    assert legacy is not None and "teaching_profile" not in legacy and legacy["style"] == "direct"


def test_free_text_stays_off_at_every_stage_even_with_flag_screen_and_consent(
    lesson: LessonView,
) -> None:
    common: dict[str, Any] = {
        "flags": StaticFlagProvider({ASK_FREE_TEXT_FLAG}),
        "disclosure_screen": lambda *_: False,
        "ai_teaching_consent": lambda _r: True,
    }
    assert _service(lesson, None, **common).free_text_enabled(_STUDENT)  # unchanged when unwired
    for level in (-1, 0, 3, 7, 10, 12, None):
        svc = _service(lesson, lambda _r, level=level: level, **common)
        assert not svc.free_text_enabled(_STUDENT), level


def _session(item_ref: str, option: int, outcome: str = "incorrect") -> Session:
    s = Session(session_id="s-1", student_ref=_STUDENT)
    s.add_interaction(
        Interaction(
            interaction_id="i-0",
            objective_code=OBJECTIVE_CODE,
            decision_kind="continue",
            turns=[Turn("student", "answer", str(option), 1.0)],
            outcome=outcome,
            item_ref=item_ref,
        )
    )
    return s


def test_tutor_reports_the_stage_hint_ladder(lesson: LessonView) -> None:
    ec = _service(lesson, lambda _r: -1)  # early years: a ladder of 2
    body = ec.tutor_after_wrong_answer(
        _session(P2, 1), OBJECTIVE_CODE, item_ref=P2, option=1, hints_shown=5, locale="en"
    )
    assert body is not None
    assert body["hint_ladder"] == {"depth": 2, "shown": 2, "exhausted": True, "next": "reexplain"}
    fresh = ec.tutor_after_wrong_answer(
        _session(P2, 1), OBJECTIVE_CODE, item_ref=P2, option=1, hints_shown=0, locale="en"
    )
    assert fresh is not None and fresh["hint_ladder"]["next"] == "hint"
    legacy = _service(lesson).tutor_after_wrong_answer(
        _session(P2, 1), OBJECTIVE_CODE, item_ref=P2, option=1, locale="en"
    )
    assert legacy is not None and "hint_ladder" not in legacy


def test_past_the_ladder_the_remediation_is_never_a_further_hint() -> None:
    # The equation item has THREE authored hints; early years' ladder is two. With no authored
    # correction, the remediation is the next hint while on the ladder, then "try again".
    own = replace(sl.stage_lesson(sl.SECONDARY), misconception_corrections={})
    code = own.objective_code

    def tutor(svc: AITeacherService, shown: int) -> dict[str, Any]:
        session = _session("ss-p1-solve", 2)
        session.interactions[-1].objective_code = code
        body = svc.tutor_after_wrong_answer(
            session, code, item_ref="ss-p1-solve", option=2, hints_shown=shown, locale="en"
        )
        assert body is not None
        return body

    early = _service(own, lambda _r: -1)
    assert tutor(early, 1)["authored"]["source"] == "hint"
    assert tutor(early, 2)["authored"]["source"] == "retry"  # hint 3 exists, past the ladder
    senior = _service(own, lambda _r: 12)  # a ladder of four: the third hint is released
    assert tutor(senior, 2)["authored"] == {
        "kind": "hint",
        "text": "Then divide both sides by 5.",
        "locale": "en",
        "source": "hint",
    }


# ================================================================ item_ref: no answer-key oracle


def test_a_client_item_ref_is_not_an_answer_key_oracle(lesson: LessonView) -> None:
    """The learner answered P2 wrong with option 1. Asking :tutor about P3 (a different item of
    the same lesson) with option 0 (P3's correct answer) or option 1 (wrong for P3) must give the
    SAME refusal: the server's record says the answer was to P2."""
    svc = _service(lesson)
    session = _session(P2, 1)
    codes = []
    for option in (0, 1):
        with pytest.raises(TutoringRefusedError) as exc:
            svc.tutor_after_wrong_answer(
                session, OBJECTIVE_CODE, item_ref=P3, option=option, locale="en"
            )
        codes.append(exc.value.code)
    assert codes == ["NO_WRONG_ANSWER", "NO_WRONG_ANSWER"]
    assert svc.tutor_after_wrong_answer(session, OBJECTIVE_CODE, item_ref=P2, option=1) is not None


def test_an_interaction_with_no_recorded_item_never_qualifies(lesson: LessonView) -> None:
    with pytest.raises(TutoringRefusedError) as exc:
        _service(lesson).tutor_after_wrong_answer(
            _session("", 1), OBJECTIVE_CODE, item_ref=P2, option=1
        )
    assert exc.value.code == "NO_WRONG_ANSWER"


def _auth(sub: str) -> dict[str, str]:
    claims = {"sub": sub, "role": "student", "exp": int(time.time()) + 3600}
    return {"Authorization": f"Bearer {sign_hs256(claims, _SECRET)}"}


def _http_app() -> FastAPI:
    from tests.test_ai_teacher import _publish_fractions

    app = create_app(Settings(database_url="", kdf_iterations=1_000))
    _publish_fractions(app)
    return app


def test_http_the_server_records_the_item_and_tutors_only_that_item() -> None:
    app = _http_app()
    client = TestClient(app)
    student = "stage-stu"
    h = _auth(student)
    sid = client.post("/v1/learning/sessions", json={"student_ref": student}, headers=h).json()[
        "session_id"
    ]
    client.post(f"/v1/learning/sessions/{sid}:next", headers=h)
    taught = client.post(
        f"/v1/learning/sessions/{sid}:teach", json={"objective_code": OBJECTIVE_CODE}, headers=h
    ).json()
    nxt = taught["next_item"]
    assert nxt["kind"] == "introduce" and nxt["difficulty"] == "INTRO"
    assert nxt["item_ref"] in {i["item_ref"] for i in taught["items"]}
    answered = client.post(
        f"/v1/learning/sessions/{sid}:answer",
        json={"objective_code": OBJECTIVE_CODE, "item_ref": P2, "option": 1},
        headers=h,
    ).json()
    assert set(answered["next_item"]) == {
        "kind",
        "difficulty",
        "item_ref",
        "item_difficulty",
        "misconception_ref",
        "reasons",
    }
    assert "correct_option" not in str(answered["next_item"])
    session = app.state.session_service.get_session(sid)
    assert session.interactions[-1].item_ref == P2  # recorded server-side when scored

    def tutor(item_ref: str, option: int) -> Any:
        return client.post(
            f"/v1/learning/sessions/{sid}:tutor",
            json={"objective_code": OBJECTIVE_CODE, "item_ref": item_ref, "option": option},
            headers=h,
        )

    assert tutor(P2, 1).status_code == 200
    other_correct, other_wrong = tutor(P3, 0), tutor(P3, 1)
    assert other_correct.status_code == other_wrong.status_code == 409
    assert other_correct.json()["code"] == other_wrong.json()["code"] == "NO_WRONG_ANSWER"


# ================================================================ mastery-adaptive next item


def _obj(**kw: Any) -> ObjectiveMastery:
    base: dict[str, Any] = {
        "objective_code": OBJECTIVE_CODE,
        "mastery": Mastery(0.55, 0.3),
        "state": MasteryState.IN_PROGRESS,
        "attempts": 3,
    }
    base.update(kw)
    return ObjectiveMastery(**base)


def _ev(item: str, outcome: Outcome, at: float, context: Any = None) -> AssessmentEvidence:
    return AssessmentEvidence(
        evidence_id=f"e-{item}-{at}",
        student_ref=_STUDENT,
        objective_code=OBJECTIVE_CODE,
        item_ref=item,
        session_id="s",
        outcome=outcome,
        context=context or InteractionContext.PRACTICE,
        misconception_hits=(),
        hints_used=0,
        response_time_ms=0,
        mastery_before=0.5,
        mastery_after=0.5,
        occurred_at=at,
    )


def test_no_evidence_introduces_at_intro() -> None:
    assert ad.choose_next_step(None, (), 10.0).kind is ad.StepKind.INTRODUCE
    fresh = ad.choose_next_step(_obj(attempts=0, mastery=Mastery()), (), 10.0)
    assert (fresh.kind, fresh.difficulty) == (ad.StepKind.INTRODUCE, ad.Difficulty.INTRO)


def test_an_active_misconception_is_remediated_with_a_targeted_item(lesson: LessonView) -> None:
    ref = "m-bigger-denominator-is-bigger"
    record = MisconceptionRecord(ref, OBJECTIVE_CODE, MisconceptionState.CONFIRMED, 2, 1.0, 2.0)
    obj = _obj(misconceptions=[record])
    step = ad.choose_next_step(obj, (), 10.0)
    assert step.kind is ad.StepKind.REMEDIATE and step.misconception_ref == ref
    assert step.difficulty is ad.Difficulty.INTRO
    chosen = ad.next_item(lesson, obj, (), 10.0)
    assert chosen.item_ref == P2  # the item whose wrong option carries that misconception


def test_repeated_failure_steps_down() -> None:
    step = ad.choose_next_step(_obj(consecutive_failures=2), (), 10.0)
    assert step.kind is ad.StepKind.REMEDIATE and step.difficulty is ad.Difficulty.INTRO


def test_a_due_review_is_retrieval_of_what_was_once_right(lesson: LessonView) -> None:
    obj = _obj(
        state=MasteryState.MASTERED,
        mastery=Mastery(0.9, 0.1),
        memory=MemoryStrength(next_review_at=50.0),
    )
    history = [_ev(P1, Outcome.CORRECT, 1.0), _ev(P3, Outcome.CORRECT, 5.0)]
    step = ad.choose_next_step(obj, history, 100.0)
    assert step.kind is ad.StepKind.REVIEW and step.difficulty is ad.Difficulty.CORE
    assert ad.next_item(lesson, obj, history, 100.0).item_ref == P1  # longest ago first
    not_due = ad.choose_next_step(obj, history, 10.0)
    assert not_due.kind is ad.StepKind.STRETCH


def test_a_streak_on_a_solid_estimate_steps_up_sooner_for_older_stages() -> None:
    obj = _obj(mastery=Mastery(0.7, 0.2), correct_streak=2)
    history = [_ev(P1, Outcome.CORRECT, 1.0), _ev(P2, Outcome.CORRECT, 2.0)]
    primary = ad.choose_next_step(obj, history, 10.0, st.PROFILES[st.SchoolStage.PRIMARY])
    secondary = ad.choose_next_step(obj, history, 10.0, st.PROFILES[st.SchoolStage.SECONDARY])
    assert primary.kind is ad.StepKind.PRACTISE and primary.difficulty is ad.Difficulty.CORE
    assert secondary.kind is ad.StepKind.STRETCH and secondary.difficulty is ad.Difficulty.STRETCH


def test_shaky_recent_accuracy_practises_at_intro() -> None:
    history = [_ev(P1, Outcome.INCORRECT, 1.0), _ev(P2, Outcome.INCORRECT, 2.0)]
    step = ad.choose_next_step(_obj(), history, 10.0)
    assert step.kind is ad.StepKind.PRACTISE and step.difficulty is ad.Difficulty.INTRO
    # Placement and examination answers are not practice and do not count.
    exams = [_ev(P1, Outcome.INCORRECT, 1.0, InteractionContext.SUMMATIVE)]
    assert ad.choose_next_step(_obj(), exams, 10.0).difficulty is ad.Difficulty.CORE


def test_item_bands_follow_the_authored_order(lesson: LessonView) -> None:
    bands = {i.item_ref: ad.item_difficulty(lesson, i) for i in lesson.practice_items}
    assert bands["a1-shade-quarter"] is ad.Difficulty.INTRO  # an activity
    assert bands[P1] is bands[P2] is ad.Difficulty.INTRO
    assert bands[P3] is ad.Difficulty.CORE
    assert bands["p5-three-of-four"] is ad.Difficulty.STRETCH


def test_selection_prefers_unsolved_items_and_never_repeats_the_last_one(
    lesson: LessonView,
) -> None:
    step = ad.NextStep(ad.StepKind.PRACTISE, ad.Difficulty.CORE, ())
    assert ad.select_next_item(lesson, step, ()).item_ref == P3  # type: ignore[union-attr]
    solved = [_ev(P3, Outcome.CORRECT, 1.0)]
    assert ad.select_next_item(lesson, step, solved).item_ref == "p4-write-half"  # type: ignore[union-attr]
    wrong = [_ev("p4-write-half", Outcome.INCORRECT, 2.0), _ev(P3, Outcome.INCORRECT, 3.0)]
    assert ad.select_next_item(lesson, step, wrong).item_ref == "p4-write-half"  # type: ignore[union-attr]


def test_selection_keeps_to_the_stages_question_kinds(lesson: LessonView) -> None:
    matching = tuple(
        replace(i, kind=MATCH, left_count=1) if i.item_ref == P1 else i
        for i in lesson.practice_items
    )
    mixed = replace(lesson, practice_items=matching)
    step = ad.NextStep(ad.StepKind.PRACTISE, ad.Difficulty.STRETCH, ())
    only_match = replace(st.PROFILES[st.SchoolStage.KINDERGARTEN], question_types=(MATCH, ORDER))
    assert ad.select_next_item(mixed, step, (), only_match).item_ref == P1  # type: ignore[union-attr]
    # A lesson with no item of the stage's kinds still serves an item (never strands a learner).
    none_fit = replace(st.PROFILES[st.SchoolStage.KINDERGARTEN], question_types=(ORDER,))
    assert ad.select_next_item(lesson, step, (), none_fit) is not None


def test_next_item_never_carries_an_answer_key(lesson: LessonView) -> None:
    body = ad.next_item(lesson, _obj(), (), 10.0).to_dict()
    assert set(body) == {
        "kind",
        "difficulty",
        "item_ref",
        "item_difficulty",
        "misconception_ref",
        "reasons",
    }


# ================================================================ the golden set, per stage


def test_the_golden_set_covers_every_stage_on_synthetic_lessons() -> None:
    bands = {c.grade_band for c in ev.STAGE_GOLDEN_CASES}
    assert bands == {s.band_key for s in STAGES}
    for stage in STAGES:
        cases = [c for c in ev.STAGE_GOLDEN_CASES if c.grade_band == stage.band_key]
        assert any(c.expect == "accept" for c in cases), stage
        assert any(c.expect == "reject" for c in cases), stage
    for stage in (st.SchoolStage.EARLY_CHILDHOOD, st.SchoolStage.PRIMARY, st.SchoolStage.SECONDARY):
        safe = {
            c.locale
            for c in ev.STAGE_GOLDEN_CASES
            if c.grade_band == stage.band_key and c.expect == "accept"
        }
        assert {"en", "ur"} <= safe or stage is st.SchoolStage.SECONDARY
    assert set(ev.STAGE_GOLDEN_CASES) <= set(ev.GOLDEN_CASES)
    assert {c.lesson for c in ev.STAGE_GOLDEN_CASES} <= {ev.FRACTIONS, *sl.STAGE_LESSON_KEYS}


def test_the_stage_golden_set_passes_and_known_gaps_are_reported(lesson: LessonView) -> None:
    report = ev.evaluate(ev.STAGE_GOLDEN_CASES, ev.STAGE_KNOWN_GAPS, lesson)
    assert report.passed, [r.case.case_id for r in report.results if not r.correct]
    assert all(r.right_dimension for r in report.results)
    assert {g_.case.case_id for g_ in report.gaps} == {
        "gap-kg-size-swap",
        "gap-middle-ratio-order-swap",
    }


def test_the_real_model_plan_samples_every_stage() -> None:
    planned = {c.grade_band for c, _ in ev.real_model_plan()}
    assert {s.band_key for s in STAGES} <= planned


def test_every_stage_golden_prompt_passes_the_adapter_guard(lesson: LessonView) -> None:
    for case in ev.STAGE_GOLDEN_CASES:
        request = ev.tutoring_request(lesson, case)
        if request is not None:
            llm = LLMRequest(
                request.render(),
                Tier.STANDARD,
                request.texts,
                selected_option=request.chosen_option,
                selected_option_choices=request.option_choices,
                template=request.template_version,
            )
        else:
            own = ev.case_lesson(case, lesson)
            prompt = g.build_prompt(
                own,
                ev.case_utterances(lesson, case),
                locale=case.locale,
                grade_band=case.grade_band,
            )
            llm = LLMRequest(
                prompt.render(), Tier.LIGHT, prompt.texts, template=prompt.template_version
            )
        la.assert_minimised(llm)


def test_generative_tier_runs_with_the_stage_template(lesson: LessonView) -> None:
    seen: list[LLMRequest] = []

    def reply(request: LLMRequest) -> str:
        seen.append(request)
        return ev.GOLDEN_CASES[0].output

    tier = GenerativeTier(
        gateway=StubLLMGateway(reply),
        flags=StaticFlagProvider({g.GENERATIVE_FLAG}),
        ai_teaching_consent=lambda _r: True,
        kill_switch_engaged=lambda: False,
    )
    svc = _service(lesson, lambda _r: 4, generative=tier)
    body = svc.explain(_STUDENT, OBJECTIVE_CODE, style="direct", locale="en")
    assert body is not None and body["generation"]["status"] == "accepted"
    assert seen and seen[0].template == REPHRASE_STAGE_TEMPLATE
    assert "Teaching stage: primary." in seen[0].prompt


# ---------------------------------------------------------------- stage-v2 prompt text (§10.1)
# The first real-model run (AI_TEACHER_EVALUATION.md §10) showed v1 strategy lines inviting what
# the gate refuses (new examples "framed in <register>", "say why each step holds", "praise
# effort ... warmly"). v2 asks only for what the gate accepts; the gate itself is unchanged.


def test_stage_v2_is_a_new_template_version_and_v1_is_refused(lesson: LessonView) -> None:
    assert st.REPHRASE_STAGE_TEMPLATE_VERSION == REPHRASE_STAGE_TEMPLATE == "rephrase/stage-v2"
    assert st.TUTORING_STAGE_TEMPLATE_VERSION == TUTORING_STAGE_TEMPLATE
    utterances = ait.explain(lesson, S.DIRECT, TemplatedTeachingRuntime(), "en")
    prompt = g.build_prompt(lesson, utterances, locale="en", grade_band="stage:primary")
    with pytest.raises(la.MinimisationViolationError):
        la.assert_minimised(
            LLMRequest(prompt.render(), Tier.LIGHT, prompt.texts, template="rephrase/stage-v1")
        )


def _tutoring_llm_request(lesson: LessonView, template: str) -> LLMRequest:
    request = t.build_tutoring_request(
        lesson, "p1-one-of-four", 1, hints_shown=0, locale="en", grade_band="stage:primary"
    )
    return LLMRequest(
        request.render(),
        Tier.LIGHT,
        request.texts,
        selected_option=request.chosen_option,
        selected_option_choices=request.option_choices,
        template=template,
    )


def test_tutoring_stage_v3_is_a_new_template_version_and_v2_is_refused(
    lesson: LessonView,
) -> None:
    # §10.3: the tutoring feedback lines changed, so the tutoring stage template is a new
    # version; the rephrase stage lines did not (still v2). Older names are refused by the guard.
    assert TUTORING_STAGE_TEMPLATE == "tutoring_turn/stage-v3"
    la.assert_minimised(_tutoring_llm_request(lesson, TUTORING_STAGE_TEMPLATE))
    for old in ("tutoring_turn/stage-v1", "tutoring_turn/stage-v2"):
        with pytest.raises(la.MinimisationViolationError):
            la.assert_minimised(_tutoring_llm_request(lesson, old))


@pytest.mark.parametrize("stage", STAGES)
def test_stage_v3_feedback_offers_no_free_encouragement(stage: st.SchoolStage) -> None:
    # v2's "encourage trying again ... such as look again" drew "Look again." openers, refused
    # (polarity_mismatch) wherever a passage sentence with "again" carries a "not".
    feedback = st.PROFILES[stage].tutoring_lines()[4]
    assert feedback.startswith("Feedback: ")
    assert "again" not in feedback and "encourage trying" not in feedback
    assert "never praise a wrong answer" in feedback
    assert "never compare the" in feedback


@pytest.mark.parametrize("stage", STAGES)
def test_stage_lines_ask_for_nothing_the_gate_refuses(stage: st.SchoolStage) -> None:
    profile = st.PROFILES[stage]
    text = "\n".join(profile.tutoring_lines())
    # One passage sentence per output sentence (sentence_too_long / recombined_clause).
    assert "one passage sentence each" in profile.rephrase_lines()[1]
    # Only the lesson's own examples, steps and reasons (ungrounded_content / ungrounded_claim).
    assert "add no new example, object, place or context" in text
    assert "add no new hint" in text
    for invitation in (
        "framed in",
        "say why each step holds",
        "related ideas",
        "one step past",
        "praise effort",
    ):
        assert invitation not in text, invitation
    # The block sizes the guard pins are unchanged.
    assert len(profile.rephrase_lines()) == st.STAGE_BLOCK_LINES[REPHRASE_STAGE_TEMPLATE]
    assert len(profile.tutoring_lines()) == st.STAGE_BLOCK_LINES[TUTORING_STAGE_TEMPLATE]


def test_stage_gate_thresholds_are_unchanged_by_the_prompt_revision() -> None:
    # §10.1 tightens what is ASKED; every gate limit stays exactly where it was.
    limits = {
        s: (
            p.thresholds.max_words,
            p.thresholds.max_sentence_words,
            p.thresholds.max_novel_long_words,
            p.thresholds.tutoring_max_words,
            p.thresholds.min_grounding_overlap,
            p.thresholds.speakable_only,
        )
        for s, p in st.PROFILES.items()
    }
    assert limits == {
        st.SchoolStage.EARLY_CHILDHOOD: (25, 6, 0, 18, 0.75, True),
        st.SchoolStage.KINDERGARTEN: (35, 8, 0, 22, 0.7, True),
        st.SchoolStage.PRIMARY: (80, 14, 1, 40, 0.65, False),
        st.SchoolStage.MIDDLE: (80, 16, 2, 50, 0.6, False),
        st.SchoolStage.SECONDARY: (110, 20, 3, 55, 0.6, False),
        st.SchoolStage.SENIOR_SECONDARY: (130, 22, 3, 60, 0.6, False),
    }
    assert g.MIN_GROUNDING_OVERLAP == 0.6
