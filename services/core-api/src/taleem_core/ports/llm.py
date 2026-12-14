"""AI provider abstraction — the LLM gateway port (pure-stdlib).

No product code ever calls a provider SDK directly (docs/24 §5, FR-AIT-005): all AI traffic goes
through this port. Model tiering (Haiku/Sonnet/Opus) is a routing policy on the port, not scattered
call sites.

This module ships ONLY offline, deterministic, **NON-production** implementations:

- ``StubLLMProvider`` — the original placeholder (returns a fixed stub marker).
- ``StubLLMGateway`` — a scripted, deterministic gateway for tests and the evaluation harness.

Real-provider shapes: ``ports/llm_inert.py`` refuses every call, and ``ports/llm_anthropic.py`` is
the FD-03 Claude adapter, which refuses to construct unless every FD-03 approval setting is present
(none is set in any environment). Neither stub may be used with real children.

Every call is accounted: ``LLMResponse`` carries prompt/completion token counts and a cost in
micro-units, and a ``CostMeter`` records one ``UsageRecord`` per call, attributed to the
pseudonymous learner it was made for. ``LearnerQuota`` caps calls/tokens/cost per learner per
period. The stubs report zero cost — this is the accounting *interface*, not a billing integration.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Protocol, runtime_checkable


class Tier(StrEnum):
    LIGHT = "light"  # e.g. Haiku — routine
    STANDARD = "standard"  # e.g. Sonnet — normal tutoring
    DEEP = "deep"  # e.g. Opus — hard explanations
    SAFETY = "safety"  # strongest tier; distress-adjacent turns route here regardless of cost


# Prompt templates a request may carry (``LLMRequest.template``). A real adapter's minimisation
# guard checks the prompt against the template named here and refuses any other name.
REPHRASE_TEMPLATE = "rephrase"
TUTORING_TEMPLATE = "tutoring_turn/v1"  # == ai_teacher_tutoring.TUTORING_TEMPLATE_VERSION
# The same two templates followed by one school stage's fixed strategy lines (ai_teacher_stage).
REPHRASE_STAGE_TEMPLATE = "rephrase/stage-v2"  # == REPHRASE_STAGE_TEMPLATE_VERSION
TUTORING_STAGE_TEMPLATE = "tutoring_turn/stage-v3"  # == TUTORING_STAGE_TEMPLATE_VERSION
# A FOLLOW-UP tutoring turn in a bounded conversation (AI_TEACHER_EVALUATION.md §10.5): the
# tutoring template plus fixed conversation lines and the earlier turns WE wrote (gated output).
TUTORING_CONVERSATION_TEMPLATE = "tutoring_conversation/v1"  # == ai_teacher_tutoring constant
TUTORING_CONVERSATION_STAGE_TEMPLATE = "tutoring_conversation/stage-v1"  # == ai_teacher_stage


@dataclass(frozen=True)
class LLMRequest:
    prompt: str
    tier: Tier
    grounding: tuple[str, ...] = ()  # RAG context: the only passages the model may rephrase
    max_output_tokens: int = 256
    # The learner's selected option for the current item (FD-03 "sent" list), or "". A real
    # adapter sends it only if it is one of ``selected_option_choices`` (the item's authored
    # options, used in-process to verify it is not free text; the choices themselves are not sent).
    selected_option: str = ""
    selected_option_choices: tuple[str, ...] = ()
    # Values that must never leave our infrastructure (e.g. the learner's pseudonymous ref). Used
    # in-process by a real adapter's minimisation guard to refuse a request carrying any of them;
    # never transmitted.
    never_send: tuple[str, ...] = ()
    # Which grounded template ``prompt`` is (``REPHRASE_TEMPLATE`` or ``TUTORING_TEMPLATE``).
    template: str = REPHRASE_TEMPLATE
    # A follow-up tutoring turn only: the earlier turns of this conversation, oldest first. Each is
    # OUR OWN output that the tutoring gate accepted (never learner text); a real adapter's guard
    # checks they appear in the prompt exactly, and only under a conversation template.
    prior_turns: tuple[str, ...] = ()


@dataclass(frozen=True)
class LLMResponse:
    text: str
    tier: Tier
    tokens: int  # total tokens (prompt + completion); kept for backwards compatibility
    provider: str
    grounded: bool
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_micros: int = 0  # cost in millionths of the billing currency; 0 for every stub


@runtime_checkable
class LLMGateway(Protocol):
    """The single seam every model call goes through. ``name`` identifies the adapter."""

    name: str

    def complete(self, request: LLMRequest) -> LLMResponse: ...


# Historical name for the same port (kept so existing imports keep working).
LLMProvider = LLMGateway


class ProviderUnavailableError(RuntimeError):
    """Raised by an adapter that cannot (or may not) serve a call; callers use templates.

    ``billed`` carries the accounting for a call the provider DID serve and charge for but whose
    output is unusable (a refusal, a truncated reply), so the caller can still record its cost and
    count it against the learner's quota. ``None`` when nothing was billed.
    """

    def __init__(self, message: str = "", *, billed: LLMResponse | None = None) -> None:
        super().__init__(message)
        self.billed = billed


# ---------------------------------------------------------------------------- cost accounting


@dataclass(frozen=True)
class UsageRecord:
    """One model call's accounting line. Carries no prompt or output text — counts only.

    ``learner_ref`` is the pseudonymous ``student_ref`` the call was made for (never a name, family
    code, or contact detail), so inference cost can be tracked and capped per learner. It stays in
    the ledger; it is never sent to a provider.
    """

    provider: str
    tier: Tier
    prompt_tokens: int
    completion_tokens: int
    cost_micros: int
    purpose: str = ""  # e.g. "ai_teacher.rephrase"
    learner_ref: str = ""
    recorded_at: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass(frozen=True)
class UsageSummary:
    """Aggregate usage for one learner (or all learners) over a time window."""

    calls: int = 0
    tokens: int = 0
    cost_micros: int = 0


@runtime_checkable
class CostMeter(Protocol):
    def record(self, usage: UsageRecord) -> None: ...


DAY_SECONDS = 86_400

# Why a reservation was refused (also the safety-event ``reason`` the AI Teacher logs).
LEARNER_QUOTA_EXHAUSTED = "learner_quota_exhausted"
PLATFORM_SPEND_CAP_EXHAUSTED = "platform_spend_cap_exhausted"


@dataclass(frozen=True)
class ReservationOutcome:
    """The result of ``LearnerUsageLedger.reserve``: a reservation id, or why there is none."""

    reservation_id: int | None
    denied: str = ""  # LEARNER_QUOTA_EXHAUSTED | PLATFORM_SPEND_CAP_EXHAUSTED when refused

    @property
    def granted(self) -> bool:
        return self.reservation_id is not None


@dataclass(frozen=True)
class CallEstimate:
    """What one model call is assumed to cost when it is reserved, before ``usage`` is known."""

    prompt_tokens: int
    completion_tokens: int
    cost_micros: int

    def reservation(self, *, learner_ref: str, purpose: str, recorded_at: float) -> UsageRecord:
        return UsageRecord(
            provider="reservation",
            tier=Tier.STANDARD,
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
            cost_micros=self.cost_micros,
            purpose=purpose,
            learner_ref=learner_ref,
            recorded_at=recorded_at,
        )


# FD-03 §5 worst case for one rephrase: a ~700-token prompt and a reply at the 1,024-token cap, at
# the Sonnet 5.5 list prices x 1.1 (``us`` pin) = 12,804 micro-USD, rounded up. Reserved before
# the call and reconciled to the real ``usage`` after it. A test pins it to the adapter's prices.
DEFAULT_CALL_ESTIMATE = CallEstimate(prompt_tokens=700, completion_tokens=1_024, cost_micros=12_805)


def utc_day_start(now: float) -> float:
    """Start of the UTC day containing ``now`` (the platform spend cap's window)."""
    return now - (now % DAY_SECONDS)


@runtime_checkable
class LearnerUsageLedger(CostMeter, Protocol):
    """A cost meter that can also answer "how much has this learner used in this period?".

    Before a model call the caller *reserves* an estimate (``reserve``), which counts against the
    learner's quota at once, so concurrent requests on any number of instances see it. After the
    call it either *settles* the reservation with the real usage or *releases* it (nothing was
    billed). A reservation that is never settled nor released (a crash mid-call) keeps counting at
    its estimate: it over-counts, never under-counts. Aggregates include open reservations.
    """

    def usage_for(
        self, learner_ref: str, *, since: float = 0.0, until: float | None = None
    ) -> UsageSummary: ...

    def by_learner(
        self, *, since: float = 0.0, until: float | None = None
    ) -> dict[str, UsageSummary]: ...

    def platform_usage(self, *, since: float = 0.0, until: float | None = None) -> UsageSummary:
        """Usage across every learner (and unattributed calls) in ``[since, until)``."""
        ...

    def purge_older_than(self, cutoff: float) -> int:
        """Delete records with ``recorded_at < cutoff``; returns how many (retention hook)."""
        ...

    def reserve(
        self,
        estimate: UsageRecord,
        *,
        quota: LearnerQuota | None,
        platform_daily_cost_cap_micros: int | None,
    ) -> ReservationOutcome:
        """Atomically check the learner's quota and the platform's daily spend cap, then reserve.

        ``estimate`` carries the learner ref, the time (``recorded_at``) and the estimated tokens
        and cost of the call. The check is "not yet exhausted" (``LearnerQuota.exhausted``, and the
        platform's UTC-day cost below the cap) over settled usage *plus open reservations*; it and
        the reservation happen under one lock, so N concurrent callers cannot all pass on the same
        remaining budget.
        """
        ...

    def settle(self, reservation_id: int, actual: UsageRecord) -> None:
        """Replace a reservation's estimate with the call's real usage."""
        ...

    def release(self, reservation_id: int) -> None:
        """Drop an unsettled reservation (the call was not made or not billed). Idempotent."""
        ...


@dataclass
class InMemoryCostLedger:
    """Process-local ledger (dev/test only).

    Production uses the durable, shared ``SqlLearnerUsageLedger``
    (``learning.ai_usage_ledger``, migrations 0007 and 0023) so quotas hold across instances and
    restarts. Here a process lock makes ``reserve`` atomic across threads. ``records`` holds settled
    usage only; open reservations are kept apart but count in every aggregate.
    """

    records: list[UsageRecord] = field(default_factory=list)
    _reserved: dict[int, UsageRecord] = field(default_factory=dict, repr=False, compare=False)
    _next_id: int = field(default=1, repr=False, compare=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False, compare=False)

    def record(self, usage: UsageRecord) -> None:
        with self._lock:
            self.records.append(usage)

    def _all(self) -> list[UsageRecord]:
        with self._lock:
            return [*self.records, *self._reserved.values()]

    def reserve(
        self,
        estimate: UsageRecord,
        *,
        quota: LearnerQuota | None,
        platform_daily_cost_cap_micros: int | None,
    ) -> ReservationOutcome:
        now = estimate.recorded_at
        with self._lock:
            if quota is not None:
                used = self.usage_for(estimate.learner_ref, since=quota.period_start(now))
                if quota.exhausted(used):
                    return ReservationOutcome(None, LEARNER_QUOTA_EXHAUSTED)
            if platform_daily_cost_cap_micros is not None:
                spent = self.platform_usage(since=utc_day_start(now)).cost_micros
                if spent >= platform_daily_cost_cap_micros:
                    return ReservationOutcome(None, PLATFORM_SPEND_CAP_EXHAUSTED)
            reservation_id = self._next_id
            self._next_id += 1
            self._reserved[reservation_id] = estimate
            return ReservationOutcome(reservation_id)

    def settle(self, reservation_id: int, actual: UsageRecord) -> None:
        with self._lock:
            held = self._reserved.pop(reservation_id, None)
            # Keep the reservation's ref and time, so the usage lands in the window it was
            # checked against.
            if held is not None:
                actual = replace(actual, learner_ref=held.learner_ref, recorded_at=held.recorded_at)
            self.records.append(actual)

    def release(self, reservation_id: int) -> None:
        with self._lock:
            self._reserved.pop(reservation_id, None)

    @property
    def calls(self) -> int:
        return len(self.records)

    @property
    def total_tokens(self) -> int:
        return sum(r.total_tokens for r in self.records)

    @property
    def total_cost_micros(self) -> int:
        return sum(r.cost_micros for r in self.records)

    def usage_for(
        self, learner_ref: str, *, since: float = 0.0, until: float | None = None
    ) -> UsageSummary:
        """Aggregate one learner's usage in ``[since, until)`` (``until=None`` means open-ended)."""
        return _summarise(
            r
            for r in self._all()
            if r.learner_ref == learner_ref
            and r.recorded_at >= since
            and (until is None or r.recorded_at < until)
        )

    def by_learner(
        self, *, since: float = 0.0, until: float | None = None
    ) -> dict[str, UsageSummary]:
        """Per-learner aggregates for a period (an operator cost view)."""
        refs = sorted({r.learner_ref for r in self._all()})
        return {ref: self.usage_for(ref, since=since, until=until) for ref in refs}

    def platform_usage(self, *, since: float = 0.0, until: float | None = None) -> UsageSummary:
        return _summarise(
            r
            for r in self._all()
            if r.recorded_at >= since and (until is None or r.recorded_at < until)
        )

    def purge_older_than(self, cutoff: float) -> int:
        with self._lock:
            kept = [r for r in self.records if r.recorded_at >= cutoff]
            removed = len(self.records) - len(kept)
            self.records = kept
        return removed


def _summarise(rows: Iterable[UsageRecord]) -> UsageSummary:
    calls = tokens = cost = 0
    for r in rows:
        calls += 1
        tokens += r.total_tokens
        cost += r.cost_micros
    return UsageSummary(calls=calls, tokens=tokens, cost_micros=cost)


@dataclass(frozen=True)
class LearnerQuota:
    """Per-learner inference budget for one period. ``0`` for a limit means "no calls allowed".

    Periods are fixed windows aligned to the epoch (``period_seconds=86400`` => UTC days), so every
    instance computes the same window. Exhaustion is not an error: the caller serves the templated,
    authored response instead.
    """

    max_calls: int
    max_tokens: int
    max_cost_micros: int | None = None  # None until FD-07 sets a real cost envelope
    period_seconds: int = 86_400

    def period_start(self, now: float) -> float:
        return now - (now % self.period_seconds)

    def exhausted(self, used: UsageSummary) -> bool:
        if used.calls >= self.max_calls or used.tokens >= self.max_tokens:
            return True
        return self.max_cost_micros is not None and used.cost_micros >= self.max_cost_micros


def usage_of(
    response: LLMResponse, purpose: str = "", *, learner_ref: str = "", recorded_at: float = 0.0
) -> UsageRecord:
    return UsageRecord(
        provider=response.provider,
        tier=response.tier,
        prompt_tokens=response.prompt_tokens,
        completion_tokens=response.completion_tokens,
        cost_micros=response.cost_micros,
        purpose=purpose,
        learner_ref=learner_ref,
        recorded_at=recorded_at,
    )


def _count_tokens(text: str) -> int:
    """Whitespace token count — a deterministic stand-in, not a real tokenizer."""
    return len(text.split())


# ---------------------------------------------------------------------------- stubs


class StubLLMProvider:
    """Deterministic, offline stub. Never contacts a network. NOT for production/children."""

    name = "stub"

    def complete(self, request: LLMRequest) -> LLMResponse:
        # Governance guard: refuse to pretend to answer a child; return an explicit stub marker.
        text = f"[stub:{request.tier.value}] grounded-answer-placeholder"
        return LLMResponse(
            text=text,
            tier=request.tier,
            tokens=len(request.prompt.split()),
            provider=self.name,
            grounded=bool(request.grounding),
        )


def echo_grounding(request: LLMRequest) -> str:
    """Default stub behaviour: "rephrase" by returning the grounding passages verbatim."""
    return " ".join(request.grounding)


class StubLLMGateway:
    """Scripted, deterministic gateway for tests and the evaluation harness. Zero cost, no network.

    ``responder`` maps a request to the text the "model" returns, so a test can script adversarial
    output (an invented number, a leaked answer, a URL...) and prove the safety gate refuses it.
    Every request is kept in ``requests`` so tests can assert exactly what was (not) sent.
    """

    name = "stub-gateway"

    def __init__(self, responder: Callable[[LLMRequest], str] | None = None) -> None:
        self._responder = responder or echo_grounding
        self.requests: list[LLMRequest] = []

    @property
    def calls(self) -> int:
        return len(self.requests)

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        text = self._responder(request)
        prompt_tokens = _count_tokens(request.prompt)
        completion_tokens = _count_tokens(text)
        return LLMResponse(
            text=text,
            tier=request.tier,
            tokens=prompt_tokens + completion_tokens,
            provider=self.name,
            grounded=bool(request.grounding),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_micros=0,  # a stub costs nothing — and must never be mistaken for a real bill
        )


def route_tier(*, distress_adjacent: bool, difficulty: str) -> Tier:
    """Tier routing policy (docs/24 §5 + audit AR-H-16): safety never yields to cost.

    Any distress-adjacent turn routes to the strongest tier regardless of cost.
    """
    if distress_adjacent:
        return Tier.SAFETY
    return {
        "easy": Tier.LIGHT,
        "normal": Tier.STANDARD,
        "hard": Tier.DEEP,
    }.get(difficulty, Tier.STANDARD)
