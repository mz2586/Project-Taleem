"""AI Teacher instructional-strategy profiles, one per school stage (pure data + selection).

One AI Teacher engine serves every learner from early years to senior secondary. What changes with
the learner's stage is not the engine but its *strategy*: how an explanation is arranged, how much
a child is asked to read, whether the text is meant to be heard, which examples and how abstract,
how long the graduated hint ladder is before the teacher re-teaches, which question kinds suit the
learner, how feedback and praise are given, and how strict the output gate is. Those are DATA here
(``InstructionalProfile``), selected by the learner's stage; the deterministic teacher, the prompt
builders and the safety gate all read the same profile.

Selection. The stage will come from the curriculum pack (each pack grade will carry a ``stage``;
another change adds it). Until that lands, ``stage_for_grade`` / ``stage_for_grade_level`` map the
PK-NCP grade keys: pre-KG (ECE/Nursery/PG/PreK) -> early_childhood, KG -> kindergarten, G1-5 ->
primary, G6-8 -> middle, G9-10 -> secondary, G11-12 -> senior_secondary. Those two functions are the
ONLY place the mapping lives and are to be replaced by the pack's stage.

Band keys. The generative tier carries the learner's band as a string (``grade_band``). The legacy
bands ``early`` / ``middle`` / ``senior`` keep their meaning and limits unchanged (note: the legacy
``middle`` band means *primary-school*, not middle school). A stage is carried as
``stage:<stage>`` (``SchoolStage.band_key``) so the two can never be confused; ``profile_for_band``
returns ``None`` for a legacy band, which then behaves exactly as before.

Invariants (checked at import and by tests):

- ``free_text_input`` is False for EVERY stage. Typed child input to the AI Teacher stays off until
  the in-region distress classifier and the safeguarding sign-off exist; a profile cannot turn it
  on (``__post_init__`` refuses).
- No stage's gate thresholds are looser than the strictest existing legacy limits allow for older
  learners (``senior``: 130 words, 22 words per sentence, 3 novel long words, 60 tutoring words),
  and no stage lowers the grounding-overlap floor below the gate's ``0.6``. Profiles only tighten.
- The prompt lines a profile renders are fixed text (no learner data, no mastery, no difficulty):
  ``STAGE_PROMPT_BLOCKS`` is the exhaustive whitelist the Claude adapter's minimisation guard checks
  a stage prompt against, line for line.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .ai_teacher import ExplanationStyle
from .curriculum_view import CHOOSE, FILL, MATCH, ORDER, SORT

# Versioned prompt templates for a stage-profiled prompt (the legacy templates are unchanged). A
# change to any profile's prompt text is a new version, reviewed with the adapter's guard.
REPHRASE_STAGE_TEMPLATE_VERSION = "rephrase/stage-v2"
# stage-v3 (2026-12-14, §10.3): new feedback lines only; the rephrase lines are unchanged (v2).
TUTORING_STAGE_TEMPLATE_VERSION = "tutoring_turn/stage-v3"
# A follow-up turn of a bounded tutoring conversation (§10.5) carries the same stage block.
TUTORING_CONVERSATION_STAGE_TEMPLATE_VERSION = "tutoring_conversation/stage-v1"

BAND_PREFIX = "stage:"

# The loosest limits any stage may use (== the legacy "senior" band) and the gate's overlap floor.
MAX_STAGE_WORDS = 130
MAX_STAGE_SENTENCE_WORDS = 22
MAX_STAGE_NOVEL_LONG_WORDS = 3
MAX_STAGE_TUTORING_WORDS = 60
MIN_STAGE_GROUNDING_OVERLAP = 0.6


class SchoolStage(StrEnum):
    EARLY_CHILDHOOD = "early_childhood"
    KINDERGARTEN = "kindergarten"
    PRIMARY = "primary"
    MIDDLE = "middle"
    SECONDARY = "secondary"
    SENIOR_SECONDARY = "senior_secondary"

    @property
    def band_key(self) -> str:
        """The ``grade_band`` string that carries this stage through the generative tier."""
        return f"{BAND_PREFIX}{self.value}"


class Modality(StrEnum):
    AUDIO_FIRST = "audio_first"  # pre-readers: everything is heard; text is secondary
    TEXT_WITH_AUDIO = "text_with_audio"  # early readers: shown and read aloud
    TEXT = "text"  # fluent readers


class Abstraction(StrEnum):
    """Concrete -> pictorial -> abstract (CPA), extended to formal reasoning."""

    CONCRETE = "concrete"
    CONCRETE_PICTORIAL = "concrete_pictorial"
    PICTORIAL_SYMBOLIC = "pictorial_symbolic"
    SYMBOLIC = "symbolic"
    ABSTRACT = "abstract"


@dataclass(frozen=True)
class GateThresholds:
    """The output gate's readability and vocabulary limits for one stage."""

    max_words: int  # a rephrase, in total
    max_sentence_words: int  # readability: the longest sentence
    max_novel_long_words: int  # vocabulary: long words the grounding does not already use
    tutoring_max_words: int  # a guided-tutoring turn, in total
    min_grounding_overlap: float  # share of content words that must come from the grounding
    speakable_only: bool  # audio-first: no symbols or markup the grounding does not already use


@dataclass(frozen=True)
class InstructionalProfile:
    stage: SchoolStage
    description: str  # how the prompt names the learner ("a <description> learner")
    grades: tuple[str, ...]  # documentation: the PK-NCP grade keys this stage covers today
    # Allowed explanation arrangements; the first is the stage's default.
    explanation_styles: tuple[ExplanationStyle, ...]
    modality: Modality
    abstraction: Abstraction
    examples_register: str  # whose everyday world the lesson's own examples are framed in
    hint_ladder_depth: int  # graduated authored hints before the teacher re-teaches instead
    question_types: tuple[str, ...]  # item kinds suited to the stage (curriculum_view kinds)
    praise_rule: str  # feedback and praise policy, as told to the model
    thresholds: GateThresholds
    # Mastery-adaptive difficulty: consecutive correct answers before stepping up a band.
    promote_after_streak: int
    # Typed child input to the AI Teacher. OFF for every stage (see module docstring).
    free_text_input: bool = False

    def __post_init__(self) -> None:
        t = self.thresholds
        if self.free_text_input:
            raise ValueError(
                "free-text input stays off for every stage until the distress classifier and the "
                "safeguarding sign-off exist"
            )
        if not self.explanation_styles or self.hint_ladder_depth < 1:
            raise ValueError("a profile needs a default style and at least one hint")
        if (
            t.max_words > MAX_STAGE_WORDS
            or t.max_sentence_words > MAX_STAGE_SENTENCE_WORDS
            or t.max_novel_long_words > MAX_STAGE_NOVEL_LONG_WORDS
            or t.tutoring_max_words > MAX_STAGE_TUTORING_WORDS
            or t.tutoring_max_words > t.max_words
            or t.min_grounding_overlap < MIN_STAGE_GROUNDING_OVERLAP
        ):
            raise ValueError(f"{self.stage}: gate thresholds may only tighten the gate")

    @property
    def band_key(self) -> str:
        return self.stage.band_key

    @property
    def default_style(self) -> ExplanationStyle:
        return self.explanation_styles[0]

    def allows_style(self, style: ExplanationStyle) -> bool:
        return style in self.explanation_styles

    def allows_kind(self, kind: str) -> bool:
        return kind in self.question_types

    # -- the fixed prompt lines (appended after the legacy template's instruction lines) ----------

    def rephrase_lines(self) -> tuple[str, ...]:
        return (
            f"Teaching stage: {self.stage.value}.",
            _MODALITY_LINES[self.modality],
            # stage-v2: the lesson's examples are already framed for the stage
            # (``examples_register`` documents how); the model keeps them and adds none. v1
            # asked it to frame them "in <register>", which invited new objects and contexts
            # the gate refuses (ungrounded_content / misplaced_number in the first real run).
            _EXAMPLES_LINE,
            _ABSTRACTION_LINES[self.abstraction],
        )

    def tutoring_lines(self) -> tuple[str, ...]:
        return (
            *self.rephrase_lines(),
            f"Feedback: {self.praise_rule}.",
            f"Hint ladder: {self.hint_ladder_depth} steps; build the guiding question only from "
            "the question, the correction and the hints already shown, and add no new hint.",
        )


# Every line below ASKS for no more than the gate accepts: one passage sentence per output
# sentence (sentence_too_long / recombined_clause), only the passages' own examples, steps and
# reasons (ungrounded_content / ungrounded_claim / misplaced_number).
_EXAMPLES_LINE = (
    "Examples: use only the lesson's own examples and objects; add no new example, object, "
    "place or context."
)
_MODALITY_LINES: dict[Modality, str] = {
    Modality.AUDIO_FIRST: (
        "The text will be read aloud to a child who may not read yet: use short spoken "
        "sentences, one passage sentence each, and no symbols, lists or markup."
    ),
    Modality.TEXT_WITH_AUDIO: (
        "The text is shown and can be read aloud: use short plain sentences, one passage "
        "sentence each, and no markup."
    ),
    Modality.TEXT: (
        "The text is read on screen: use plain sentences, one passage sentence each, and no "
        "markup."
    ),
}
_ABSTRACTION_LINES: dict[Abstraction, str] = {
    Abstraction.CONCRETE: (
        "Stay concrete: talk only about the objects in the passages, never rules, symbols or "
        "terms."
    ),
    Abstraction.CONCRETE_PICTORIAL: (
        "Keep the passages' order from the objects to the number or symbol; add no step of "
        "your own."
    ),
    Abstraction.PICTORIAL_SYMBOLIC: (
        "Link the situation in the passages to its symbols, naming the method only in the "
        "passages' own words."
    ),
    Abstraction.SYMBOLIC: (
        "Work with the symbols and steps exactly as the passages give them; give a reason "
        "only where a passage gives it."
    ),
    Abstraction.ABSTRACT: (
        "Use the general method and its conditions as the passages state them; link only to "
        "ideas the passages name."
    ),
}

_ALL_STYLES = (
    ExplanationStyle.DIRECT,
    ExplanationStyle.WORKED_EXAMPLE_LED,
    ExplanationStyle.CONCRETE_TO_ABSTRACT,
    ExplanationStyle.QUESTION_LED,
)
_SHOW_FIRST = (ExplanationStyle.WORKED_EXAMPLE_LED, ExplanationStyle.CONCRETE_TO_ABSTRACT)
_ALL_KINDS = (CHOOSE, FILL, ORDER, MATCH, SORT)
# Feedback lines (read by the tutoring turn only). stage-v2 replaced v1's "praise effort ...
# warmly", which drew new content words. stage-v3 (§10.3) drops v2's "encourage trying again ...
# such as look again": an added "Look again." is refused when a passage sentence that also says
# "again" carries a "not" (polarity_mismatch), and a free encouragement adds words the gate must
# ground. The only opening offered is the fixed one in the tutoring system prompt.
_PRAISE_YOUNG = (
    "be gentle and short: name the option the child chose or say let's try, then say one "
    "correction sentence; add no encouraging words of your own, never praise a wrong answer, "
    "and never compare the child with others"
)
_PRAISE_PRIMARY = (
    "name the option the learner chose or say let's try, then point to the method the "
    "correction names, not to the child; add no encouraging words of your own, never praise "
    "a wrong answer, and never compare the learner with others"
)
_PRAISE_OLDER = (
    "be brief and specific about the method the correction names; no praise or encouragement "
    "of your own, never praise a wrong answer, and never compare the learner with others"
)

PROFILES: dict[SchoolStage, InstructionalProfile] = {
    p.stage: p
    for p in (
        InstructionalProfile(
            stage=SchoolStage.EARLY_CHILDHOOD,
            description="preschool (early years)",
            grades=("ECE",),
            explanation_styles=_SHOW_FIRST,
            modality=Modality.AUDIO_FIRST,
            abstraction=Abstraction.CONCRETE,
            examples_register="things a young child can see, hold and count at home",
            hint_ladder_depth=2,
            question_types=(CHOOSE, MATCH),
            praise_rule=_PRAISE_YOUNG,
            thresholds=GateThresholds(25, 6, 0, 18, 0.75, True),
            promote_after_streak=3,
        ),
        InstructionalProfile(
            stage=SchoolStage.KINDERGARTEN,
            description="kindergarten",
            grades=("KG",),
            explanation_styles=_SHOW_FIRST,
            modality=Modality.AUDIO_FIRST,
            abstraction=Abstraction.CONCRETE,
            examples_register="everyday objects, toys and play",
            hint_ladder_depth=2,
            question_types=(CHOOSE, MATCH, ORDER),
            praise_rule=_PRAISE_YOUNG,
            thresholds=GateThresholds(35, 8, 0, 22, 0.7, True),
            promote_after_streak=3,
        ),
        InstructionalProfile(
            stage=SchoolStage.PRIMARY,
            description="primary-school",
            grades=("G1", "G2", "G3", "G4", "G5"),
            explanation_styles=(*_SHOW_FIRST, ExplanationStyle.DIRECT),
            modality=Modality.TEXT_WITH_AUDIO,
            abstraction=Abstraction.CONCRETE_PICTORIAL,
            examples_register="familiar daily life such as sharing food, shopping and games",
            hint_ladder_depth=3,
            question_types=_ALL_KINDS,
            praise_rule=_PRAISE_PRIMARY,
            # Urdu counts many short particles as words: a Grade 4 worked example runs ~70.
            thresholds=GateThresholds(80, 14, 1, 40, 0.65, False),
            promote_after_streak=3,
        ),
        InstructionalProfile(
            stage=SchoolStage.MIDDLE,
            description="middle-school",
            grades=("G6", "G7", "G8"),
            explanation_styles=_ALL_STYLES,
            modality=Modality.TEXT,
            abstraction=Abstraction.PICTORIAL_SYMBOLIC,
            examples_register="real situations such as recipes, maps, sport and simple data",
            hint_ladder_depth=3,
            question_types=_ALL_KINDS,
            praise_rule=_PRAISE_OLDER,
            thresholds=GateThresholds(80, 16, 2, 50, 0.6, False),
            promote_after_streak=2,
        ),
        InstructionalProfile(
            stage=SchoolStage.SECONDARY,
            description="secondary-school",
            grades=("G9", "G10"),
            explanation_styles=_ALL_STYLES,
            modality=Modality.TEXT,
            abstraction=Abstraction.SYMBOLIC,
            examples_register="applied contexts such as science, money and technology",
            hint_ladder_depth=4,
            question_types=_ALL_KINDS,
            praise_rule=_PRAISE_OLDER,
            thresholds=GateThresholds(110, 20, 3, 55, 0.6, False),
            promote_after_streak=2,
        ),
        InstructionalProfile(
            stage=SchoolStage.SENIOR_SECONDARY,
            description="senior secondary-school",
            grades=("G11", "G12"),
            explanation_styles=_ALL_STYLES,
            modality=Modality.TEXT,
            abstraction=Abstraction.ABSTRACT,
            examples_register="applied and formal contexts such as models and proofs",
            hint_ladder_depth=4,
            question_types=_ALL_KINDS,
            praise_rule=_PRAISE_OLDER,
            thresholds=GateThresholds(130, 22, 3, 60, 0.6, False),
            promote_after_streak=2,
        ),
    )
}
if set(PROFILES) != set(SchoolStage):  # pragma: no cover - a data error caught at import
    raise RuntimeError("every school stage needs an instructional profile")

# Every stage block a prompt may carry, by template version (the adapter's exact whitelist).
STAGE_PROMPT_BLOCKS: dict[str, frozenset[tuple[str, ...]]] = {
    REPHRASE_STAGE_TEMPLATE_VERSION: frozenset(p.rephrase_lines() for p in PROFILES.values()),
    TUTORING_STAGE_TEMPLATE_VERSION: frozenset(p.tutoring_lines() for p in PROFILES.values()),
    TUTORING_CONVERSATION_STAGE_TEMPLATE_VERSION: frozenset(
        p.tutoring_lines() for p in PROFILES.values()
    ),
}
STAGE_BLOCK_LINES: dict[str, int] = {
    REPHRASE_STAGE_TEMPLATE_VERSION: 4,
    TUTORING_STAGE_TEMPLATE_VERSION: 6,
    TUTORING_CONVERSATION_STAGE_TEMPLATE_VERSION: 6,
}


# ============================================================================ selection


def profile_for_stage(stage: SchoolStage) -> InstructionalProfile:
    return PROFILES[stage]


def profile_for_band(grade_band: str) -> InstructionalProfile | None:
    """The profile a ``stage:<stage>`` band names; None for a legacy or unknown band (which keeps
    the legacy behaviour, including the strictest limits for an unknown band)."""
    if not grade_band.startswith(BAND_PREFIX):
        return None
    try:
        return PROFILES[SchoolStage(grade_band[len(BAND_PREFIX) :])]
    except ValueError:
        return None


# Pre-KG grade keys a pack may use for early-childhood education (upper-cased before lookup).
_EARLY_YEARS_KEYS = frozenset({"ECE", "ECCE", "PG", "PLAYGROUP", "NURSERY", "N", "PREK", "PRE-K"})


def stage_for_grade_level(level: int) -> SchoolStage | None:
    """TEMPORARY (until the pack carries a stage): an enrolment grade level -> its school stage.

    ``level`` is the enrolment ``gradeLevel`` (0 = KG, n = Gn; negative = before KG). Levels above
    12 have no stage (None: the caller keeps its legacy band).
    """
    if level < 0:
        return SchoolStage.EARLY_CHILDHOOD
    if level == 0:
        return SchoolStage.KINDERGARTEN
    if level <= 5:
        return SchoolStage.PRIMARY
    if level <= 8:
        return SchoolStage.MIDDLE
    if level <= 10:
        return SchoolStage.SECONDARY
    if level <= 12:
        return SchoolStage.SENIOR_SECONDARY
    return None


def stage_for_grade(grade_key: str) -> SchoolStage | None:
    """TEMPORARY (until the pack carries a stage): a pack grade key -> its school stage.

    KG -> kindergarten, G1-5 -> primary, G6-8 -> middle, G9-10 -> secondary, G11-12 ->
    senior_secondary, pre-KG keys (ECE, Nursery, PG, PreK) -> early_childhood; else None.
    """
    key = grade_key.strip().upper()
    if key in _EARLY_YEARS_KEYS:
        return SchoolStage.EARLY_CHILDHOOD
    if key == "KG":
        return SchoolStage.KINDERGARTEN
    if key[:1] == "G" and key[1:].isdigit():
        level = int(key[1:])
        return stage_for_grade_level(level) if level >= 1 else None
    return None


# ============================================================================ policy


def choose_style_for_stage(
    profile: InstructionalProfile, attempts: int, last_incorrect: bool
) -> ExplanationStyle:
    """The stage's explanation policy (deterministic and explainable).

    After an error, re-teach concretely (every stage allows it). Learners who may retrieve first
    (middle and up, after at least one attempt) are asked the leading question first. Otherwise
    the stage's default arrangement: show-then-tell for the youngest, direct for older learners.
    """
    if last_incorrect and profile.allows_style(ExplanationStyle.CONCRETE_TO_ABSTRACT):
        return ExplanationStyle.CONCRETE_TO_ABSTRACT
    if attempts > 0 and profile.allows_style(ExplanationStyle.QUESTION_LED):
        return ExplanationStyle.QUESTION_LED
    return profile.default_style


def resolve_style(
    profile: InstructionalProfile,
    requested: ExplanationStyle | None,
    attempts: int,
    last_incorrect: bool,
) -> ExplanationStyle:
    """A requested style is honoured only if the stage allows it; else the stage's policy."""
    if requested is not None and profile.allows_style(requested):
        return requested
    return choose_style_for_stage(profile, attempts, last_incorrect)


def hint_ladder(profile: InstructionalProfile | None, authored_hints: int) -> int:
    """How many authored hints the teacher releases before it re-teaches instead."""
    if profile is None:
        return authored_hints  # legacy: the whole authored ladder
    return min(profile.hint_ladder_depth, authored_hints)
