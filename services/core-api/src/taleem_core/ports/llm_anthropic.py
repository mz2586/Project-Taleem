"""Anthropic Claude adapter for the ``LLMGateway`` port — the FD-03 provider, INERT by default.

This is the real provider adapter recommended by docs/decisions/FD-03-ai-provider-residency.md
(Anthropic Claude, region-pinned, zero data retention). It exists so that, once the founder records
the FD-03 approvals, switching the AI Teacher onto Claude is **configuration only**. Until then it
cannot be built: no environment sets the configuration below.

**Construction gate (all required, checked in ``anthropic_config_problems``):**

- ``TALEEM_AI_PROVIDER=anthropic``
- ``TALEEM_AI_ANTHROPIC_API_KEY`` — a dedicated variable. The SDK's own credential discovery
  (``ANTHROPIC_API_KEY``, profiles, workload identity) is never used, so a key that happens to be
  on a machine cannot switch this on.
- ``TALEEM_AI_INFERENCE_GEO`` — an explicit residency pin from ``ALLOWED_INFERENCE_GEOS``.
  ``global`` is not a pin and is refused; adding a geography is a reviewed code change.
- ``TALEEM_AI_ZDR_CONFIRMED=true`` — the founder's attestation that a zero-data-retention agreement
  covers these models.
- ``TALEEM_AI_FD03_APPROVAL_REF`` — the id of the recorded FD-03 approval (all six items).

Missing any of them raises ``AnthropicNotApprovedError`` and the AI Teacher stays on the
deterministic engine; production refuses to boot on a partial configuration
(``platform/config.py``).

**Defence in depth, enforced here regardless of the caller (``assert_minimised``):** a request is
transmitted only if its prompt is exactly the grounded rephrase template — fixed instruction lines
plus the published LessonView passages listed in ``request.grounding`` — and, optionally, the
learner's selected option, which must be one of the item's authored options. Anything else (child
free text such as a written answer, identifiers, family codes, emails, phone numbers, or a value the
caller marked ``never_send``) is refused before any network call. The only identifier sent is a
fresh, random per-request id in ``metadata.user_id``. A request labelled with the guided-tutoring
template (``LLMRequest.template``; a scope extension FD-03 must cover explicitly) is checked against
that template instead: fixed lines, in-range passage references, the passages, and an option line
identical to the authored ``selected_option``. A stage-profiled template (``rephrase/stage-v2``,
``tutoring_turn/stage-v3``) is the same template followed by one school stage's fixed strategy
lines, which must equal, line for line, one block of ``ai_teacher_stage.STAGE_PROMPT_BLOCKS`` (an
exact whitelist: fixed text, no learner data). A follow-up turn of a bounded tutoring conversation
(``tutoring_conversation/v1`` and ``/stage-v1``) is the tutoring template plus three fixed
conversation lines and the earlier turns in ``request.prior_turns``, each exactly one numbered
line: our own gated outputs, never learner text, checked for identifiers like every other field.
Any other template name is refused, and no other template may carry earlier turns.

**Fallbacks:** a refusal (``stop_reason == "refusal"``), a truncated or otherwise incomplete reply,
a timeout, a rate limit, or any API error raises a ``ProviderUnavailableError`` subclass, and the
AI Teacher serves the authored response labelled ``fallback: "authored"``. Billed-but-unusable calls
carry their accounting (``billed``) so the cost still reaches the usage ledger and the quota. The
API's server-side refusal ``fallbacks`` are deliberately NOT enabled: a fallback would run the
request on a different model, outside what FD-03 approved; for a child the fallback is our own
authored content.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, replace
from decimal import ROUND_CEILING, Decimal
from typing import TYPE_CHECKING, Literal

from ..contexts.learning.domain import ai_teacher_gate as _gate
from ..contexts.learning.domain.ai_teacher_stage import STAGE_BLOCK_LINES, STAGE_PROMPT_BLOCKS
from ..contexts.learning.domain.ai_teacher_tutoring import MAX_TUTORING_TURNS, TUTORING_VOCABULARY
from .llm import (
    REPHRASE_STAGE_TEMPLATE,
    REPHRASE_TEMPLATE,
    TUTORING_CONVERSATION_STAGE_TEMPLATE,
    TUTORING_CONVERSATION_TEMPLATE,
    TUTORING_STAGE_TEMPLATE,
    TUTORING_TEMPLATE,
    LLMRequest,
    LLMResponse,
    ProviderUnavailableError,
    Tier,
)

if TYPE_CHECKING:  # pragma: no cover - typing only; the SDK is imported lazily at construction
    import anthropic
    import httpx2

    from ..platform.config import Settings

ANTHROPIC_PROVIDER = "anthropic"
# Exact model ids (FD-03 recommendation). Fable-tier models are excluded from zero data retention
# unless Anthropic expressly authorizes them, so they are not used here.
EXPLANATION_MODEL = "claude-sonnet-5-5"
CLASSIFICATION_MODEL = "claude-haiku-5-5"  # FD-03 routing tier; no call site until the check ships
# Every tier the AI Teacher routes today is explanation work (rephrasing authored lesson text).
TIER_MODELS: dict[Tier, str] = {
    Tier.LIGHT: EXPLANATION_MODEL,
    Tier.STANDARD: EXPLANATION_MODEL,
    Tier.DEEP: EXPLANATION_MODEL,
    Tier.SAFETY: EXPLANATION_MODEL,
}
# Residency pins this adapter accepts (first-party API ``inference_geo``). "global" is not a pin.
ALLOWED_INFERENCE_GEOS = frozenset({"us"})
# Pinned explicitly: ``ANTHROPIC_BASE_URL`` in the environment must not redirect child-session text.
ANTHROPIC_API_BASE_URL = "https://api.anthropic.com"
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MAX_RETRIES = 1  # a child is waiting: one retry, then the authored response
MAX_OUTPUT_TOKENS = 1024
# Thinking is turned off for a short rephrase (Claude Sonnet 5.5: ``between_tools`` is how; it is
# accepted at effort ``high`` or below and takes no other field). This keeps the whole output budget
# for the visible text and the latency low.
EFFORT: Literal["medium"] = "medium"
PRODUCTION_PURPOSE = "production"
# Evaluation tools only: synthetic lesson content, no learner data, owner-recorded approval
# (FOUNDER_ACTION_REGISTER: synthetic evaluation on promotional API credit, 2026-12-12).
SYNTHETIC_EVALUATION_PURPOSE = "synthetic_evaluation"
PURPOSES = frozenset({PRODUCTION_PURPOSE, SYNTHETIC_EVALUATION_PURPOSE})
EVAL_APPROVAL_PREFIX = "EVAL-SYNTH-"
_APPROVAL_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{2,63}$")

# List prices, USD per million tokens (== micro-USD per token): input, output, 5-minute cache
# write, cache read. Checked against platform.claude.com/docs/en/about-claude/pricing on
# 2026-10-25 (Sonnet 5.5 cache hits are 0.05x input); re-check when FD-03 is approved. Haiku 5.5
# costs 5x above 100K-token prompts; the gateway's prompts are a few hundred tokens.
_PRICES: dict[str, tuple[Decimal, Decimal, Decimal, Decimal]] = {
    EXPLANATION_MODEL: (Decimal("2.00"), Decimal("10.00"), Decimal("2.50"), Decimal("0.10")),
    CLASSIFICATION_MODEL: (Decimal("0.10"), Decimal("0.50"), Decimal("0.125"), Decimal("0.01")),
}
# Data-residency premium per pinned geography (``inference_geo``); verify at approval.
_GEO_MULTIPLIER: dict[str, Decimal] = {"us": Decimal("1.1")}


# ---------------------------------------------------------------------------- system prompts
#
# The system prompts tell the model, in plain words, the exact constraints the output gate
# (``ai_teacher_gate.gate`` / ``ai_teacher_tutoring.gate_tutoring_turn``) enforces, so fewer
# outputs are refused. They ask; they never relax anything: the gate still checks every output.
# Word lists are derived from the gate's own constants (sorted, so the text is byte-stable and the
# cached system block stays a stable prefix). The per-band numeric limits stay in the user message
# (its "At most N words; at most M words per sentence." line is rendered from the gate's band).
# Fixed text only: no learner data ever enters a system prompt.


def _word_list(words: frozenset[str]) -> str:
    return ", ".join(sorted(words))


# Words that state a negation or a comparison (the gate's polarity rule) and words that state a
# claim (its ungrounded-claim rule; each must already occur in the passages).
_POLARITY_WORDS = _gate._NEGATORS | _gate._MORE_WORDS | _gate._LESS_WORDS
_ENGLISH_NUMBER_WORDS = frozenset(w for w in _gate._NUMBER_WORDS if w.isascii())
_URDU_NUMBER_WORDS = frozenset(w for w in _gate._NUMBER_WORDS if not w.isascii())

_SHARED_RULES = (
    "An automatic checker reads every reply before a child sees it. A reply that breaks any "
    "rule below is thrown away and the child gets the original lesson text instead, so stay "
    "very close to the passages.\n"
    "1. One passage sentence per sentence. Each sentence you write rephrases exactly ONE "
    "passage sentence. Never join two passage sentences into one sentence, not with a comma, "
    "a colon, a semicolon, 'and', 'so', 'but', 'because', 'اور', 'تو' or 'لیکن'. Never mix "
    "words or numbers from two different passage sentences in one sentence. You may leave a "
    "passage sentence out; you may not merge it into another. Never split one passage "
    "sentence into two sentences either: a passage sentence that is a question stays one "
    "question, with all its options and its comparison or negation words in that sentence.\n"
    "2. Numbers stay where they are. Write every number exactly as its passage sentence "
    "writes it (digits stay digits, words stay words), in the same sentence, with the same "
    "words around it and in the same order. Never put a number into a sentence whose passage "
    "sentence has no number. These words count as numbers, so use them only where the "
    "passage sentence you are rephrasing uses the same word: "
    f"{_word_list(_ENGLISH_NUMBER_WORDS)}; {_word_list(_URDU_NUMBER_WORDS)}. In particular, "
    "never write 'one' or 'ایک' as a pronoun or article ('each one', 'one side', "
    "'ایک چیز') unless the passage sentence has it there.\n"
    "3. Negations and comparisons stay exactly as written. Use each of these words only in a "
    "sentence that rephrases a passage sentence containing it, the same number of times and "
    "in the same direction: "
    f"{_word_list(_POLARITY_WORDS)}. Do not turn a sentence around ('a bigger bottom number "
    "means smaller pieces' must not become 'when the bottom number is bigger, the pieces are "
    "smaller'), and do not add or drop 'not'.\n"
    "4. No new claims. Never use any of these words unless the passages use the same word: "
    f"{_word_list(_gate._CLAIM_WORDS)}.\n"
    "5. No new facts. Use the passages' own words. Add no new fact, example, object, place, "
    "reason, rule, term or comparison. Besides the passages' words you may add only small "
    "linking words such as: "
    "{allowed}.\n"
    "6. Length limits are hard maximums, counted by machine. Every word counts, including "
    "small words such as a, the, is, ہے, کا, کی, میں, سے, کو. A sentence ends only at . ! ? ۔ "
    "؟ or a line break; commas, colons and 'and' / 'اور' do not end a sentence. Keep each "
    "sentence about as short as its passage sentence, well under the per-sentence limit.\n"
    "7. Write only in the language the user message names (digits are fine). Plain text "
    "only: no preamble, no title or heading line, no markup, no lists, no links, no contact "
    "details, and no questions about the learner."
)
# The connectives the gate allows without grounding, minus the conjunctions rule 1 forbids for
# joining sentences; a tutoring turn also leaves out words that make up praise phrases ("well
# done", "good job", "great work") the praise rule refuses, and "again" / "دوبارہ": an added
# "Look again." is read as rephrasing whichever passage sentence also says "again", and refused
# when that sentence carries a "not" ("Do not count an apple again.": polarity_mismatch, found
# replaying outputs offline after the second real-model run, §10.3).
_LINKING = _gate._PEDAGOGY_ALLOW - _gate._CONJUNCTIONS
_PRAISE_PARTS = _gate._words("good great well done")
_ALIGNING_PARTS = _gate._words("again دوبارہ")
_REPHRASE_ALLOWED = _word_list(_LINKING)
_TUTORING_ALLOWED = _word_list((_LINKING | TUTORING_VOCABULARY) - _PRAISE_PARTS - _ALIGNING_PARTS)

SYSTEM_PROMPT = (
    "You rephrase approved school lesson passages for a child. Follow the instructions in the "
    "user message exactly. Reply with the rephrased text only.\n"
    + _SHARED_RULES.replace("{allowed}", _REPHRASE_ALLOWED)
    + "\nIf you cannot follow the instructions, reply with nothing."
)
# The guided-tutoring turn (``ai_teacher_tutoring``) — a SCOPE EXTENSION that FD-03 approval must
# cover explicitly before it is switched on (flag ``ai_teacher.generative_tutoring``).
TUTORING_SYSTEM_PROMPT = (
    "You help a child who chose a wrong option in an approved school lesson. Follow the "
    "instructions in the user message exactly. Reply with the tutoring turn only.\n"
    + _SHARED_RULES.replace("{allowed}", _TUTORING_ALLOWED)
    + "\n8. Shape of the turn: two or three short sentences, in this order. (a) An optional "
    "opening, exactly 'You chose <the option, as the user message gives it>.' or 'Let's "
    "try.' (in Urdu: 'آپ نے <option> چنا۔' or 'آئیے کوشش کریں۔'). (b) One diagnosis "
    "sentence (rule 9). (c) One guiding question (rule 10), the last sentence. Write no other "
    "sentence: no greeting, no encouragement of your own, no summary. The whole reply "
    "contains exactly one question mark (? or ؟), at its very end.\n"
    "9. The diagnosis: copy ONE sentence, word for word, from the misconception correction "
    "passage, choosing the sentence that names the method. Do not shorten, reword, "
    "translate or join it; keep its numbers and its 'not' / 'نہیں' / 'نہ' exactly as "
    "written. Never pick a sentence that states a result or compares the options (it can "
    "give the answer away). If there is no correction passage, or it is not written in the "
    "language of the reply, copy instead one sentence of the lesson explanation (the first "
    "passage) that names the method, on the same conditions. Never write a diagnosis of "
    "your own, and never say 'not', 'no' or 'نہیں' about the chosen option.\n"
    "10. The question asks about the method, never for the answer. Use the first of these "
    "that fits. (a) A hint passage that is a question, copied word for word. (b) A short "
    "question about your diagnosis sentence, made only of its own words and within the "
    "per-sentence limit, when that sentence has no comparison word and no 'not', 'نہیں' "
    "or 'نہ' (for 'The last digit shows the ones.': 'What does the last digit show?'). "
    "(c) The question sentence of the question passage, copied word for word, when it has "
    "no number and no number word (in either language: 'three' and 'تین' are numbers) or it "
    "names the option the learner chose. If none of (a), (b) or (c) fits, use (b) with the "
    "words of your diagnosis sentence. The question starts with a "
    "question word (what, how, which, can, do, کیا, کیسے, کون, کتنے) and is put to the "
    "learner.\n"
    "11. Never state, spell out or point to the correct option or its value; you may name "
    "the option the learner chose. Never write a number or number word from the question "
    "passage except in the option the learner chose, in the sentence you copy as the "
    "diagnosis, or in a question copied under rule 10 (c). Never repeat a worked example's "
    "result. Never praise the chosen option, and never say it is right or nearly right.\n"
    "12. Stay under the total word limit in the user message; with a short limit, leave out "
    "the opening and write only the diagnosis and the question.\n"
    "If you cannot follow the instructions, reply with nothing."
)
# A follow-up turn of a bounded tutoring conversation (§10.6): the same rules, byte for byte, plus
# one rule for what a follow-up needs. ``TUTORING_SYSTEM_PROMPT`` itself is unchanged, so a first
# turn is sent exactly as before.
_LAST_LINE = "If you cannot follow the instructions, reply with nothing."
TUTORING_CONVERSATION_SYSTEM_PROMPT = (
    TUTORING_SYSTEM_PROMPT.removesuffix(_LAST_LINE)
    + "13. A follow-up turn: the user message lists the turns you already wrote for this "
    "question, oldest first. They are not passages and add no facts. Do not repeat a sentence "
    "you already said; use the next hint. Under rule 9 copy a sentence you have not used yet "
    "if the passage has one. Under rule 10 (a) prefer the newest hint passage, the last hint "
    "listed. Every other rule still applies.\n" + _LAST_LINE
)


# ---------------------------------------------------------------------------- errors


class AnthropicNotApprovedError(ProviderUnavailableError):
    """The FD-03 approval configuration is incomplete; the adapter refuses to construct."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("not_approved: " + "; ".join(problems))
        self.problems = tuple(problems)


class MinimisationViolationError(ProviderUnavailableError):
    """The request carries something FD-03 says is never sent; nothing was transmitted."""


class ProviderRefusedError(ProviderUnavailableError):
    """The model declined (``stop_reason == "refusal"``)."""


class ProviderIncompleteError(ProviderUnavailableError):
    """The reply stopped for a reason other than finishing (e.g. ``max_tokens``)."""


class ProviderTimeoutError(ProviderUnavailableError):
    """The call timed out (after the SDK's retries)."""


class ProviderRateLimitedError(ProviderUnavailableError):
    """HTTP 429 from the provider."""


class ProviderConnectionError(ProviderUnavailableError):
    """The provider could not be reached."""


class ProviderResponseError(ProviderUnavailableError):
    """Any other API error status (4xx/5xx)."""


# ---------------------------------------------------------------------------- configuration


def anthropic_config_problems(
    *,
    provider: str,
    api_key: str,
    inference_geo: str,
    zdr_confirmed: str,
    fd03_approval_ref: str,
    purpose: str = PRODUCTION_PURPOSE,
) -> list[str]:
    """Everything missing before the adapter may be built (empty => complete). Pure.

    ``purpose`` is ``production`` (the app: the full FD-03 configuration) or
    ``synthetic_evaluation`` (the evaluation tools only, on synthetic lesson content with no
    learner data: an owner-recorded ``EVAL-SYNTH-`` approval instead of the FD-03 approval, and no
    zero-data-retention attestation). An evaluation approval never satisfies production.
    """
    problems: list[str] = []
    if purpose not in PURPOSES:
        return [f"unknown purpose {purpose!r}"]
    if provider.strip().lower() != ANTHROPIC_PROVIDER:
        problems.append(f"TALEEM_AI_PROVIDER must be {ANTHROPIC_PROVIDER!r}")
    key = api_key.strip()
    if not key or any(c.isspace() for c in key):
        problems.append("TALEEM_AI_ANTHROPIC_API_KEY is unset")
    geo = inference_geo.strip().lower()
    if geo not in ALLOWED_INFERENCE_GEOS:
        problems.append(
            "TALEEM_AI_INFERENCE_GEO must explicitly pin a region "
            f"(one of {sorted(ALLOWED_INFERENCE_GEOS)}; 'global' is not a pin)"
        )
    ref = fd03_approval_ref.strip()
    if purpose == SYNTHETIC_EVALUATION_PURPOSE:
        if not (_APPROVAL_REF.match(ref) and ref.startswith(EVAL_APPROVAL_PREFIX)):
            problems.append(
                f"the synthetic-evaluation approval ref must start with {EVAL_APPROVAL_PREFIX!r}"
            )
        return problems
    if zdr_confirmed.strip().lower() != "true":
        problems.append("TALEEM_AI_ZDR_CONFIRMED is not 'true' (zero-data-retention attestation)")
    if not _APPROVAL_REF.match(ref):
        problems.append("TALEEM_AI_FD03_APPROVAL_REF is unset (the recorded FD-03 approval id)")
    elif ref.startswith(EVAL_APPROVAL_PREFIX):
        problems.append(
            "TALEEM_AI_FD03_APPROVAL_REF is a synthetic-evaluation approval, not FD-03 approval"
        )
    return problems


def settings_problems(settings: Settings) -> list[str]:
    return anthropic_config_problems(
        provider=settings.ai_provider,
        api_key=settings.ai_anthropic_api_key,
        inference_geo=settings.ai_inference_geo,
        zdr_confirmed=settings.ai_zdr_confirmed,
        fd03_approval_ref=settings.ai_fd03_approval_ref,
    )


# ---------------------------------------------------------------------------- minimisation guard

# The only instruction lines a transmitted prompt may contain (``GroundedPrompt.render``). A test
# renders every locale x age band through this guard, so the two cannot drift apart silently.
_HEADER_LINES: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^Rephrase the approved lesson passages below for an? [a-z() -]{1,40} learner, "
        r"in [A-Za-z]{2,20}\.$"
    ),
    re.compile(
        r"^Use ONLY the facts and numbers in the passages\. "
        r"Add no new facts and no new numbers\.$"
    ),
    re.compile(
        r"^Do not answer any question in the passages and do not say which option is correct\.$"
    ),
    re.compile(r"^No links, no contact details, and no questions about the learner\.$"),
    re.compile(r"^At most \d{1,3} words; at most \d{1,3} words per sentence\.$"),
)
# The tutoring-turn template (``TutoringTurnRequest.render``), line by line. Parameters are only the
# age band, language, numeric caps, passage indices and the authored option the learner chose.
_TUTORING_HEADER_LINES: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^Write one tutoring turn for an? [a-z() -]{1,40} learner, in [A-Za-z]{2,20}, "
        r"who chose a wrong option\.$"
    ),
    re.compile(
        r"^Say kindly what went wrong, then ask exactly one guiding question about the method\.$"
    ),
    re.compile(
        r"^Use ONLY the facts and numbers in the passages\. "
        r"Add no new facts and no new numbers\.$"
    ),
    re.compile(
        r"^Never give or hint at the correct answer, never say which option is correct, "
        r"and never praise the chosen option\.$"
    ),
    re.compile(r"^No links, no contact details, and no questions about the learner\.$"),
    re.compile(r"^At most \d{1,3} words; at most \d{1,3} words per sentence\.$"),
    re.compile(r"^Hints already shown: \d{1,2}\.$"),
    re.compile(r"^The question is passage \[(\d{1,2})\]\.$"),
    re.compile(
        r"^(?:The misconception correction is passage \[(\d{1,2})\]\."
        r"|There is no misconception correction\.)$"
    ),
    re.compile(r"^The learner chose: (.+)$"),
)
# A follow-up conversation turn: three fixed lines after the tutoring header, then the earlier
# turns, one numbered line each. Parameters are only small numbers and our own gated text.
_CONVERSATION_LINES: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^This is tutoring turn (\d) of at most (\d): the learner chose a wrong option again\.$"
    ),
    re.compile(r"^Do not repeat a sentence you already said; use the next hint\.$"),
    re.compile(r"^Turns you already wrote, oldest first: (\d)\.$"),
)
CONVERSATION_TEMPLATES = frozenset(
    {TUTORING_CONVERSATION_TEMPLATE, TUTORING_CONVERSATION_STAGE_TEMPLATE}
)
TUTORING_TEMPLATES = (
    frozenset({TUTORING_TEMPLATE, TUTORING_STAGE_TEMPLATE}) | CONVERSATION_TEMPLATES
)
_MAX_PRIOR_TURN_CHARS = 600
REPHRASE_TEMPLATES = frozenset({REPHRASE_TEMPLATE, REPHRASE_STAGE_TEMPLATE})
_PASSAGES_MARKER = "\nPassages:\n"
_MAX_PROMPT_CHARS = 16_000
_MAX_PASSAGES = 64
_MAX_OPTION_CHARS = 200

# Identifier shapes that must never leave (defence in depth; the template check is the main guard).
_IDENTIFIER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # Family codes use an unambiguous upper-case alphabet (identity domain), e.g. ``K7QM-3XPZ``.
    ("family_code", re.compile(r"\b[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}\b")),
    ("uuid", re.compile(r"\b[0-9a-fA-F]{8}(?:-?[0-9a-fA-F]{4}){3}-?[0-9a-fA-F]{12}\b")),
    ("email", re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")),
    ("phone_or_long_number", re.compile(r"\+?\d[\d \-]{6,}\d")),
    ("account_ref", re.compile(r"\b(?:student|guardian|learner|family|user)[:_/]\S+", re.I)),
)


def _identifier_hits(text: str, never_send: tuple[str, ...]) -> list[str]:
    hits = [name for name, pattern in _IDENTIFIER_PATTERNS if pattern.search(text)]
    lowered = text.casefold()
    for value in never_send:
        v = value.strip().casefold()
        if len(v) >= 3 and v in lowered:
            hits.append("never_send")
    return hits


def _option_not_authored(request: LLMRequest) -> bool:
    option = request.selected_option
    return (
        option not in request.selected_option_choices
        or "\n" in option
        or len(option) > _MAX_OPTION_CHARS
    )


def _split_stage_block(request: LLMRequest, lines: list[str], fixed: int) -> list[str]:
    """The template's own ``fixed`` lines; for a stage template, the rest must be exactly one
    whitelisted stage block (fixed strategy text, no learner data)."""
    if request.template not in (
        REPHRASE_STAGE_TEMPLATE,
        TUTORING_STAGE_TEMPLATE,
        TUTORING_CONVERSATION_STAGE_TEMPLATE,
    ):
        return lines
    block = tuple(lines[fixed:])
    if (
        len(block) != STAGE_BLOCK_LINES[request.template]
        or block not in STAGE_PROMPT_BLOCKS[request.template]
    ):
        raise MinimisationViolationError("minimisation: unrecognised stage instruction text")
    return lines[:fixed]


def _assert_rephrase_template(request: LLMRequest) -> None:
    header, marker, body = request.prompt.partition(_PASSAGES_MARKER)
    if not marker:
        raise MinimisationViolationError("minimisation: not the grounded rephrase template")
    lines = _split_stage_block(request, header.split("\n"), len(_HEADER_LINES))
    if len(lines) != len(_HEADER_LINES) or not all(
        p.match(line) for p, line in zip(_HEADER_LINES, lines, strict=True)
    ):
        raise MinimisationViolationError("minimisation: unrecognised instruction text")
    expected = "\n".join(f"[{i}] {text}" for i, text in enumerate(request.grounding, 1))
    if body != expected:
        raise MinimisationViolationError("minimisation: prompt carries text beyond the grounding")
    if request.selected_option and _option_not_authored(request):
        raise MinimisationViolationError("minimisation: selected option is not authored")


def _split_conversation(request: LLMRequest, lines: list[str]) -> list[str]:
    """For a follow-up turn: check and remove the conversation lines that follow the tutoring
    header. The turn numbers must be in range, and the earlier-turn lines must be exactly
    ``request.prior_turns``, numbered, one non-empty line each, no more than the turns so far."""
    fixed = len(_TUTORING_HEADER_LINES)
    prior = request.prior_turns
    if request.template not in CONVERSATION_TEMPLATES:
        if prior:
            raise MinimisationViolationError("minimisation: earlier turns outside a conversation")
        return lines
    head = lines[fixed : fixed + len(_CONVERSATION_LINES)]
    found = [p.match(line) for p, line in zip(_CONVERSATION_LINES, head, strict=False)]
    turn_m, repeat_m, count_m = (*found, None, None, None)[:3]
    if len(head) != len(_CONVERSATION_LINES) or turn_m is None or repeat_m is None:
        raise MinimisationViolationError("minimisation: unrecognised conversation text")
    if count_m is None:
        raise MinimisationViolationError("minimisation: unrecognised conversation text")
    turn, cap, count = int(turn_m.group(1)), int(turn_m.group(2)), int(count_m.group(1))
    if not 2 <= turn <= cap <= MAX_TUTORING_TURNS or count != len(prior) or count >= turn:
        raise MinimisationViolationError("minimisation: conversation turn out of range")
    if any(not t.strip() or "\n" in t or len(t) > _MAX_PRIOR_TURN_CHARS for t in prior):
        raise MinimisationViolationError("minimisation: an earlier turn is not one line")
    start = fixed + len(_CONVERSATION_LINES)
    expected = [f"({i}) {text}" for i, text in enumerate(prior, 1)]
    if lines[start : start + count] != expected:
        raise MinimisationViolationError("minimisation: prompt carries text beyond the turns")
    return lines[:fixed] + lines[start + count :]


def _assert_tutoring_template(request: LLMRequest) -> None:
    """Exactly the tutoring-turn template: fixed lines, in-range passage references, the passages
    in ``request.grounding`` order, and the learner's chosen option — which must be present, one of
    the authored options, and identical to ``request.selected_option``. A follow-up turn also
    carries the conversation lines (``_split_conversation``)."""
    header, marker, body = request.prompt.partition(_PASSAGES_MARKER)
    if not marker:
        raise MinimisationViolationError("minimisation: not the tutoring-turn template")
    lines = _split_conversation(request, header.split("\n"))
    lines = _split_stage_block(request, lines, len(_TUTORING_HEADER_LINES))
    if len(lines) != len(_TUTORING_HEADER_LINES):
        raise MinimisationViolationError("minimisation: unrecognised instruction text")
    found = [p.match(line) for p, line in zip(_TUTORING_HEADER_LINES, lines, strict=True)]
    matches = [m for m in found if m is not None]
    if len(matches) != len(found):
        raise MinimisationViolationError("minimisation: unrecognised instruction text")
    expected = "\n".join(f"[{i}] {text}" for i, text in enumerate(request.grounding, 1))
    if body != expected:
        raise MinimisationViolationError("minimisation: prompt carries text beyond the grounding")
    question_m, correction_m, chosen_m = matches[7], matches[8], matches[9]
    question = int(question_m.group(1))
    correction = int(correction_m.group(1)) if correction_m.group(1) else None
    passages = len(request.grounding)
    if not 1 <= question <= passages or (
        correction is not None and (not 1 <= correction <= passages or correction == question)
    ):
        raise MinimisationViolationError("minimisation: passage reference out of range")
    if (
        not request.selected_option
        or _option_not_authored(request)
        or chosen_m.group(1) != request.selected_option
    ):
        raise MinimisationViolationError("minimisation: selected option is not authored")


def assert_minimised(request: LLMRequest) -> None:
    """Refuse (``MinimisationViolationError``) anything but lesson passages + a selected option.

    Rules: the prompt is exactly the grounded template ``request.template`` names — the rephrase
    template, or the guided-tutoring template — whose passage lines are ``request.grounding`` in
    order; no transmitted text matches an identifier shape or a ``never_send`` value; a selected
    option, if any, is one of the authored options (the tutoring template requires one). An
    unknown template name is refused.
    """
    if not request.grounding:
        raise MinimisationViolationError("minimisation: no lesson grounding")
    if len(request.grounding) > _MAX_PASSAGES or len(request.prompt) > _MAX_PROMPT_CHARS:
        raise MinimisationViolationError("minimisation: prompt too large")
    if not 0 < request.max_output_tokens <= MAX_OUTPUT_TOKENS:
        raise MinimisationViolationError("minimisation: output budget out of range")
    if request.template in REPHRASE_TEMPLATES:
        if request.prior_turns:
            raise MinimisationViolationError("minimisation: earlier turns outside a conversation")
        _assert_rephrase_template(request)
    elif request.template in TUTORING_TEMPLATES:
        _assert_tutoring_template(request)
    else:
        raise MinimisationViolationError("minimisation: unknown prompt template")
    option = request.selected_option
    for text in (*request.grounding, option, *request.prior_turns):
        hits = _identifier_hits(text, request.never_send)
        if hits:
            raise MinimisationViolationError(
                "minimisation: identifier-shaped content (" + ",".join(sorted(set(hits))) + ")"
            )


def _system_prompt(template: str) -> str:
    if template in CONVERSATION_TEMPLATES:
        return TUTORING_CONVERSATION_SYSTEM_PROMPT
    return TUTORING_SYSTEM_PROMPT if template in TUTORING_TEMPLATES else SYSTEM_PROMPT


# ---------------------------------------------------------------------------- cost


def cost_micros(
    model: str,
    *,
    input_tokens: int,
    output_tokens: int,
    cache_write_tokens: int,
    cache_read_tokens: int,
    inference_geo: str,
) -> int:
    """Cost in micro-USD from the response ``usage`` (rounded up; never under-counts)."""
    p_in, p_out, p_write, p_read = _PRICES[model]
    raw = (
        input_tokens * p_in
        + output_tokens * p_out
        + cache_write_tokens * p_write
        + cache_read_tokens * p_read
    ) * _GEO_MULTIPLIER.get(inference_geo, Decimal(1))
    return int(raw.to_integral_value(rounding=ROUND_CEILING))


# ---------------------------------------------------------------------------- adapter


@dataclass(frozen=True)
class SentRequest:
    """What the adapter transmitted for one call (kept for tests/evaluation; counts + ids only)."""

    model: str
    request_id: str
    inference_geo: str


class AnthropicGateway:
    """``LLMGateway`` over the official ``anthropic`` SDK. Refuses to exist without FD-03 config."""

    def __init__(
        self,
        *,
        provider: str,
        api_key: str,
        inference_geo: str,
        zdr_confirmed: str,
        fd03_approval_ref: str,
        purpose: str = PRODUCTION_PURPOSE,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        http_client: httpx2.Client | None = None,
    ) -> None:
        problems = anthropic_config_problems(
            provider=provider,
            api_key=api_key,
            inference_geo=inference_geo,
            zdr_confirmed=zdr_confirmed,
            fd03_approval_ref=fd03_approval_ref,
            purpose=purpose,
        )
        if problems:
            raise AnthropicNotApprovedError(problems)
        self.purpose = purpose
        import anthropic  # lazy: the SDK is loaded only once every approval setting is present

        self._sdk = anthropic
        self.inference_geo = inference_geo.strip().lower()
        self.fd03_approval_ref = fd03_approval_ref.strip()
        self.name = ANTHROPIC_PROVIDER
        self._client = anthropic.Anthropic(
            api_key=api_key.strip(),  # explicit: env/profile/federation credentials are not read
            base_url=ANTHROPIC_API_BASE_URL,
            timeout=timeout_seconds if timeout_seconds > 0 else DEFAULT_TIMEOUT_SECONDS,
            max_retries=max(0, max_retries),
            open_telemetry=False,  # no request/response content in traces
            http_client=http_client,
        )
        self.sent: list[SentRequest] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        assert_minimised(request)  # raises before anything is transmitted
        model = TIER_MODELS[request.tier]
        request_id = f"req-{uuid.uuid4().hex}"  # opaque, random, never derived from the learner
        sdk = self._sdk
        user_content: list[anthropic.types.TextBlockParam] = [
            # The rendered lesson prompt is identical for every learner on the same lesson, style,
            # locale and age band, so it is the cached prefix. Short prefixes (below the model's
            # minimum cacheable length) simply do not cache.
            {"type": "text", "text": request.prompt, "cache_control": {"type": "ephemeral"}}
        ]
        tutoring = request.template in TUTORING_TEMPLATES
        # The tutoring template already carries the chosen option on its own line.
        if request.selected_option and not tutoring:
            user_content.append(
                {
                    "type": "text",
                    "text": f"The learner selected this option: {request.selected_option}",
                }
            )
        self.sent.append(SentRequest(model, request_id, self.inference_geo))
        try:
            message = self._client.messages.create(
                model=model,
                max_tokens=MAX_OUTPUT_TOKENS,
                system=[
                    {
                        "type": "text",
                        "text": _system_prompt(request.template),
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[{"role": "user", "content": user_content}],
                thinking={"type": "between_tools"},
                output_config={"effort": EFFORT},
                inference_geo=self.inference_geo,
                metadata={"user_id": request_id},
            )
        except sdk.APITimeoutError as exc:
            raise ProviderTimeoutError("timeout") from exc
        except sdk.APIConnectionError as exc:
            raise ProviderConnectionError("connection") from exc
        except sdk.RateLimitError as exc:
            raise ProviderRateLimitedError("rate_limited") from exc
        except sdk.APIStatusError as exc:
            raise ProviderResponseError(f"status_{exc.status_code}") from exc
        except sdk.AnthropicError as exc:
            raise ProviderResponseError(type(exc).__name__) from exc

        usage = message.usage
        cache_write = usage.cache_creation_input_tokens or 0
        cache_read = usage.cache_read_input_tokens or 0
        prompt_tokens = usage.input_tokens + cache_write + cache_read
        cost = cost_micros(
            model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_write_tokens=cache_write,
            cache_read_tokens=cache_read,
            inference_geo=self.inference_geo,
        )
        text = "".join(block.text for block in message.content if block.type == "text")
        response = LLMResponse(
            text=text,
            tier=request.tier,
            tokens=prompt_tokens + usage.output_tokens,
            provider=f"{ANTHROPIC_PROVIDER}:{model}",
            grounded=True,
            prompt_tokens=prompt_tokens,
            completion_tokens=usage.output_tokens,
            cost_micros=cost,
        )
        if message.stop_reason == "refusal":
            category = message.stop_details.category if message.stop_details else None
            unusable = replace(response, text="")
            raise ProviderRefusedError(f"refusal:{category or 'uncategorised'}", billed=unusable)
        if message.stop_reason != "end_turn":
            unusable = replace(response, text="")
            raise ProviderIncompleteError(f"stop_reason:{message.stop_reason}", billed=unusable)
        return response


def anthropic_gateway(
    settings: Settings, *, http_client: httpx2.Client | None = None
) -> AnthropicGateway:
    """Build the adapter from settings (raises ``AnthropicNotApprovedError`` if incomplete)."""
    return AnthropicGateway(
        provider=settings.ai_provider,
        api_key=settings.ai_anthropic_api_key,
        inference_geo=settings.ai_inference_geo,
        zdr_confirmed=settings.ai_zdr_confirmed,
        fd03_approval_ref=settings.ai_fd03_approval_ref,
        timeout_seconds=settings.ai_timeout_seconds,
        http_client=http_client,
    )
