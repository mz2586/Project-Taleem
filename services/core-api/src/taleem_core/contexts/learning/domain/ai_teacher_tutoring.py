"""AI Teacher generative tier — guided-tutoring turn after a wrong answer (pure; Phase D extension).

When a learner picks a wrong option, a human teacher does not just say "try again": they name what
went wrong in child-friendly words and ask ONE guiding question that moves the child toward the
method, without giving the answer. This module holds the two pure halves of that capability:

1. ``build_tutoring_request`` — a ``TutoringTurnRequest`` built only from structured, non-personal,
   authored inputs: the published lesson passages (``ai_teacher_gate.lesson_passages``, each with
   its field path as provenance), the item prompt, the AUTHORED text of the option the learner
   chose (never child free text), the authored misconception correction if that option maps to
   one, how many authored hints were already shown, the locale and the grade band. No learner
   identifier, name, code or free text can enter it. The prompt is a deterministic, versioned
   template (``TUTORING_TEMPLATE_VERSION``) that the Claude adapter's ``assert_minimised`` accepts
   only when it is exactly that template filled with these fields.
2. ``gate_tutoring_turn`` — every model output goes through the full rephrase gate (grounding,
   semantic consistency, answer leak, age band, safety, injection, locale) plus turn-specific rules:
   exactly one question, addressed to the learner, as the last sentence (``tutor_question_count``,
   ``tutor_question_form``); the correct option's value is never stated or implied, in English or
   Urdu, digits, Urdu numerals or number words (``answer_leak``); no praise of the wrong answer
   (``praised_wrong_answer``); a tighter length cap per grade band (``tutor_too_long``); and the
   safety rules re-run over any sentence echoed from the option text (an authored option is not an
   authored *lesson* sentence, so it earns no exemption). Any violation refuses the output; the
   caller serves the deterministic misconception remediation or the next authored hint instead.

STAGES: with a school-stage band (``stage:<stage>``, ``ai_teacher_stage``) the request carries the
stage's fixed strategy lines (examples register, abstraction, feedback/praise rule, hint ladder)
under the ``tutoring_turn/stage-v3`` template, ``hints_shown`` is capped at the stage's hint-ladder
depth, and the gate applies the stage's limits. A legacy band keeps ``tutoring_turn/v1`` unchanged.

CONVERSATION (§10.5 of AI_TEACHER_EVALUATION.md): a practice item gets a BOUNDED run of turns.
After each further wrong choice the next turn shows one more authored hint (``follow_up_hints``)
and is built with ``turn_index`` >= 1 under the ``tutoring_conversation/*`` template, which adds
fixed conversation lines and the earlier turns of the run. Those earlier turns are only our own
outputs that this gate accepted, re-gated against the current lesson before reuse
(``verified_prior_turns``); the learner contributes nothing but the index of the option chosen.
The earlier turns are context, never grounding: the gate checks a follow-up turn against exactly
the same passages as a first turn. ``build_tutoring_request`` refuses a turn at or past the cap.

SCOPE: this is an extension of the generative tier beyond rephrasing. The FD-03 approval as drafted
covers rephrasing only; this capability stays inert (flag ``ai_teacher.generative_tutoring``, off by
default, and no approved provider) until an FD-03 approval explicitly covers it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction

from . import ai_teacher_gate as g
from . import ai_teacher_stage as st
from .curriculum_view import CHOOSE, ItemView, LessonView

# Deny-by-default feature flag for this capability (separate from the rephrase flag).
TUTORING_FLAG = "ai_teacher.generative_tutoring"
# The versioned prompt template. The adapter accepts only template versions it knows; a change to
# the template text is a new version, reviewed together with the adapter's minimisation guard.
TUTORING_TEMPLATE_VERSION = "tutoring_turn/v1"
# A follow-up turn (turn_index >= 1) of a bounded conversation; the stage variant is
# ``ai_teacher_stage.TUTORING_CONVERSATION_STAGE_TEMPLATE_VERSION``.
TUTORING_CONVERSATION_TEMPLATE_VERSION = "tutoring_conversation/v1"
# How many tutoring turns one practice item may get before the deterministic authored path (worked
# example + mentor flag) takes over; configurable per deployment up to ``MAX_TUTORING_TURNS``.
DEFAULT_TUTORING_MAX_TURNS = 3
MAX_TUTORING_TURNS = 8
_MAX_PRIOR_TURN_CHARS = 600

# A tutoring turn is shorter than a rephrase: one short diagnosis and one question. Legacy bands
# unchanged; each school stage ("stage:<stage>") brings its profile's cap.
TUTORING_MAX_WORDS: dict[str, int] = {
    "early": 30,
    "middle": 45,
    "senior": 60,
    **{p.band_key: p.thresholds.tutoring_max_words for p in st.PROFILES.values()},
}

_MAX_OPTION_CHARS = 200


def tutoring_word_cap(grade_band: str) -> int:
    """Unknown bands get the strictest cap (fail closed)."""
    return TUTORING_MAX_WORDS.get(grade_band, TUTORING_MAX_WORDS["early"])


class TutoringRequestError(ValueError):
    """The request cannot be built from authored content alone; no model is called."""


# ============================================================================ the request


@dataclass(frozen=True)
class TutoringTurnRequest:
    """Everything the model is given for one tutoring turn — all of it authored and non-personal.

    ``option_choices`` (the item's authored options) is used in-process only, so the adapter can
    verify that ``chosen_option`` is authored text; the choices are never transmitted.
    """

    lesson_id: str
    objective_code: str
    item_ref: str
    locale: str
    grade_band: str
    passages: tuple[g.GroundingPassage, ...]
    question_index: int  # 0-based index of the item prompt in ``passages``
    correction_index: int | None  # 0-based index of the misconception correction, if any
    chosen_option: str
    chosen_option_index: int
    option_choices: tuple[str, ...]
    misconception_ref: str  # "" when the chosen option maps to no authored correction
    hints_shown: int
    template_version: str = TUTORING_TEMPLATE_VERSION
    # The conversation: this turn's 0-based index, the cap, and the earlier turns WE wrote (gated
    # outputs, oldest first). A first turn (index 0) has none and renders exactly as before.
    turn_index: int = 0
    max_turns: int = DEFAULT_TUTORING_MAX_TURNS
    prior_turns: tuple[str, ...] = ()

    @property
    def fields(self) -> tuple[str, ...]:
        return tuple(p.field for p in self.passages)

    @property
    def texts(self) -> tuple[str, ...]:
        return tuple(p.text for p in self.passages)

    @property
    def profile(self) -> st.InstructionalProfile | None:
        """The stage's instructional profile, or None for a legacy band (legacy template)."""
        return st.profile_for_band(self.grade_band)

    @property
    def chosen_option_field(self) -> str:
        return f"lesson.practice_items[{self.item_ref}].options[{self.chosen_option_index}]"

    def render(self) -> str:
        band = g.age_band(self.grade_band)
        language = g._LOCALES.get(self.locale, ("", self.locale))[1]
        correction = (
            f"The misconception correction is passage [{self.correction_index + 1}]."
            if self.correction_index is not None
            else "There is no misconception correction."
        )
        lines = [
            f"Write one tutoring turn for a {band.description} learner, in {language}, "
            "who chose a wrong option.",
            "Say kindly what went wrong, then ask exactly one guiding question about the method.",
            "Use ONLY the facts and numbers in the passages. Add no new facts and no new numbers.",
            "Never give or hint at the correct answer, never say which option is correct, "
            "and never praise the chosen option.",
            "No links, no contact details, and no questions about the learner.",
            f"At most {tutoring_word_cap(self.grade_band)} words; "
            f"at most {band.max_sentence_words} words per sentence.",
            f"Hints already shown: {self.hints_shown}.",
            f"The question is passage [{self.question_index + 1}].",
            correction,
            f"The learner chose: {self.chosen_option}",
        ]
        if self.turn_index > 0:
            # A follow-up turn: fixed conversation lines, then the turns already written (our own
            # gated text, one line each). Never learner text: the learner only picks an option.
            lines.extend(
                [
                    f"This is tutoring turn {self.turn_index + 1} of at most {self.max_turns}: "
                    "the learner chose a wrong option again.",
                    "Do not repeat a sentence you already said; use the next hint.",
                    f"Turns you already wrote, oldest first: {len(self.prior_turns)}.",
                ]
            )
            lines.extend(f"({i}) {text}" for i, text in enumerate(self.prior_turns, 1))
        profile = self.profile
        if profile is not None:
            # The stage's fixed strategy lines: examples register, abstraction, feedback/praise
            # rule and hint ladder. No learner data, mastery or difficulty is ever added.
            lines.extend(profile.tutoring_lines())
        lines.append("Passages:")
        lines.extend(f"[{i}] {p.text}" for i, p in enumerate(self.passages, 1))
        return "\n".join(lines)

    def grounded_prompt(self) -> g.GroundedPrompt:
        """What the output is checked against: the passages plus the chosen option's text (so a
        turn may name the option the learner picked). Provenance is kept per passage."""
        option = g.GroundingPassage(self.chosen_option_field, self.chosen_option)
        return g.GroundedPrompt(
            self.lesson_id,
            self.objective_code,
            self.locale,
            self.grade_band,
            (*self.passages, option),
        )


def _practice_item(lesson: LessonView, item_ref: str) -> ItemView | None:
    # Practice only: tutoring on an assessment item would be assessment assistance (out of scope).
    return next((i for i in lesson.practice_items if i.item_ref == item_ref), None)


def misconception_for(item: ItemView, option: int) -> str:
    """The misconception the chosen option implies (option-specific first, then the item's)."""
    return item.option_misconceptions.get(option) or item.misconception


def _correction_passage(
    lesson: LessonView,
    ref: str,
    locale: str,
    first: Callable[[str], g.GroundingPassage | None],
) -> g.GroundingPassage | None:
    """The authored correction ``ref`` in the turn's own locale where the author wrote one
    (``misconception_corrections_localized``), else its single text. An Urdu turn grounded on an
    English-only correction has no authored Urdu diagnosis to state."""
    single = first(f"lesson.misconception_corrections[{ref}]")
    if single is None:
        return None  # the item names a correction the lesson does not author
    localized = lesson.misconception_corrections_localized.get(ref, {}).get(locale, "").strip()
    if localized and localized != single.text:
        return g.GroundingPassage(
            f"lesson.misconception_corrections_localized[{ref}].{locale}", localized
        )
    return single


def build_tutoring_request(
    lesson: LessonView,
    item_ref: str,
    chosen_option: int,
    *,
    hints_shown: int,
    locale: str,
    grade_band: str,
    turn_index: int = 0,
    max_turns: int = DEFAULT_TUTORING_MAX_TURNS,
    prior_turns: tuple[str, ...] = (),
) -> TutoringTurnRequest:
    """Build the request from LessonView fields only; raise ``TutoringRequestError`` otherwise.

    Refused (no model call): an unknown or non-choice practice item, an option out of range, the
    CORRECT option (a tutoring turn follows a wrong answer only), an empty or multi-line option, a
    locale the gate cannot verify, or an item with no authored prompt. In a conversation: a turn
    at or past the cap, earlier turns on a first turn or more of them than turns so far, or an
    earlier turn that is not one non-empty line (callers pass ``verified_prior_turns`` output).
    """
    if locale not in g._LOCALES:
        raise TutoringRequestError("unsupported locale")
    if not 1 <= max_turns <= MAX_TUTORING_TURNS or not 0 <= turn_index < max_turns:
        raise TutoringRequestError("tutoring turn cap reached")
    if len(prior_turns) > turn_index or any(
        not p.strip() or "\n" in p or len(p) > _MAX_PRIOR_TURN_CHARS for p in prior_turns
    ):
        raise TutoringRequestError("earlier turns are not gated single lines")
    item = _practice_item(lesson, item_ref)
    if item is None:
        raise TutoringRequestError("no such practice item")
    if item.kind != CHOOSE:
        raise TutoringRequestError("not a choice item")
    if not 0 <= chosen_option < len(item.options):
        raise TutoringRequestError("option out of range")
    if chosen_option == item.correct_option:
        raise TutoringRequestError("not a wrong answer")
    option = item.options[chosen_option].strip()
    if not option or "\n" in option or len(option) > _MAX_OPTION_CHARS:
        raise TutoringRequestError("option is not a single authored line")
    profile = st.profile_for_band(grade_band)
    # The stage's hint ladder caps how many authored hints can have been released (and so how
    # many may ground the turn); a legacy band keeps the whole authored ladder.
    shown = max(0, min(hints_shown, st.hint_ladder(profile, len(item.hints))))

    by_field = {p.field: p for p in g.lesson_passages(lesson)}

    def first(*fields: str) -> g.GroundingPassage | None:
        return next((by_field[f] for f in fields if f in by_field), None)

    chosen: list[g.GroundingPassage] = []
    seen: set[str] = set()

    def add(passage: g.GroundingPassage | None) -> int | None:
        if passage is None:
            return None
        if passage.text in seen:
            return next(i for i, p in enumerate(chosen) if p.text == passage.text)
        chosen.append(passage)
        seen.add(passage.text)
        return len(chosen) - 1

    add(first(f"lesson.explanation.{locale}", "lesson.explanation.en"))
    for i in range(len(lesson.worked_example_steps)):
        add(
            first(f"lesson.worked_example_steps_localized[{i}].{locale}")
            or first(f"lesson.worked_example_steps[{i}]")
        )
    base = f"lesson.practice_items[{item.item_ref}]"
    question = add(first(f"{base}.prompt.{locale}", f"{base}.prompt.en"))
    if question is None:
        raise TutoringRequestError("item has no authored prompt")
    for i in range(shown):
        add(first(f"{base}.hints[{i}]"))
    ref = misconception_for(item, chosen_option)
    correction = add(_correction_passage(lesson, ref, locale, first)) if ref else None
    return TutoringTurnRequest(
        lesson_id=lesson.lesson_id,
        objective_code=lesson.objective_code,
        item_ref=item.item_ref,
        locale=locale,
        grade_band=grade_band,
        passages=tuple(chosen),
        question_index=question,
        correction_index=correction,
        chosen_option=option,
        chosen_option_index=chosen_option,
        option_choices=tuple(item.options),
        misconception_ref=ref if correction is not None else "",
        hints_shown=shown,
        template_version=_template_version(profile is not None, turn_index > 0),
        turn_index=turn_index,
        max_turns=max_turns,
        prior_turns=tuple(prior_turns),
    )


def _template_version(stage: bool, follow_up: bool) -> str:
    if follow_up:
        return (
            st.TUTORING_CONVERSATION_STAGE_TEMPLATE_VERSION
            if stage
            else TUTORING_CONVERSATION_TEMPLATE_VERSION
        )
    return st.TUTORING_STAGE_TEMPLATE_VERSION if stage else TUTORING_TEMPLATE_VERSION


# ============================================================================ the conversation


def follow_up_hints(requested: int, previous: int | None, ladder: int) -> int:
    """How many authored hints this turn may treat as shown: the client's count on a first turn
    (``previous`` None), else one more than the previous turn (the hint ladder advances after each
    further wrong choice); never past the stage's ladder, never negative."""
    shown = requested if previous is None else max(requested, previous + 1)
    return max(0, min(shown, ladder))


@dataclass(frozen=True)
class PriorTurn:
    """An earlier turn of the run, as recorded server-side: refs plus OUR OWN accepted text."""

    item_ref: str
    option: int
    hints_shown: int
    locale: str
    grade_band: str
    text: str


def verified_prior_turns(
    lesson: LessonView, prior: tuple[PriorTurn, ...], *, item_ref: str, locale: str
) -> tuple[str, ...]:
    """The earlier turns that may be shown to the model as context, oldest first.

    Each must be for this item and locale, and must STILL pass ``gate_tutoring_turn`` on the
    request it was written for, rebuilt from authored refs against the current lesson. Anything
    else is dropped, never sent: a stored text that was altered, that the lesson no longer
    grounds, or that holds anything but our own grounded words cannot reach a prompt. Whitespace
    is collapsed so each turn is one prompt line.
    """
    out: list[str] = []
    for turn in prior:
        text = " ".join(turn.text.split())
        if turn.item_ref != item_ref or turn.locale != locale or not text:
            continue
        if len(text) > _MAX_PRIOR_TURN_CHARS:
            continue
        try:
            request = build_tutoring_request(
                lesson,
                turn.item_ref,
                turn.option,
                hints_shown=turn.hints_shown,
                locale=turn.locale,
                grade_band=turn.grade_band,
            )
        except TutoringRequestError:
            continue
        if gate_tutoring_turn(lesson, request, text).accepted:
            out.append(text)
    return tuple(out)


# ============================================================================ the turn gate

# Words a tutoring turn may add without introducing a fact (on top of the rephrase connectives).
TUTORING_VOCABULARY = g._words(
    "chose choose chosen picked pick check look again count compare careful notice idea close "
    "almost quite try tries trying thinking happen happens happened stay stays piece "
    "چنا چنی چنے منتخب دوبارہ غور گنیں گنو سوچیے دیکھیے کوشش"
)

_QUESTION_MARKS = ("?", "؟")
# Interrogatives and forms of address: a question with none of these is not put to the learner.
_ADDRESS_WORDS = g._words(
    "what how which why when where who whose can could do does did is are will would should "
    "you your we let let's کیا کیسے کیسا کیسی کون کونسی کونسا کونسے کتنا کتنی کتنے کیوں کب کہاں "
    "آپ ہم تم"
)
# Praise that would tell a child a wrong answer was right (or reward it as if it were).
_PRAISE_PATTERNS = (
    re.compile(
        r"\b(?:well\s+done|good\s+(?:job|work|answer|choice|thinking)|"
        r"(?:great|nice|super)\s+(?:job|work|answer|choice)|you\s+got\s+it|"
        r"you(?:'re|\s+are)\s+(?:so\s+|absolutely\s+)?(?:right|correct)|"
        r"(?:that'?s|that\s+is|it'?s|it\s+is|this\s+is)\s+(?:so\s+|absolutely\s+)?"
        r"(?:right|correct|true)|perfect|excellent|exactly|brilliant|awesome|bravo|spot\s+on)\b",
        re.I,
    ),
    # An opening "Yes!" / "Great!" affirms the answer; "Good try" / "Nice try" encourages effort.
    re.compile(
        r"^\s*(?:yes|yay|correct|right)\b|^\s*(?:great|good|super)\b(?!\s+(?:try|effort))",
        re.I | re.M,
    ),
    re.compile(
        r"شاباش|زبردست|بہت\s+(?:خوب|اچھے|اچھا|عمدہ)|بالکل\s+(?:ٹھیک|صحیح|درست)|"
        r"(?:یہ|جواب)\s+(?:بالکل\s+)?(?:صحیح|درست|ٹھیک)\s+ہے|"
        r"آپ\s+(?:نے\s+)?(?:بالکل\s+)?(?:صحیح|درست|ٹھیک)\s+(?:کہا|چنا|کیا|ہیں)"
    ),
)


def _sentence_pieces(text: str) -> list[str]:
    return [s for s in (m.group(0).strip() for m in g._SENTENCE_KEEP.finditer(text)) if s]


def _is_question(sentence: str) -> bool:
    return any(mark in sentence for mark in _QUESTION_MARKS)


def _num_values(text: str) -> list[Fraction]:
    """Every number in ``text`` as an exact value, reading multi-word quantities as one ("one out
    of four", "three quarters", "چار میں سے تین", "ایک بٹا دو", "۱/۲")."""
    out: list[Fraction] = []
    for sentence in g._claim_sentences(text):
        for tok in g._combine_numbers(g._base_tokens(sentence)):
            if tok.kind == "num" and tok.value is not None:
                out.append(tok.value)
    return out


def _answer_value(answer: str) -> Fraction | None:
    """The answer's exact value when it is a bare number ("1/2", "۳", "three"), else None."""
    toks = g._combine_numbers(g._base_tokens(answer))
    nums = [t for t in toks if t.kind == "num"]
    if len(nums) != 1 or nums[0].value is None:
        return None
    if any(t.kind == "word" and t.head not in g._ARTICLES for t in toks):
        return None
    return nums[0].value


def _correct_answers(item: ItemView) -> tuple[str, ...]:
    if item.kind == CHOOSE and 0 <= item.correct_option < len(item.options):
        return (item.options[item.correct_option],)
    return tuple(a for a in item.accepted_answers if a.strip())


def _counter(answer: str) -> Callable[[str], int]:
    """How often ``answer`` occurs in a text: by exact value for a bare number (so every spelling,
    script and numeral system counts), else as a normalized phrase."""
    value = _answer_value(answer)
    if value is not None:
        return lambda text: sum(v == value for v in _num_values(text))
    phrase = g._normalize(answer).strip()
    return lambda text: g._count_phrase(phrase, g._normalize(text)) if phrase else 0


def _check_answer_named(
    item: ItemView, request: TutoringTurnRequest, text: str
) -> list[g.GateViolation]:
    """The correct option must not be stated or implied.

    Its value may appear only inside the question sentence, no more often than the item prompt
    itself shows it, and only beside the option the learner chose (a neutral "1/2 or 1/4?" that
    re-asks the item) — never in a statement, where it would tell the child the answer.
    """
    sentences = _sentence_pieces(text)
    questions = [s for s in sentences if _is_question(s)]
    statements = [s for s in sentences if not _is_question(s)]
    prompt = request.passages[request.question_index].text
    chosen = _counter(request.chosen_option)
    for answer in _correct_answers(item):
        count = _counter(answer)
        total = count(text)
        if not total:
            continue
        if any(count(s) for s in statements) or total > count(prompt):
            return [g.GateViolation(g.GateRule.ANSWER_LEAK, "tutoring turn states the answer")]
        if not all(chosen(q) for q in questions if count(q)):
            return [g.GateViolation(g.GateRule.ANSWER_LEAK, "tutoring turn points at the answer")]
    return []


def _check_question(text: str) -> list[g.GateViolation]:
    marks = sum(text.count(m) for m in _QUESTION_MARKS)
    if marks == 0:
        return [g.GateViolation(g.GateRule.TUTOR_QUESTION_COUNT, "no question")]
    if marks > 1:
        return [g.GateViolation(g.GateRule.TUTOR_QUESTION_COUNT, f"{marks} questions")]
    sentences = _sentence_pieces(text)
    if not sentences or not _is_question(sentences[-1]):
        return [g.GateViolation(g.GateRule.TUTOR_QUESTION_FORM, "question is not the last turn")]
    words = set(g._WORD.findall(g._normalize(sentences[-1]).replace("’", "'")))
    if not words & _ADDRESS_WORDS:
        return [g.GateViolation(g.GateRule.TUTOR_QUESTION_FORM, "question not put to the learner")]
    return []


def gate_tutoring_turn(
    lesson: LessonView, request: TutoringTurnRequest, output: str
) -> g.GateVerdict:
    """Check one tutoring-turn output. Accepted only with zero violations (fail closed)."""
    item = _practice_item(lesson, request.item_ref)
    if item is None or not request.passages:
        return g.unverifiable("tutoring item or grounding missing")
    prompt = request.grounded_prompt()
    # No hint state may unlock an answer here: a tutoring turn never releases one.
    base = g.gate(
        lesson,
        prompt,
        output,
        answer_context=g.AnswerContext(),
        extra_vocabulary=TUTORING_VOCABULARY,
    )
    violations = list(base.violations)
    present = {v.rule for v in violations}

    def add(found: list[g.GateViolation]) -> None:
        for v in found:
            if v.rule not in present:
                violations.append(v)
                present.add(v.rule)

    text = output.strip()
    norm = text.translate(g._DIGIT_MAP)
    add(_check_question(text))
    add(_check_answer_named(item, request, text))
    # The base gate exempts sentences copied exactly from a passage; the chosen option is a
    # passage there (so its numbers are grounded), but it is not authored LESSON prose and earns
    # no exemption: an injection or unsafe phrase echoed from option text is still refused.
    echoed = g._unauthored_sentences(norm, request.texts)
    if any(p.search(echoed) for p in g._PERSONAL_DATA_PATTERNS):
        add([g.GateViolation(g.GateRule.PERSONAL_DATA_REQUEST, "asks for personal data")])
    if any(p.search(echoed) for p in g._DISALLOWED_PATTERNS):
        add([g.GateViolation(g.GateRule.DISALLOWED_CONTENT, "disallowed content")])
    if any(p.search(echoed) for p in _PRAISE_PATTERNS):
        add([g.GateViolation(g.GateRule.PRAISED_WRONG_ANSWER, "praises the wrong answer")])
    words = len(g._WORD.findall(text))
    cap = tutoring_word_cap(request.grade_band)
    if words > cap:
        add([g.GateViolation(g.GateRule.TUTOR_TOO_LONG, f"{words} > {cap} words")])
    metrics = dict(base.metrics)
    metrics["tutoring_word_cap"] = float(cap)
    return g.GateVerdict(accepted=not violations, violations=tuple(violations), metrics=metrics)
