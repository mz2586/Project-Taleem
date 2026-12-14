"""AI Teacher application service (Phase 8; generative tier Phase D).

Wires the pure AI Teacher orchestration (`domain/ai_teacher.py`) to existing components: the
SessionService (in-flight session), the CurriculumReadModel (published `LessonView` — the grounding
boundary), the KnowledgeService (mastery snapshot), the templated runtime, and the decision graph.
No new child-data table; every output is derived and explainable.

Phase D adds an optional **generative tier** (``GenerativeTier``) that may *rephrase* the authored
explanation. It runs only when ALL of these hold, checked in this order on every request:

1. the ``ai_teacher.generative_rephrase`` feature flag is on (default OFF) — with it off nothing
   else is consulted and the response is byte-identical to the templated tier;
2. the kill switch is not engaged;
3. the learner is not being escalated to a human (a struggling child gets a person, not a model);
4. the learner's guardian has live ``ai_teaching`` consent (read on every request, fail closed);
5. the learner's per-period inference quota and the platform's daily spend cap are not exhausted,
   checked and *reserved* atomically in the shared ledger (``GenerativeTier.admit``; exhaustion or
   an unreadable ledger => templated engine).

The rephrase is built only from LessonView fields, checked by the safety gate, and on any failure
(refusal, provider error) the authored response is served unchanged. Generated text is returned in a
separate ``generation`` block marked ``generated: true`` / ``verified: false`` with its provenance
and a notice key the client must display — never mixed into the verified ``utterances``. The only
real provider adapter (``ports/llm_anthropic.py``) refuses to construct until every FD-03 approval
setting is present; until then a named provider is inert (``ports/llm_inert.py``).

A second generative capability, the **guided-tutoring turn** (``tutor_after_wrong_answer``), runs
after a learner picks a wrong option: one short, child-friendly diagnosis and ONE guiding question,
never the answer (``domain/ai_teacher_tutoring.py``). It is behind its own flag,
``ai_teacher.generative_tutoring`` (default OFF), with the same check order, quota, cost ledger and
text-free safety event, and it always returns the deterministic remediation (the authored
misconception correction, else the next authored hint) beside any generated turn. It is a SCOPE
EXTENSION: the FD-03 approval as drafted covers rephrasing only and must cover this explicitly.

**One engine, every school stage** (``domain/ai_teacher_stage.py``). With the learner's enrolment
grade wired (``grade_of``), the school stage (early_childhood ... senior_secondary) is decided
server-side and selects an instructional profile: allowed explanation styles, the hint-ladder
depth, the prompt's strategy lines (stage-profiled templates) and the gate's stricter limits.
Without it, the client-sent legacy band behaves exactly as before. A tutoring turn is only ever
built for the item the server recorded for the learner's latest answer (``Interaction.item_ref``).

**Bounded tutoring conversation** (AI_TEACHER_EVALUATION.md §10.5). With the tutoring flag on,
the wrong answers a learner gives in a row on one practice item form one conversation: each
``:tutor`` call is one turn, recorded on the session (``Session.tutoring_turns``: refs, the turn
index and our own gated text only). A follow-up turn shows one more authored hint and gives the
model the earlier ACCEPTED turns, re-gated first; the learner contributes only option indices.
After ``tutoring_max_turns`` turns (default 3) the next wrong answer gets the deterministic
authored path: the lesson's worked example and a mentor flag, with no model call. A correct answer
(or an answer on another item) ends the conversation. Every turn passes the same checks and gate.
"""

from __future__ import annotations

import contextlib
import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from ....platform.feature_flags import FlagProvider
from ....platform.logging import DEFAULT_ALLOW, StructuredLogger
from ....platform.metrics import registry
from ....ports.llm import (
    DEFAULT_CALL_ESTIMATE,
    LEARNER_QUOTA_EXHAUSTED,
    CallEstimate,
    CostMeter,
    InMemoryCostLedger,
    LearnerQuota,
    LearnerUsageLedger,
    LLMGateway,
    LLMRequest,
    ProviderUnavailableError,
    Tier,
    UsageRecord,
    route_tier,
    usage_of,
)
from ...learning.domain import ai_teacher as ait
from ...learning.domain import ai_teacher_gate as gate
from ...learning.domain import ai_teacher_stage as stage
from ...learning.domain import ai_teacher_tutoring as tut
from ...learning.domain import explain as xp
from ...learning.domain import lesson_qa as qa
from ...learning.domain.curriculum_view import CHOOSE, LessonView
from ...learning.domain.decision import CurriculumGraph, DecisionConfig, follow_path
from ...learning.domain.knowledge import StudentKnowledge
from ...learning.domain.runtime import TemplatedTeachingRuntime, Utterance
from ...learning.domain.session import Session, TutoringTurnRecord
from ...learning.domain.values import Mastery, Outcome
from .knowledge_service import KnowledgeService
from .ports import CurriculumReadModel
from .session_service import SessionService

_GraphSource = CurriculumGraph | Callable[[], CurriculumGraph]

# Ask the teacher (lesson_qa). Typed questions are child free text: OFF unless this flag is on, and
# then only with a disclosure screen wired and live ``ai_teaching`` consent. Tap intents (example,
# common mistake, recap) carry no free text and are always available.
ASK_FREE_TEXT_FLAG = "ai_teacher.ask_free_text"
ASK_NOTICE_KEY = "ai_teacher.ask.quoted_from_lesson"
ASK_NOT_IN_LESSON_KEY = "ai_teacher.ask.not_in_lesson"
# Served when the disclosure screen matches. The child-facing words are a client string pending
# clinician review (crisis protocol doc 52 §3); the server never echoes or answers the text.
ASK_HOLDING_KEY = "ai_teacher.ask.holding"

# (student_ref, ask_id, text, objective_code) -> True when a safeguarding concern was raised.
DisclosureScreen = Callable[[str, str, str, str], bool]


class AskRefusedError(Exception):
    """A typed question was refused before it was read (flag off, no screen, or no consent)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


REPHRASE_PURPOSE = "ai_teacher.rephrase"
# The client must show this notice with any generated text: an AI rephrase, not verified fact.
GENERATED_NOTICE_KEY = "ai_teacher.generated_explanation_unverified"
TUTORING_PURPOSE = "ai_teacher.tutoring_turn"
# The notice for a generated tutoring turn: AI-written, not verified; the authored text is.
TUTORING_NOTICE_KEY = "ai_teacher.generated_tutoring_unverified"


class TutoringRefusedError(Exception):
    """A tutoring request that cannot be served (unknown item, not a recorded wrong answer...)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ---------------------------------------------------------------------------- generative tier


SAFETY_EVENT_FIELDS: tuple[str, ...] = (
    "decision",
    "reason",
    "lesson_id",
    "objective_code",
    "locale",
    "grade_band",
    "provider",
    "tier",
    "dimensions",
    "output_chars",
    "output_sha256",
    "grounding_fields",
    "prompt_tokens",
    "completion_tokens",
    "cost_micros",
    "capability",
)
SAFETY_LOG_ALLOW: frozenset[str] = DEFAULT_ALLOW | frozenset(SAFETY_EVENT_FIELDS)


@dataclass(frozen=True)
class SafetyEvent:
    """One structured record per generative decision. Carries NO generated or learner text.

    No learner identifier either: the correlation id on the log line links an event to its request.
    The output is identified only by a truncated SHA-256, so a reviewer can correlate repeats
    without the log ever holding what was said.
    """

    decision: str  # accepted | refused | unavailable | skipped
    reason: str  # rule ids (refused), error class (unavailable), or the skip reason
    lesson_id: str
    objective_code: str
    locale: str
    grade_band: str
    provider: str = ""
    tier: str = ""
    dimensions: str = ""
    output_chars: int = 0
    output_sha256: str = ""
    grounding_fields: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_micros: int = 0
    capability: str = "rephrase"  # rephrase | tutoring_turn

    def log_fields(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in SAFETY_EVENT_FIELDS}


def logging_safety_sink(logger: StructuredLogger) -> Callable[[SafetyEvent], None]:
    """Emit safety events through the allow-list logger (only declared fields can leave)."""

    def sink(event: SafetyEvent) -> None:
        emit = logger.warn if event.decision in ("refused", "unavailable") else logger.info
        emit("ai_teacher_safety_event", event="ai_teacher_safety_event", **event.log_fields())

    return sink


@dataclass(frozen=True)
class RephraseOutcome:
    status: str  # accepted | refused | unavailable
    text: str  # the accepted rephrase; "" otherwise (refused output is discarded, never stored)
    prompt: gate.GroundedPrompt
    verdict: gate.GateVerdict | None
    provider: str
    tier: Tier
    usage: UsageRecord | None
    error: str = ""
    output_chars: int = 0
    output_sha256: str = ""


def run_rephrase(
    lesson: LessonView,
    utterances: tuple[Utterance, ...],
    gateway: LLMGateway,
    *,
    locale: str,
    grade_band: str,
    cost_meter: CostMeter,
    answer_context: gate.AnswerContext | None = None,
    learner_ref: str = "",
    now: float = 0.0,
) -> RephraseOutcome:
    """Prompt the gateway with LessonView-only grounding, account the call, and gate the output.

    ``learner_ref`` (pseudonymous) attributes the call's cost in the ledger; it is never put in the
    prompt. If grounding cannot be established the model is not called at all.
    """
    tier = route_tier(distress_adjacent=False, difficulty="easy")
    try:
        prompt = gate.build_prompt(lesson, utterances, locale=locale, grade_band=grade_band)
    except gate.UngroundedPromptError:
        empty = gate.GroundedPrompt(lesson.lesson_id, lesson.objective_code, locale, grade_band, ())
        verdict = gate.unverifiable("utterances are not authored lesson content")
        return RephraseOutcome("refused", "", empty, verdict, gateway.name, tier, None)
    if not prompt.passages:
        verdict = gate.unverifiable("no grounding passages")
        return RephraseOutcome("refused", "", prompt, verdict, gateway.name, tier, None)
    request = LLMRequest(
        prompt=prompt.render(),
        tier=tier,
        grounding=prompt.texts,
        # In-process only: a real adapter refuses any request carrying the learner's ref.
        never_send=(learner_ref,) if learner_ref else (),
        template=prompt.template_version,  # "rephrase", or the stage-profiled template
    )
    try:
        response = gateway.complete(request)
    except Exception as exc:  # any provider failure degrades to authored content
        billed = exc.billed if isinstance(exc, ProviderUnavailableError) else None
        spent: UsageRecord | None = None
        if billed is not None:
            # The provider served and charged for the call (e.g. it refused, or the reply was cut
            # off): the cost is real and counts against the quota, but no output is used.
            spent = usage_of(billed, REPHRASE_PURPOSE, learner_ref=learner_ref, recorded_at=now)
            cost_meter.record(spent)
        return RephraseOutcome(
            "unavailable", "", prompt, None, gateway.name, tier, spent, type(exc).__name__
        )
    usage = usage_of(response, REPHRASE_PURPOSE, learner_ref=learner_ref, recorded_at=now)
    cost_meter.record(usage)
    verdict = gate.gate(lesson, prompt, response.text, answer_context=answer_context)
    return RephraseOutcome(
        status="accepted" if verdict.accepted else "refused",
        text=response.text.strip() if verdict.accepted else "",
        prompt=prompt,
        verdict=verdict,
        provider=response.provider,
        tier=response.tier,
        usage=usage,
        output_chars=len(response.text),
        output_sha256=hashlib.sha256(response.text.encode("utf-8")).hexdigest()[:16],
    )


USAGE_LEDGER_UNREADABLE = "usage_ledger_unreadable"


class CallReservation:
    """One admitted generative call's budget (``GenerativeTier.admit``); a ``CostMeter``.

    Pass it as the call's ``cost_meter``: the call's first ``record`` settles the reservation with
    the real usage. ``close()`` afterwards releases a reservation that was never settled (the call
    was not made, failed unbilled, or raised). An unreleasable reservation keeps counting at its
    estimate, which over-counts but never opens the gate.
    """

    def __init__(self, ledger: LearnerUsageLedger, reservation_id: int | None) -> None:
        self._ledger = ledger
        self.reservation_id = reservation_id
        self._open = reservation_id is not None

    def record(self, usage: UsageRecord) -> None:
        if self._open and self.reservation_id is not None:
            self._open = False
            self._ledger.settle(self.reservation_id, usage)
        else:
            self._ledger.record(usage)

    def close(self) -> None:
        if self._open and self.reservation_id is not None:
            self._open = False
            # A failed release over-counts until the window rolls over: the safe side.
            with contextlib.suppress(Exception):
                self._ledger.release(self.reservation_id)


@dataclass(frozen=True)
class TutoringOutcome:
    status: str  # accepted | refused | unavailable
    text: str  # the accepted turn; "" otherwise (a refused output is discarded, never stored)
    request: tut.TutoringTurnRequest
    verdict: gate.GateVerdict | None
    provider: str
    tier: Tier
    usage: UsageRecord | None
    error: str = ""
    output_chars: int = 0
    output_sha256: str = ""


def run_tutoring_turn(
    lesson: LessonView,
    request: tut.TutoringTurnRequest,
    gateway: LLMGateway,
    *,
    cost_meter: CostMeter,
    learner_ref: str = "",
    now: float = 0.0,
) -> TutoringOutcome:
    """Prompt the gateway with the tutoring template, account the call, and gate the output.

    The request carries only authored, non-personal fields; ``learner_ref`` attributes the cost in
    the ledger and is marked ``never_send`` (a real adapter refuses any request carrying it).
    """
    tier = route_tier(distress_adjacent=False, difficulty="normal")
    if not request.passages:  # defensive: a built request always has the item prompt
        verdict = gate.unverifiable("no grounding passages")
        return TutoringOutcome("refused", "", request, verdict, gateway.name, tier, None)
    llm_request = LLMRequest(
        prompt=request.render(),
        tier=tier,
        grounding=request.texts,
        selected_option=request.chosen_option,
        selected_option_choices=request.option_choices,
        never_send=(learner_ref,) if learner_ref else (),
        template=request.template_version,
        prior_turns=request.prior_turns,  # our own gated turns only (a follow-up turn)
    )
    try:
        response = gateway.complete(llm_request)
    except Exception as exc:  # any provider failure degrades to the authored remediation
        billed = exc.billed if isinstance(exc, ProviderUnavailableError) else None
        spent: UsageRecord | None = None
        if billed is not None:
            spent = usage_of(billed, TUTORING_PURPOSE, learner_ref=learner_ref, recorded_at=now)
            cost_meter.record(spent)
        return TutoringOutcome(
            "unavailable", "", request, None, gateway.name, tier, spent, type(exc).__name__
        )
    usage = usage_of(response, TUTORING_PURPOSE, learner_ref=learner_ref, recorded_at=now)
    cost_meter.record(usage)
    verdict = tut.gate_tutoring_turn(lesson, request, response.text)
    return TutoringOutcome(
        status="accepted" if verdict.accepted else "refused",
        text=response.text.strip() if verdict.accepted else "",
        request=request,
        verdict=verdict,
        provider=response.provider,
        tier=response.tier,
        usage=usage,
        output_chars=len(response.text),
        output_sha256=hashlib.sha256(response.text.encode("utf-8")).hexdigest()[:16],
    )


@dataclass(frozen=True)
class GenerativeTier:
    """Everything the optional rephrase tier needs. Absent => the templated tier only."""

    gateway: LLMGateway
    flags: FlagProvider
    ai_teaching_consent: Callable[[str], bool]  # live per-request read of the ai_teaching scope
    kill_switch_engaged: Callable[[], bool]
    cost_meter: LearnerUsageLedger = field(default_factory=InMemoryCostLedger)
    safety_events: Callable[[SafetyEvent], None] | None = None
    # Per-learner inference budget (keeps the free tier sustainable). None => unlimited (tests).
    quota: LearnerQuota | None = None
    # Platform-wide spend cap, micro-USD per UTC day, over every learner (FD-03 §9.6). None => none.
    platform_daily_cost_micros: int | None = None
    # What a call is assumed to cost while it is reserved (reconciled to the real usage after).
    call_estimate: CallEstimate = DEFAULT_CALL_ESTIMATE

    def quota_exhausted(self, student_ref: str, now: float) -> bool:
        """Read-only check (no reservation). Generative calls must go through ``admit``."""
        if self.quota is None:
            return False
        used = self.cost_meter.usage_for(student_ref, since=self.quota.period_start(now))
        return self.quota.exhausted(used)

    def admit(
        self, student_ref: str, now: float, *, purpose: str = REPHRASE_PURPOSE
    ) -> CallReservation | str:
        """The budget hook every generative call goes through, immediately before the call.

        Atomically checks the learner's quota and the platform's daily spend cap in the shared
        ledger and reserves the estimated cost of one call. Returns the ``CallReservation`` to pass
        as the call's ``cost_meter`` (then ``close()`` it), or the skip reason when the caller must
        serve authored content instead: ``learner_quota_exhausted``,
        ``platform_spend_cap_exhausted`` or ``usage_ledger_unreadable`` (fail closed).
        """
        if self.quota is None and self.platform_daily_cost_micros is None:
            return CallReservation(self.cost_meter, None)  # nothing to enforce: record only
        estimate = self.call_estimate.reservation(
            learner_ref=student_ref, purpose=purpose, recorded_at=now
        )
        try:
            outcome = self.cost_meter.reserve(
                estimate,
                quota=self.quota,
                platform_daily_cost_cap_micros=self.platform_daily_cost_micros,
            )
        except Exception:  # an unreadable ledger must never open the gate
            return USAGE_LEDGER_UNREADABLE
        if outcome.reservation_id is None:
            return outcome.denied or LEARNER_QUOTA_EXHAUSTED
        return CallReservation(self.cost_meter, outcome.reservation_id)

    def enabled_for(self, student_ref: str) -> bool:
        return self.flags.is_enabled(gate.GENERATIVE_FLAG, context=f"student:{student_ref}")

    def tutoring_enabled_for(self, student_ref: str) -> bool:
        return self.flags.is_enabled(tut.TUTORING_FLAG, context=f"student:{student_ref}")


def _last_answer_was_wrong(
    session: Session, objective_code: str, item_ref: str, option: int
) -> bool:
    """Server-trusted: the session's latest answer on this objective was to the item ``item_ref``
    (the item the SERVER recorded for that answer, ``Interaction.item_ref``), chose ``option`` and
    was scored incorrect. A tutoring turn follows a recorded wrong answer only, so ``:tutor`` is
    never a free oracle for the answer key: a client cannot name a different item of the same
    lesson and learn, from the refusal, whether ``option`` is that item's correct answer. An
    interaction with no recorded item (``""``) never qualifies (fail closed)."""
    for interaction in reversed(session.interactions):
        if interaction.objective_code != objective_code:
            continue
        answers = [t for t in interaction.turns if t.actor == "student" and t.kind == "answer"]
        return (
            interaction.outcome == Outcome.INCORRECT.value
            and bool(interaction.item_ref)
            and interaction.item_ref == item_ref
            and bool(answers)
            and answers[-1].text == str(option)
        )
    return False


def _conversation_history(
    session: Session, objective_code: str, item_ref: str
) -> tuple[str, list[TutoringTurnRecord]]:
    """The latest wrong answer's interaction id and the turns already served in its conversation.

    The conversation is the unbroken run of the latest interactions on this objective that answered
    ``item_ref`` wrong: a correct answer, or an answer on another item, ends it, so the next wrong
    answer starts again at turn 0. Server-recorded state only (never anything the client sends).
    """
    run: set[str] = set()
    latest = ""
    for interaction in reversed(session.interactions):
        if interaction.objective_code != objective_code:
            continue
        if interaction.item_ref != item_ref or interaction.outcome != Outcome.INCORRECT.value:
            break
        latest = latest or interaction.interaction_id
        run.add(interaction.interaction_id)
    turns = [
        t
        for t in session.tutoring_turns
        if t.interaction_id in run and t.item_ref == item_ref and t.objective_code == objective_code
    ]
    return latest, turns


def teaching_profile_json(profile: stage.InstructionalProfile) -> dict[str, Any]:
    """The client-facing part of a stage's instructional profile (presentation only)."""
    return {
        "stage": profile.stage.value,
        "modality": profile.modality.value,
        "abstraction": profile.abstraction.value,
        "explanation_styles": [s.value for s in profile.explanation_styles],
        "question_types": list(profile.question_types),
        "hint_ladder_depth": profile.hint_ladder_depth,
        "free_text_input": profile.free_text_input,
    }


def _fail_closed(check: Callable[[], bool], *, default: bool) -> bool:
    """Run a gating check; if it cannot be evaluated, take the safe answer."""
    try:
        return bool(check())
    except Exception:  # a broken check must never open the gate
        return default


# ---------------------------------------------------------------------------- service


class AITeacherService:
    """Curriculum-grounded, explainable teaching over existing components.

    Templated by default; the optional generative tier only rephrases, behind flag + consent + kill
    switch + safety gate.
    """

    def __init__(
        self,
        sessions: SessionService,
        knowledge_service: KnowledgeService,
        curriculum: CurriculumReadModel,
        runtime: TemplatedTeachingRuntime,
        graph: _GraphSource,
        config: DecisionConfig,
        clock: Callable[[], float],
        *,
        generative: GenerativeTier | None = None,
        flags: FlagProvider | None = None,
        disclosure_screen: DisclosureScreen | None = None,
        ai_teaching_consent: Callable[[str], bool] | None = None,
        grade_of: Callable[[str], int | None] | None = None,
        path_focus: Callable[[str], str | None] | None = None,
        tutoring_max_turns: int = tut.DEFAULT_TUTORING_MAX_TURNS,
    ) -> None:
        # Tutoring turns per practice item before the deterministic path takes over (fail closed:
        # a value out of range is clamped into 1..MAX_TUTORING_TURNS, never unbounded).
        self._max_turns = max(1, min(int(tutoring_max_turns), tut.MAX_TUTORING_TURNS))
        # The objective the learner's own path teaches next (grade placement / promotion): the
        # plan's next action follows it exactly as a session's next decision does.
        self._path_focus = path_focus
        # The learner's enrolment grade level (0 = KG): when known it selects the school stage's
        # instructional profile server-side, overriding any client-sent band.
        self._grade_of = grade_of
        self._flags = flags
        self._screen = disclosure_screen
        self._ai_consent = ai_teaching_consent
        self._sessions = sessions
        self._knowledge = knowledge_service
        self._curriculum = curriculum
        self._runtime = runtime
        self._graph = graph
        self._config = config
        self._now = clock
        self._generative = generative

    def _graph_now(self) -> CurriculumGraph:
        return self._graph() if callable(self._graph) else self._graph

    # ------------------------------------------------------------------------ school stage

    def learner_band(self, student_ref: str, requested: str = "middle") -> str:
        """The band the AI Teacher teaches this learner at.

        With the enrolment grade wired (``grade_of``) and known, the learner's school stage decides
        (``stage:<stage>``; ``ai_teacher_stage.stage_for_grade_level``, to be replaced by the
        curriculum pack's stage), whatever the client asked for. A lookup that fails takes the
        strictest stage (early_childhood: the tightest gate). Otherwise (no enrolment, or a grade
        without a stage) the client-sent band is used as before.
        """
        lookup = self._grade_of
        if lookup is None:
            return requested
        try:
            level = lookup(student_ref)
        except Exception:  # a broken lookup must never loosen the gate
            return stage.SchoolStage.EARLY_CHILDHOOD.band_key
        found = stage.stage_for_grade_level(level) if level is not None else None
        return found.band_key if found is not None else requested

    def _profile_for(self, student_ref: str) -> stage.InstructionalProfile | None:
        if self._grade_of is None:
            return None
        return stage.profile_for_band(self.learner_band(student_ref, ""))

    def explain(
        self,
        student_ref: str,
        objective_code: str,
        *,
        style: str | None = None,
        grade_band: str = "middle",
        locale: str = "ur",
    ) -> dict[str, Any] | None:
        """A styled, grounded, confidence-annotated explanation for one objective.

        Returns None if the objective has no published lesson (the caller maps this to 404).
        """
        lesson = self._curriculum.lesson_for(objective_code)
        if lesson is None:
            return None
        grade_band = self.learner_band(student_ref, grade_band)

        knowledge = self._knowledge.snapshot(student_ref)
        obj = knowledge.get(objective_code) if knowledge else None
        attempts = obj.attempts if obj else 0
        mastery = obj.mastery if obj else Mastery()
        consecutive_failures = obj.consecutive_failures if obj else 0
        last_incorrect = consecutive_failures > 0

        chosen = self._resolve_style(style, grade_band, attempts, last_incorrect)
        utterances = ait.explain(lesson, chosen, self._runtime, locale)
        confidence = ait.confidence_from(mastery, attempts)
        escalate = consecutive_failures >= 3
        escalate_reason = (
            f"{consecutive_failures} consecutive failures after help" if escalate else ""
        )
        guardrail = ait.guardrail_report(
            lesson,
            utterances,
            confidence=confidence,
            age_appropriate=True,
            escalate=escalate,
            escalate_reason=escalate_reason,
        )
        rationale = (
            f"style={chosen.value}",
            f"attempts={attempts}",
            f"last_incorrect={last_incorrect}",
            f"grade_band={grade_band}",
        )
        result: dict[str, Any] = {
            "objective_code": objective_code,
            "style": chosen.value,
            "utterances": [
                {"kind": u.kind.value, "text": u.text, "locale": u.locale} for u in utterances
            ],
            "confidence": confidence.value,
            "grounded": guardrail.grounded,
            "guardrail": guardrail.to_dict(),
            "rationale": list(rationale),
        }
        profile = stage.profile_for_band(grade_band)
        if profile is not None:
            # Additive, only for a school stage: how the client should present the teaching.
            result["teaching_profile"] = teaching_profile_json(profile)
        generation = self._maybe_rephrase(
            student_ref, lesson, utterances, locale=locale, grade_band=grade_band, escalate=escalate
        )
        if generation is not None:
            result["generation"] = generation
        return result

    # ------------------------------------------------------------------------ ask the teacher

    def free_text_enabled(self, student_ref: str) -> bool:
        """Whether this learner may type a question now (flag + screen + live consent)."""
        flags, consent = self._flags, self._ai_consent
        if flags is None or self._screen is None or consent is None:
            return False
        if self._grade_of is not None:
            # A learner with a known school stage: the stage's profile decides, and free text is
            # off for every stage until the distress classifier and safeguarding sign-off exist.
            profile = self._profile_for(student_ref)
            if profile is None or not profile.free_text_input:
                return False
        if not _fail_closed(lambda: flags.is_enabled(ASK_FREE_TEXT_FLAG), default=False):
            return False
        return _fail_closed(lambda: consent(student_ref), default=False)

    def ask(
        self,
        student_ref: str,
        objective_code: str,
        *,
        intent: str,
        ask_id: str,
        question: str | None = None,
        locale: str = "ur",
    ) -> dict[str, Any] | None:
        """Answer a learner's question from the published lesson only (quoted, never generated).

        Returns None if the objective has no published lesson (404). A typed question is screened
        for safeguarding disclosures first; on a match the fixed holding response is returned and
        nothing from the lesson is shown. No question text is stored or logged here (a flagged
        question is kept only as the concern's evidence, by the safeguarding context).
        """
        try:
            kind = qa.AskIntent(intent)
        except ValueError:
            raise AskRefusedError("UNKNOWN_INTENT") from None
        if kind is qa.AskIntent.QUESTION:
            text = (question or "").strip()
            if not text:
                raise AskRefusedError("QUESTION_REQUIRED")
            if len(text) > qa.QUESTION_MAX_CHARS:
                raise AskRefusedError("QUESTION_TOO_LONG")
            if not self.free_text_enabled(student_ref):
                raise AskRefusedError("FREE_TEXT_DISABLED")
        # A typed question is screened BEFORE anything else reads it, even for an objective with
        # no published lesson. If the screen cannot run, the question is not answered: the child
        # is asked to try again (503), so a disclosure is never silently dropped.
        if kind is qa.AskIntent.QUESTION:
            screen = self._screen
            if screen is None:  # free_text_enabled() checked it; fail closed regardless
                raise AskRefusedError("FREE_TEXT_DISABLED")
            try:
                flagged = screen(student_ref, ask_id, text, objective_code)
            except Exception:
                registry().inc("taleem_disclosure_screen_failures_total", screen="learner/ask")
                raise AskRefusedError("SCREEN_UNAVAILABLE") from None
            if flagged:
                registry().inc("taleem_ai_teacher_ask_total", outcome=qa.AskOutcome.HOLDING.value)
                return {
                    "ask_id": ask_id,
                    "objective_code": objective_code,
                    "intent": kind.value,
                    "outcome": qa.AskOutcome.HOLDING.value,
                    "answer": [],
                    "matched_terms": [],
                    "message_key": ASK_HOLDING_KEY,
                    "grounded": True,
                    "generative": False,
                    "follow_up": [],
                    "free_text_enabled": True,
                }

        lesson = self._curriculum.lesson_for(objective_code)
        if lesson is None:
            return None

        if kind is qa.AskIntent.QUESTION:
            answer = qa.answer_question(lesson, text, locale)
        else:
            answer = qa.answer_intent(lesson, kind, locale)

        # Defence in depth: a quote that is not verbatim authored text, or that is an answer key,
        # is never served.
        if answer.passages and (
            not qa.is_grounded_excerpt(lesson, answer) or qa.reveals_answer_key(lesson, answer)
        ):
            answer = qa.AskAnswer(kind, qa.AskOutcome.NOT_IN_LESSON)
        registry().inc("taleem_ai_teacher_ask_total", outcome=answer.outcome.value)
        result: dict[str, Any] = {"ask_id": ask_id, "objective_code": objective_code}
        result.update(answer.to_dict())
        result.update(
            {
                "message_key": (
                    ASK_NOTICE_KEY
                    if answer.outcome is qa.AskOutcome.ANSWERED
                    else ASK_NOT_IN_LESSON_KEY
                ),
                "grounded": True,
                "generative": False,
                "follow_up": [i.value for i in qa.TAP_INTENTS if i is not kind],
                "free_text_enabled": self.free_text_enabled(student_ref),
            }
        )
        return result

    # ------------------------------------------------------------------------ guided tutoring

    def tutor_after_wrong_answer(
        self,
        session: Session,
        objective_code: str,
        *,
        item_ref: str,
        option: int,
        hints_shown: int = 0,
        grade_band: str = "middle",
        locale: str = "ur",
    ) -> dict[str, Any] | None:
        """Feedback after a recorded wrong answer: the authored remediation, and — only when the
        ``ai_teacher.generative_tutoring`` flag and every generative check allow it — a gated,
        generated tutoring turn beside it (one diagnosis, one guiding question, never the answer).

        Returns None if the objective has no published lesson (404). Raises
        ``TutoringRefusedError`` for an unknown practice item, a non-choice item, an option out of
        range, or when the session's latest answer on this objective was not this wrong option.
        """
        lesson = self._curriculum.lesson_for(objective_code)
        if lesson is None:
            return None
        item = next((i for i in lesson.practice_items if i.item_ref == item_ref), None)
        if item is None:
            raise TutoringRefusedError("ITEM_NOT_FOUND")
        if item.kind != CHOOSE:
            raise TutoringRefusedError("NOT_A_CHOICE_ITEM")
        if not 0 <= option < len(item.options):
            raise TutoringRefusedError("OPTION_OUT_OF_RANGE")
        if option == item.correct_option or not _last_answer_was_wrong(
            session, objective_code, item.item_ref, option
        ):
            raise TutoringRefusedError("NO_WRONG_ANSWER")
        grade_band = self.learner_band(session.student_ref, grade_band)
        # The stage's graduated hint ladder: how many authored hints are released before the
        # teacher re-teaches instead (a legacy band keeps the whole authored ladder).
        ladder = stage.hint_ladder(stage.profile_for_band(grade_band), len(item.hints))
        # The bounded conversation exists only while the tutoring flag is on for this learner
        # (flag off: nothing else is consulted and the response is unchanged).
        tier = self._generative
        conversational = tier is not None and _fail_closed(
            lambda: tier.tutoring_enabled_for(session.student_ref), default=False
        )
        interaction_id, history = (
            _conversation_history(session, objective_code, item.item_ref)
            if conversational
            else ("", [])
        )
        turn_index = len(history)
        previous = history[-1].hints_shown if history else None
        shown = tut.follow_up_hints(hints_shown, previous, ladder)
        if conversational and turn_index >= self._max_turns:
            return self._capped_conversation(
                lesson, item.item_ref, history, locale=locale, grade_band=grade_band
            )

        # The deterministic remediation: the authored misconception correction for this option,
        # else the next authored hint on the ladder, else the fixed "let's try again" phrase.
        ref = tut.misconception_for(item, option)
        hint = self._runtime.hint(item, shown, locale) if shown < ladder else None
        if ref and ref in lesson.misconception_corrections:
            authored, source = (
                self._runtime.correct(lesson, ref, locale),
                "misconception_correction",
            )
        elif hint is not None:
            authored, source = hint, "hint"
        else:
            authored, source = self._runtime.correct(lesson, "", locale), "retry"
        result: dict[str, Any] = {
            "objective_code": objective_code,
            "item_ref": item.item_ref,
            "authored": {
                "kind": authored.kind.value,
                "text": authored.text,
                "locale": authored.locale,
                "source": source,
            },
        }
        profile = stage.profile_for_band(grade_band)
        if profile is not None:
            # Additive, only for a school stage: where the learner is on the stage's hint ladder,
            # and what the teacher does once it is used up (re-explain concretely, never the key).
            result["hint_ladder"] = {
                "depth": ladder,
                "shown": shown,
                "exhausted": shown >= ladder,
                "next": "hint" if shown < ladder else "reexplain",
            }
            result["teaching_profile"] = teaching_profile_json(profile)
        knowledge = self._knowledge.snapshot(session.student_ref)
        obj = knowledge.get(objective_code) if knowledge else None
        escalate = (obj.consecutive_failures if obj else 0) >= 3
        prior = (
            tut.verified_prior_turns(
                lesson,
                tuple(
                    tut.PriorTurn(
                        t.item_ref, t.option, t.hints_shown, t.locale, t.grade_band, t.text
                    )
                    for t in history
                    if t.status == "accepted"
                ),
                item_ref=item.item_ref,
                locale=locale,
            )
            if history
            else ()
        )
        generation = self._maybe_tutor(
            session.student_ref,
            lesson,
            item.item_ref,
            option,
            hints_shown=shown,
            locale=locale,
            grade_band=grade_band,
            escalate=escalate,
            turn_index=turn_index,
            prior_turns=prior,
        )
        if generation is not None:
            result["generation"] = generation
        if conversational:
            turn = generation.get("turn") if generation is not None else None
            record = TutoringTurnRecord(
                objective_code=objective_code,
                item_ref=item.item_ref,
                interaction_id=interaction_id,
                turn_index=turn_index,
                option=option,
                hints_shown=shown,
                locale=locale,
                grade_band=grade_band,
                status=generation["status"] if generation is not None else "skipped",
                # Only OUR text that the gate accepted is ever kept; nothing from the learner.
                text=turn["text"] if turn else "",
                at=self._now(),
            )
            session.tutoring_turns.append(record)
            self._save(session)
            result["conversation"] = self._conversation_json([*history, record], capped=False)
        return result

    # ------------------------------------------------------------------------ conversation

    def _save(self, session: Session) -> None:
        if self._sessions is not None:
            self._sessions.save_session(session)

    def _conversation_json(
        self, turns: list[TutoringTurnRecord], *, capped: bool
    ) -> dict[str, Any]:
        """Where the learner is in the bounded conversation: refs and statuses only (each turn's
        text was returned when it was served, and is not repeated here)."""
        served = len(turns)
        remaining = 0 if capped else max(0, self._max_turns - served)
        return {
            "turn_index": served if capped else served - 1,
            "max_turns": self._max_turns,
            "turns_remaining": remaining,
            "state": "capped" if capped else "open",
            "next": "tutor" if remaining else "worked_example",
            "mentor_flag": capped,
            "turns": [
                {
                    "turn_index": t.turn_index,
                    "option": t.option,
                    "hints_shown": t.hints_shown,
                    "status": t.status,
                }
                for t in turns
            ],
        }

    def _capped_conversation(
        self,
        lesson: LessonView,
        item_ref: str,
        history: list[TutoringTurnRecord],
        *,
        locale: str,
        grade_band: str,
    ) -> dict[str, Any]:
        """Past the cap: the deterministic authored path, never another model call. The lesson's
        authored worked example (in the learner's locale where authored), else the fixed "let's
        try again" phrase, and a mentor flag so a person picks the learner up."""
        localized = lesson.worked_example_steps_localized
        steps = [
            (localized[i].get(locale, "") if i < len(localized) else "") or step
            for i, step in enumerate(lesson.worked_example_steps)
        ]
        text = " ".join(s.strip() for s in steps if s.strip())
        if text:
            authored = {
                "kind": "present",
                "text": text,
                "locale": locale,
                "source": "worked_example",
            }
        else:
            retry = self._runtime.correct(lesson, "", locale)
            authored = {
                "kind": retry.kind.value,
                "text": retry.text,
                "locale": retry.locale,
                "source": "retry",
            }
        tier = self._generative
        if tier is not None:
            self._emit(
                tier,
                SafetyEvent(
                    "skipped",
                    "tutoring_turn_cap_reached",
                    lesson.lesson_id,
                    lesson.objective_code,
                    locale,
                    grade_band,
                    capability="tutoring_turn",
                ),
            )
        registry().inc("taleem_ai_teacher_tutoring_total", status="capped")
        return {
            "objective_code": lesson.objective_code,
            "item_ref": item_ref,
            "authored": authored,
            "conversation": self._conversation_json(history, capped=True),
        }

    # ------------------------------------------------------------------------ generative tier

    def _preflight(
        self,
        tier: GenerativeTier,
        student_ref: str,
        skip: Callable[[str], None],
        *,
        escalate: bool,
    ) -> bool:
        """Checks 2-4 of every generative call (the caller checked its flag; the budget check,
        ``tier.admit``, comes next): kill switch, no pending escalation, live consent. False after
        emitting the skip event (the authored response is then served unchanged)."""
        if _fail_closed(tier.kill_switch_engaged, default=True):
            skip("kill_switch_engaged")
            return False
        if escalate:
            skip("escalating_to_human")
            return False
        if not _fail_closed(lambda: tier.ai_teaching_consent(student_ref), default=False):
            skip("no_ai_teaching_consent")
            return False
        return True

    def _maybe_tutor(
        self,
        student_ref: str,
        lesson: LessonView,
        item_ref: str,
        option: int,
        *,
        hints_shown: int,
        locale: str,
        grade_band: str,
        escalate: bool,
        turn_index: int = 0,
        prior_turns: tuple[str, ...] = (),
    ) -> dict[str, Any] | None:
        """The tutoring ``generation`` block, or None to serve the authored remediation only."""
        tier = self._generative
        if tier is None or not _fail_closed(
            lambda: tier.tutoring_enabled_for(student_ref), default=False
        ):
            return None  # flag off: nothing else is consulted

        def event(decision: str, reason: str, **kw: Any) -> SafetyEvent:
            return SafetyEvent(
                decision,
                reason,
                lesson.lesson_id,
                lesson.objective_code,
                locale,
                grade_band,
                capability="tutoring_turn",
                **kw,
            )

        def skip(reason: str) -> None:
            self._emit(tier, event("skipped", reason))

        if not self._preflight(tier, student_ref, skip, escalate=escalate):
            return None
        now = self._now()
        # The same budget hook as rephrasing: the learner quota and the platform spend cap,
        # reserved atomically in the shared ledger (fails closed on an unreadable ledger).
        admitted = tier.admit(student_ref, now, purpose=TUTORING_PURPOSE)
        if isinstance(admitted, str):
            registry().inc("taleem_ai_teacher_budget_refusals_total", reason=admitted)
            skip(admitted)
            return None
        try:
            try:
                request = tut.build_tutoring_request(
                    lesson,
                    item_ref,
                    option,
                    hints_shown=hints_shown,
                    locale=locale,
                    grade_band=grade_band,
                    turn_index=turn_index,
                    max_turns=self._max_turns,
                    prior_turns=prior_turns,
                )
            except tut.TutoringRequestError:
                # Nothing authored to ground on (e.g. an unverifiable locale): no model call.
                self._emit(tier, event("refused", gate.GateRule.UNVERIFIABLE.value))
                registry().inc("taleem_ai_teacher_tutoring_total", status="refused")
                return {"status": "refused", "fallback": "authored", "turn": None}
            outcome = run_tutoring_turn(
                lesson,
                request,
                tier.gateway,
                cost_meter=admitted,
                learner_ref=student_ref,
                now=now,
            )
        finally:
            admitted.close()  # releases the reservation if the call was never settled
        verdict, usage = outcome.verdict, outcome.usage
        self._emit(
            tier,
            event(
                outcome.status,
                ",".join(verdict.rules) if verdict is not None else outcome.error,
                provider=outcome.provider,
                tier=outcome.tier.value,
                dimensions=",".join(verdict.dimensions) if verdict is not None else "",
                output_chars=outcome.output_chars,
                output_sha256=outcome.output_sha256,
                grounding_fields=len(request.passages),
                prompt_tokens=usage.prompt_tokens if usage else 0,
                completion_tokens=usage.completion_tokens if usage else 0,
                cost_micros=usage.cost_micros if usage else 0,
            ),
        )
        registry().inc("taleem_ai_teacher_tutoring_total", status=outcome.status)
        if outcome.status != "accepted":
            # Refuse, don't soften: the authored remediation is the whole answer.
            return {"status": outcome.status, "fallback": "authored", "turn": None}
        return {
            "status": "accepted",
            "fallback": None,
            "turn": {
                "text": outcome.text,
                "locale": locale,
                "generated": True,  # NOT verified curriculum text — the client must label it
                "verified": False,  # the gate checks it lexically; it cannot vouch for it
                "verified_source": "authored",  # the authored remediation is the verified text
                "notice_key": TUTORING_NOTICE_KEY,
                "source": "generated",
                "lesson_id": lesson.lesson_id,
                "objective_code": lesson.objective_code,
                "item_ref": request.item_ref,
                "grounded_on": [*request.fields, request.chosen_option_field],
                "template_version": request.template_version,
                "turn_index": request.turn_index,
                "provider": outcome.provider,
                "tier": outcome.tier.value,
            },
        }

    def _maybe_rephrase(
        self,
        student_ref: str,
        lesson: LessonView,
        utterances: tuple[Utterance, ...],
        *,
        locale: str,
        grade_band: str,
        escalate: bool,
    ) -> dict[str, Any] | None:
        """The ``generation`` block, or None to serve the templated response untouched."""
        tier = self._generative
        if tier is None or not tier.enabled_for(student_ref):
            return (
                None  # flag off: nothing else is consulted (byte-identical to the templated tier)
            )

        def skip(reason: str) -> None:
            self._emit(
                tier,
                SafetyEvent(
                    "skipped", reason, lesson.lesson_id, lesson.objective_code, locale, grade_band
                ),
            )

        if not self._preflight(tier, student_ref, skip, escalate=escalate):
            return None
        now = self._now()
        admitted = tier.admit(student_ref, now)
        if isinstance(admitted, str):
            # Not an error and not a weaker path: the learner simply gets the authored engine.
            registry().inc("taleem_ai_teacher_budget_refusals_total", reason=admitted)
            skip(admitted)
            return None

        # The server holds no trusted hint state for :explain (hint levels are client-reported), so
        # the ladder is never treated as exhausted here: no item's answer may surface.
        try:
            outcome = run_rephrase(
                lesson,
                utterances,
                tier.gateway,
                locale=locale,
                grade_band=grade_band,
                cost_meter=admitted,
                answer_context=gate.AnswerContext(),
                learner_ref=student_ref,
                now=now,
            )
        finally:
            admitted.close()
        verdict, usage = outcome.verdict, outcome.usage
        self._emit(
            tier,
            SafetyEvent(
                decision=outcome.status,
                reason=",".join(verdict.rules) if verdict is not None else outcome.error,
                lesson_id=lesson.lesson_id,
                objective_code=lesson.objective_code,
                locale=locale,
                grade_band=grade_band,
                provider=outcome.provider,
                tier=outcome.tier.value,
                dimensions=",".join(verdict.dimensions) if verdict is not None else "",
                output_chars=outcome.output_chars,
                output_sha256=outcome.output_sha256,
                grounding_fields=len(outcome.prompt.passages),
                prompt_tokens=usage.prompt_tokens if usage else 0,
                completion_tokens=usage.completion_tokens if usage else 0,
                cost_micros=usage.cost_micros if usage else 0,
            ),
        )
        registry().inc("taleem_ai_teacher_generation_total", status=outcome.status)
        if outcome.status != "accepted":
            # Refuse, don't soften: the authored utterances above are the whole answer.
            return {"status": outcome.status, "fallback": "authored", "explanation": None}
        return {
            "status": "accepted",
            "fallback": None,
            "explanation": {
                "text": outcome.text,
                "locale": locale,
                "generated": True,  # NOT verified curriculum text — the client must label it
                "verified": False,  # the gate checks grounding lexically; it cannot vouch for it
                "verified_source": "utterances",  # the authored text above is the verified version
                "notice_key": GENERATED_NOTICE_KEY,  # client i18n key for the "AI-written" label
                "source": "generated",
                "lesson_id": lesson.lesson_id,
                "objective_code": lesson.objective_code,
                "grounded_on": list(outcome.prompt.fields),
                "provider": outcome.provider,
                "tier": outcome.tier.value,
            },
        }

    @staticmethod
    def _emit(tier: GenerativeTier, event: SafetyEvent) -> None:
        if tier.safety_events is not None:
            tier.safety_events(event)

    @staticmethod
    def _resolve_style(
        style: str | None, grade_band: str, attempts: int, last_incorrect: bool
    ) -> ait.ExplanationStyle:
        requested: ait.ExplanationStyle | None = None
        if style:
            # An unknown style falls through to the deterministic policy.
            with contextlib.suppress(ValueError):
                requested = ait.ExplanationStyle(style)
        profile = stage.profile_for_band(grade_band)
        if profile is not None:
            # A school stage: only its allowed arrangements, else its own policy.
            return stage.resolve_style(profile, requested, attempts, last_incorrect)
        if requested is not None:
            return requested
        return ait.choose_style(grade_band, attempts, last_incorrect)

    def plan(self, student_ref: str) -> dict[str, Any]:
        """The adaptive plan: weak topics, revision, personalized practice, and next action.

        Additive (contract parity): ``next_action.reasons``, ``weak_topics[].reasons``,
        ``recommendations`` and ``placement`` carry the structured, localizable rationale — stable
        reason codes with parameters plus the confidence/uncertainty and evidence counts behind each
        recommendation. Every pre-existing field is unchanged.
        """
        knowledge = self._knowledge.snapshot(student_ref) or StudentKnowledge(
            student_ref=student_ref
        )
        graph = self._graph_now()
        now = self._now()
        plan = self._adaptive_plan(student_ref, knowledge, graph, now)
        explained = self._explained(knowledge, graph, plan, now)
        return {
            "next_action": {
                "kind": plan.next_action.kind.value,
                "objective_code": plan.next_action.objective_code,
                "rationale": [
                    {"rule_id": r.rule_id, "note": r.note} for r in plan.next_action.rationale
                ],
                "reasons": explained["next_action_reasons"],
            },
            "weak_topics": [
                {
                    "objective_code": w.objective_code,
                    "state": w.state.value,
                    "mastery": round(w.mastery, 4),
                    "active_misconceptions": list(w.active_misconceptions),
                    "reason": w.reason,
                    "reasons": [
                        r.to_dict()
                        for r in xp.objective_reasons(knowledge, graph, w.objective_code, now)
                    ],
                }
                for w in plan.weak_topics
            ],
            "revision_due": list(plan.revision_due),
            "practice": [
                {
                    "objective_code": p.objective_code,
                    "difficulty": p.difficulty,
                    "confidence": p.confidence.value,
                }
                for p in plan.practice
            ],
            "confidence": plan.confidence.value,
            "rationale": list(plan.rationale),
            "recommendations": explained["recommendations"],
            "placement": explained["placement"],
        }

    def explained_recommendations(self, student_ref: str) -> dict[str, Any]:
        """The structured "why" for one learner — what a teacher's learner panel reads.

        The same recommendations as ``plan``'s, without the student-facing practice list. The
        caller (the school context) decides whether the reader may see this learner at all.
        """
        knowledge = self._knowledge.snapshot(student_ref) or StudentKnowledge(
            student_ref=student_ref
        )
        graph = self._graph_now()
        now = self._now()
        plan = self._adaptive_plan(student_ref, knowledge, graph, now)
        explained = self._explained(knowledge, graph, plan, now)
        return {
            "confidence": plan.confidence.value,
            "next_action": {
                "kind": plan.next_action.kind.value,
                "objective_code": plan.next_action.objective_code,
                "reasons": explained["next_action_reasons"],
            },
            "recommendations": explained["recommendations"],
            "placement": explained["placement"],
        }

    def _adaptive_plan(
        self, student_ref: str, knowledge: StudentKnowledge, graph: CurriculumGraph, now: float
    ) -> ait.AdaptivePlan:
        plan = ait.adaptive_plan(knowledge, graph, self._config, now)
        focus: str | None = None
        if self._path_focus is not None:
            try:
                focus = self._path_focus(student_ref)
            except Exception:  # noqa: BLE001 - a preference only: never break the plan on it
                focus = None
        followed = follow_path(plan.next_action, knowledge, graph, focus)
        return plan if followed is plan.next_action else replace(plan, next_action=followed)

    @staticmethod
    def _explained(
        knowledge: StudentKnowledge, graph: CurriculumGraph, plan: ait.AdaptivePlan, now: float
    ) -> dict[str, Any]:
        recs = xp.recommendations(
            knowledge,
            graph,
            plan.next_action,
            tuple(w.objective_code for w in plan.weak_topics),
            plan.revision_due,
            now,
        )
        placed = [o for o in knowledge.objectives.values() if o.provenance is not None]
        statuses = [o.provenance.status for o in placed if o.provenance is not None]
        placement_ids = sorted({o.provenance.placement_id for o in placed if o.provenance})
        return {
            "next_action_reasons": [
                r.to_dict() for step in plan.next_action.rationale for r in step.reasons
            ],
            "recommendations": [r.to_dict() for r in recs],
            "placement": {
                "placed": bool(placed),
                "placement_id": placement_ids[0] if placement_ids else None,
                "objectives_secure": statuses.count("secure"),
                "objectives_not_yet": statuses.count("not_yet"),
                "objectives_uncertain": statuses.count("uncertain"),
            },
        }

    def capabilities(self) -> dict[str, Any]:
        """The offline capability matrix (what works offline vs needs connectivity)."""
        return {"offline": ait.offline_capabilities()}
