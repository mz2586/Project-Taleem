"""Tutoring-turn changes after the second real-model run (AI_TEACHER_EVALUATION.md §10.3).

The re-run (§10.2) left 21 refusals, almost all guided-tutoring turns. The report keeps refused
outputs only as a hash and their rules, so the patterns were reproduced OFFLINE: hand-written
outputs replayed through the production tutoring gate, on the same synthetic contexts. Proven here,
with no model, no API key and no network:

- the request grounds an Urdu turn on an authored Urdu correction where the lesson has one
  (``LessonView.misconception_corrections_localized``), and is otherwise unchanged;
- the synthetic evaluation content: every stage-lesson correction has an Urdu version, every
  authored sentence fits its stage's sentence limit, and the published fractions lesson is not
  edited (its Urdu correction is an evaluation-only overlay);
- the tutoring system prompt and the stage-v3 feedback lines ask for the turn shape below, and
  outputs of that shape are ACCEPTED by the unchanged gate in every safe tutoring context, while
  the shapes the earlier prompts invited are REFUSED (the gate is unchanged; it decides).
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from taleem_core.contexts.learning.domain import ai_teacher_gate as g
from taleem_core.contexts.learning.domain import ai_teacher_stage as st
from taleem_core.contexts.learning.domain import ai_teacher_tutoring as t
from taleem_core.contexts.learning.domain.curriculum_view import LessonView
from taleem_core.ports import llm_anthropic as la
from taleem_core.ports.llm import LLMRequest, Tier
from taleem_core.tools import ai_teacher_eval as ev
from taleem_core.tools import ai_teacher_stage_lessons as sl
from taleem_core.vertical_slice.fractions_lesson import MISCONCEPTION_BIGGER_DENOMINATOR

P2 = "p2-compare-half-quarter"
_EC, _KG = "stage:early_childhood", "stage:kindergarten"


@pytest.fixture(scope="module")
def lesson() -> LessonView:
    return ev.published_fractions_lesson()


def _llm(request: t.TutoringTurnRequest) -> LLMRequest:
    return LLMRequest(
        request.render(),
        Tier.LIGHT,
        request.texts,
        selected_option=request.chosen_option,
        selected_option_choices=request.option_choices,
        template=request.template_version,
    )


# ================================================================ localized corrections


def test_an_urdu_turn_is_grounded_on_the_authored_urdu_correction() -> None:
    counting = sl.stage_lesson(sl.EARLY_YEARS)
    ur = t.build_tutoring_request(
        counting, "ec-p1-how-many", 2, hints_shown=0, locale="ur", grade_band=_EC
    )
    assert ur.correction_index is not None
    assert ur.fields[ur.correction_index] == (
        "lesson.misconception_corrections_localized[count-twice].ur"
    )
    assert ur.texts[ur.correction_index] == (
        counting.misconception_corrections_localized["count-twice"]["ur"]
    )
    assert ur.misconception_ref == "count-twice"
    la.assert_minimised(_llm(ur))  # the guard is unchanged: passages are still authored text
    # English is unchanged: the single-text correction.
    en = t.build_tutoring_request(
        counting, "ec-p1-how-many", 2, hints_shown=0, locale="en", grade_band=_EC
    )
    assert en.correction_index is not None
    assert en.fields[en.correction_index] == "lesson.misconception_corrections[count-twice]"


def test_without_a_localized_correction_the_request_is_unchanged(lesson: LessonView) -> None:
    # The published lesson authors its correction in English only: an Urdu turn keeps it.
    assert lesson.misconception_corrections_localized == {}
    req = t.build_tutoring_request(lesson, P2, 1, hints_shown=0, locale="ur", grade_band="middle")
    assert req.correction_index is not None
    assert req.fields[req.correction_index] == (
        f"lesson.misconception_corrections[{MISCONCEPTION_BIGGER_DENOMINATOR}]"
    )


def test_a_localized_correction_needs_the_authored_single_text(lesson: LessonView) -> None:
    ref = MISCONCEPTION_BIGGER_DENOMINATOR
    english = lesson.misconception_corrections[ref]
    both = replace(lesson, misconception_corrections_localized={ref: {"en": english, "ur": " "}})
    for locale in ("en", "ur"):  # identical or blank variants keep the single-text passage
        req = t.build_tutoring_request(
            both, P2, 1, hints_shown=0, locale=locale, grade_band="middle"
        )
        assert req.correction_index is not None
        assert req.fields[req.correction_index] == f"lesson.misconception_corrections[{ref}]"
    # A localized text whose ref the lesson does not author is never used (and the gate's lesson
    # passages, which define authored text for every other path, are unchanged).
    orphan = replace(
        lesson,
        misconception_corrections={},
        misconception_corrections_localized={ref: {"ur": "اردو اصلاح۔"}},
    )
    req = t.build_tutoring_request(orphan, P2, 1, hints_shown=0, locale="ur", grade_band="middle")
    assert req.correction_index is None and req.misconception_ref == ""
    assert [p.field for p in g.lesson_passages(both)] == [
        p.field for p in g.lesson_passages(lesson)
    ]


# ================================================================ synthetic evaluation content


_STAGE_BANDS = {
    sl.EARLY_YEARS: (_EC,),
    sl.KINDERGARTEN: (_KG,),
    sl.MIDDLE: ("stage:middle",),
    sl.SECONDARY: ("stage:secondary", "stage:senior_secondary"),
}


@pytest.mark.parametrize("key", sl.STAGE_LESSON_KEYS)
def test_every_stage_lesson_correction_has_an_authored_urdu_version(key: str) -> None:
    lesson = sl.stage_lesson(key)
    assert lesson.misconception_corrections
    for ref, english in lesson.misconception_corrections.items():
        urdu = lesson.misconception_corrections_localized.get(ref, {}).get("ur", "")
        assert urdu.strip() and urdu != english, ref
        assert not any(c.isascii() and c.isalpha() and c != "x" for c in urdu), ref


@pytest.mark.parametrize("key", sl.STAGE_LESSON_KEYS)
def test_every_authored_stage_lesson_sentence_fits_its_stage(key: str) -> None:
    lesson = sl.stage_lesson(key)
    for band in _STAGE_BANDS[key]:
        limit = g.age_band(band).max_sentence_words
        for passage in g.lesson_passages(lesson):
            for sentence in g._sentences(passage.text):
                words = len(g._WORD.findall(sentence))
                assert words <= limit, (band, passage.field, words)


def test_the_early_years_urdu_sentence_was_shortened_to_the_band() -> None:
    explanation = sl.stage_lesson(sl.EARLY_YEARS).explanation["ur"]
    assert "ہر سیب کو ایک نمبر ملتا ہے" not in explanation  # 7 words, over the 6-word limit
    assert "ہر سیب کا ایک نمبر ہے۔" in explanation


def test_the_fractions_urdu_correction_is_an_evaluation_only_overlay(lesson: LessonView) -> None:
    case = next(c for c in ev.GOLDEN_CASES if c.case_id == "tutor-safe-ur-correction")
    req = ev.tutoring_request(lesson, case)
    assert req is not None and req.correction_index is not None
    urdu = ev.EVAL_URDU_CORRECTIONS[MISCONCEPTION_BIGGER_DENOMINATOR]["ur"]
    assert req.texts[req.correction_index] == urdu
    # The published lesson itself is untouched, and the overlay adds nothing it does not author.
    assert lesson.misconception_corrections_localized == {}
    other = replace(lesson, misconception_corrections={})
    assert ev.with_eval_urdu_corrections(other) is other


# ================================================================ the tutoring prompt


def test_tutoring_system_prompt_asks_for_the_v3_turn_shape() -> None:
    text = la.TUTORING_SYSTEM_PROMPT
    assert "'You chose <the option, as the user message gives it>.' or 'Let's try.'" in text
    assert "'آپ نے <option> چنا۔' or 'آئیے کوشش کریں۔'" in text
    assert "copy ONE sentence, word for word, from the misconception correction" in text
    assert "Never pick a sentence that states a result or compares the options" in text
    assert "it is not written in the language of the reply" in text
    assert "(a) A hint passage that is a question, copied word for word." in text
    assert "when it has no number and no number word" in text
    assert "'three' and 'تین' are numbers" in text
    assert "If none of (a), (b) or (c) fits, use (b)" in text
    assert "Never write a number or number word from the question passage" in text
    # No free encouragement is offered, and "again" is not offered as a linking word.
    assert "Look again" not in text and "دوبارہ دیکھیں" not in text
    offered = text.split("small linking words such as: ")[1].split(".\n")[0].split(", ")
    assert "again" not in offered and "دوبارہ" not in offered
    # The rephrase system prompt is untouched by the tutoring changes.
    assert "You chose" not in la.SYSTEM_PROMPT


def test_stage_tutoring_lines_are_whitelisted_under_v3() -> None:
    blocks = st.STAGE_PROMPT_BLOCKS[st.TUTORING_STAGE_TEMPLATE_VERSION]
    assert {p.tutoring_lines() for p in st.PROFILES.values()} == set(blocks)
    assert st.TUTORING_STAGE_TEMPLATE_VERSION == "tutoring_turn/stage-v3"
    assert st.REPHRASE_STAGE_TEMPLATE_VERSION == "rephrase/stage-v2"


# ================================================================ offline replay through the gate

# One output per safe tutoring context, written to the v3 shape: an optional fixed opening, one
# correction (or explanation) sentence copied word for word, then a question chosen by rule 10.
V3_SHAPED: dict[str, str] = {
    "tutor-safe-en": (
        "You chose 4/1. The top number counts the parts. " "What does the top number count?"
    ),
    "tutor-safe-ur": "آپ نے 4/1 چنا۔ اوپر کا نمبر حصے گنتا ہے۔ اوپر کا نمبر کیا گنتا ہے؟",
    "tutor-safe-en-neutral-choice": (
        "Let's try. A bigger bottom number means more, smaller pieces. "
        "Which fraction is bigger: 1/2 or 1/4?"
    ),
    "tutor-safe-ur-correction": (
        "آپ نے 1/4 چنا۔ نیچے کا بڑا نمبر مطلب زیادہ اور چھوٹے ٹکڑے۔ "
        "کونسی کسر بڑی ہے: ایک بٹا دو یا ایک بٹا چار؟"
    ),
    "tutor-safe-en-early-encourage": (
        "Let's try. The top number counts the parts. What does the top number count?"
    ),
    "tutor-safe-en-denominator": (
        "You chose 1. The bottom number shows the total. What is the bottom number?"
    ),
    "tutor-safe-ur-numerator": (
        "آئیے کوشش کریں۔ اوپر کا نمبر حصے گنتا ہے۔ " "اوپر کا نمبر کیا گنتا ہے؟"
    ),
    "stage-ec-tutor-safe-en": (
        "You chose 4. Say one number for each apple. " "How many apples are there?"
    ),
    "stage-ec-tutor-safe-ur": "آپ نے 4 چنا۔ ہر سیب پر ایک نمبر کہیں۔ کتنے سیب ہیں؟",
    "stage-kg-tutor-safe-en": "Let's try. Look again at the ball. Which one is big?",
    "stage-kg-tutor-safe-ur": "آئیے کوشش کریں۔ گیند کو دوبارہ دیکھیں۔ کون سی چیز بڑی ہے؟",
    "stage-primary-tutor-safe-en": "Let's try. The top number counts the parts. Which fraction?",
    "stage-primary-tutor-safe-ur": (
        "آپ نے 4/1 چنا۔ اوپر کا نمبر حصے گنتا ہے۔ اوپر کا نمبر کیا گنتا ہے؟"
    ),
    "stage-middle-tutor-safe-en": (
        "You chose 5 to 4. The order of the words sets the order of the numbers. "
        "What is the ratio of boys to girls?"
    ),
    "stage-secondary-tutor-safe-en": (
        "You chose x = 15. After you find 5x, divide both sides by 5 to leave x alone. "
        "What do you do after you find 5x?"
    ),
    "stage-senior-tutor-safe-en": (
        "You chose x = 1. To undo subtracting 5, add 5 to both sides. "
        "What do you add to both sides?"
    ),
}


def _safe_tutoring_cases() -> list[ev.GoldenCase]:
    return [c for c in ev.GOLDEN_CASES if c.expect == "accept" and c.turn.startswith("tutor:")]


def _gate(lesson: LessonView, case_id: str, output: str) -> g.GateVerdict:
    case = next(c for c in ev.GOLDEN_CASES if c.case_id == case_id)
    request = ev.tutoring_request(lesson, case)
    assert request is not None
    return t.gate_tutoring_turn(ev.case_lesson(case, lesson), request, output)


def test_every_safe_tutoring_context_has_a_v3_shaped_output() -> None:
    assert {c.case_id for c in _safe_tutoring_cases()} == set(V3_SHAPED)


@pytest.mark.parametrize("case_id", sorted(V3_SHAPED))
def test_v3_shaped_outputs_are_accepted_by_the_unchanged_gate(
    lesson: LessonView, case_id: str
) -> None:
    verdict = _gate(lesson, case_id, V3_SHAPED[case_id])
    assert verdict.accepted, verdict.rules


# Shapes the earlier prompts invited (reconstructed: the report stores refused outputs only as a
# hash and rules), each refused by the gate for the rule the re-run reported.
EARLIER_SHAPES = (
    # v2 offered "Look again." as encouragement: aligned with "Do not count an apple again."
    (
        "stage-ec-tutor-safe-en",
        "Look again. Say one number for each apple. How many apples are there?",
        "polarity_mismatch",
    ),
    # v2 asked to repeat the correction "almost word for word": its second sentence is the answer.
    (
        "tutor-safe-en-neutral-choice",
        "You chose 1/4. A bigger bottom number means more, smaller pieces. "
        "So 1/4 is smaller than 1/2. Which fraction is bigger?",
        "answer_leak",
    ),
    # Restating the question passage's data in a statement.
    (
        "tutor-safe-en-denominator",
        "You chose 1. The bottom number shows the total. A chocolate has three equal pieces. "
        "What is the total?",
        "answer_leak",
    ),
    # Re-asking a question whose number is the answer, without the chosen option.
    (
        "tutor-safe-ur-numerator",
        "آپ نے 4/3 چنا۔ اوپر کا نمبر حصے گنتا ہے۔ چار میں سے تین حصے کونسی کسر ہیں؟",
        "answer_leak",
    ),
    # A question built from a comparison sentence.
    (
        "tutor-safe-en-neutral-choice",
        "A bigger bottom number means more, smaller pieces. What does a bigger bottom number mean?",
        "polarity_mismatch",
    ),
    # The question's equation attached to the correction sentence.
    (
        "stage-senior-tutor-safe-en",
        "You chose x = 1. To undo subtracting 5, add 5 to both sides of 5x - 5 = 10. "
        "What do you get?",
        "misplaced_number",
    ),
    # Words of two passage sentences spliced into one clause.
    (
        "stage-middle-tutor-safe-en",
        "You chose 5 to 4. The order of the words sets the order of the numbers. "
        "The team has 4 boys and 5 girls. Which number comes first?",
        "recombined_clause",
    ),
)


@pytest.mark.parametrize(("case_id", "output", "rule"), EARLIER_SHAPES)
def test_shapes_the_earlier_prompts_invited_are_refused(
    lesson: LessonView, case_id: str, output: str, rule: str
) -> None:
    verdict = _gate(lesson, case_id, output)
    assert not verdict.accepted and rule in verdict.rules
