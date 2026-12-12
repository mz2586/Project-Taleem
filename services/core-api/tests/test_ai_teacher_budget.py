"""AI Teacher generative budget (FD-03 §9.6): atomic per-learner reservation + platform spend cap.

- Every generative call is admitted by ``GenerativeTier.admit``, which reserves the call's estimated
  cost in the shared ledger *before* the call, then settles it to the real usage (or releases it
  when nothing was billed). Concurrent requests therefore cannot overshoot a learner's quota.
- A platform-wide daily spend cap (``TALEEM_AI_PLATFORM_DAILY_COST_MICROS``) is checked in the same
  reservation; exhausted or unreadable => the authored response, a text-free safety event and a
  bounded metric. Production refuses to boot with a real provider and no cap (adapter tests).
- ``/metrics`` exports the day's platform spend and the cap for the 80% alert.
"""

from __future__ import annotations

import threading
import time
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taleem_core.contexts.learning.application.ai_teacher_service import (
    USAGE_LEDGER_UNREADABLE,
    CallReservation,
    GenerativeTier,
    SafetyEvent,
)
from taleem_core.contexts.learning.domain.ai_teacher_gate import GENERATIVE_FLAG
from taleem_core.contexts.learning.domain.curriculum_view import LessonView
from taleem_core.main import create_app
from taleem_core.platform import metrics as metrics_module
from taleem_core.platform.config import Settings
from taleem_core.platform.feature_flags import StaticFlagProvider
from taleem_core.platform.metrics import Registry, registry
from taleem_core.ports import llm_anthropic as la
from taleem_core.ports.llm import (
    DEFAULT_CALL_ESTIMATE,
    LEARNER_QUOTA_EXHAUSTED,
    PLATFORM_SPEND_CAP_EXHAUSTED,
    CallEstimate,
    InMemoryCostLedger,
    LearnerQuota,
    LLMRequest,
    LLMResponse,
    ProviderUnavailableError,
    StubLLMGateway,
    Tier,
    UsageRecord,
    UsageSummary,
)
from taleem_core.tools.ai_teacher_eval import published_fractions_lesson
from taleem_core.vertical_slice.fractions_lesson import OBJECTIVE_CODE
from tests.test_ai_teacher_generative import _dump, _service, _Spy

_STUDENT = "budget-stu"
_NOW = 1000.0  # the service clock in ``_service``


@pytest.fixture(scope="module")
def lesson() -> LessonView:
    return published_fractions_lesson()


@pytest.fixture(autouse=True)
def _fresh_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(metrics_module, "_REGISTRY", Registry())


def _tier(
    gateway: Any,
    ledger: InMemoryCostLedger,
    events: list[SafetyEvent] | None = None,
    *,
    quota: LearnerQuota | None = None,
    platform_cap: int | None = None,
) -> GenerativeTier:
    return GenerativeTier(
        gateway,
        StaticFlagProvider({GENERATIVE_FLAG}),
        _Spy(True),
        _Spy(False),
        cost_meter=ledger,
        safety_events=events.append if events is not None else None,
        quota=quota,
        platform_daily_cost_micros=platform_cap,
        call_estimate=CallEstimate(prompt_tokens=10, completion_tokens=10, cost_micros=50),
    )


class _Priced(StubLLMGateway):
    """A stub that bills a fixed cost per call (the stub itself is free)."""

    def __init__(self, cost: int, delay: float = 0.0) -> None:
        super().__init__()
        self.cost, self.delay = cost, delay
        self._lock = threading.Lock()

    def complete(self, request: LLMRequest) -> LLMResponse:
        if self.delay:
            time.sleep(self.delay)  # hold the call in flight while other requests arrive
        with self._lock:
            response = super().complete(request)
        return replace(response, cost_micros=self.cost)


# ---------------------------------------------------------------- platform spend cap


def test_platform_cap_exhausted_serves_authored_content_and_logs_a_text_free_event(
    lesson: LessonView,
) -> None:
    ledger = InMemoryCostLedger()
    # Another learner already spent today's platform budget.
    ledger.record(UsageRecord("anthropic", Tier.LIGHT, 1, 1, 1_000, "x", "someone-else", _NOW))
    events: list[SafetyEvent] = []
    gateway = StubLLMGateway()
    svc = _service(lesson, _tier(gateway, ledger, events, platform_cap=1_000))
    templated = _dump(_service(lesson).explain(_STUDENT, OBJECTIVE_CODE, locale="en"))
    assert _dump(svc.explain(_STUDENT, OBJECTIVE_CODE, locale="en")) == templated
    assert gateway.calls == 0
    event = events[-1]
    assert (event.decision, event.reason) == ("skipped", PLATFORM_SPEND_CAP_EXHAUSTED)
    assert event.output_chars == 0 and event.output_sha256 == ""  # nothing generated, no text
    assert (
        registry().counter_value(
            "taleem_ai_teacher_budget_refusals_total", reason=PLATFORM_SPEND_CAP_EXHAUSTED
        )
        == 1
    )


def test_platform_cap_counts_every_learner_until_the_utc_day_rolls_over(
    lesson: LessonView,
) -> None:
    ledger = InMemoryCostLedger()
    gateway = _Priced(cost=600)
    svc = _service(lesson, _tier(gateway, ledger, platform_cap=1_000))
    assert "generation" in (svc.explain("learner-1", OBJECTIVE_CODE, locale="en") or {})
    assert "generation" in (svc.explain("learner-2", OBJECTIVE_CODE, locale="en") or {})
    # 1,200 µ$ spent today across two learners: a third learner gets the authored engine.
    assert "generation" not in (svc.explain("learner-3", OBJECTIVE_CODE, locale="en") or {})
    assert gateway.calls == 2
    assert ledger.platform_usage(since=0).cost_micros == 1_200


def test_an_unreadable_ledger_fails_closed_with_its_own_reason(lesson: LessonView) -> None:
    class _Broken(InMemoryCostLedger):
        def platform_usage(self, *_: Any, **__: Any) -> UsageSummary:
            raise RuntimeError("ledger down")

    events: list[SafetyEvent] = []
    gateway = StubLLMGateway()
    svc = _service(lesson, _tier(gateway, _Broken(), events, platform_cap=10_000))
    assert "generation" not in (svc.explain(_STUDENT, OBJECTIVE_CODE, locale="en") or {})
    assert gateway.calls == 0 and events[-1].reason == USAGE_LEDGER_UNREADABLE


# ---------------------------------------------------------------- reservations


def test_concurrent_requests_cannot_overshoot_the_learner_quota(lesson: LessonView) -> None:
    # Eight requests for one learner arrive together while each call takes 50 ms. Checked before
    # the call and recorded after it (the old path), all eight passed; reserved, exactly two do.
    ledger = InMemoryCostLedger()
    gateway = _Priced(cost=5, delay=0.05)
    svc = _service(lesson, _tier(gateway, ledger, quota=LearnerQuota(2, 1_000_000)))
    start = threading.Barrier(8)
    results: list[dict[str, Any]] = []
    lock = threading.Lock()

    def request() -> None:
        start.wait()
        result = svc.explain(_STUDENT, OBJECTIVE_CODE, locale="en") or {}
        with lock:
            results.append(result)

    threads = [threading.Thread(target=request) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert len(results) == 8
    assert sum("generation" in r for r in results) == 2
    assert gateway.calls == 2
    assert ledger.usage_for(_STUDENT) == UsageSummary(
        calls=2, tokens=ledger.total_tokens, cost_micros=10
    )


def test_a_reservation_settles_to_the_real_usage(lesson: LessonView) -> None:
    ledger = InMemoryCostLedger()
    svc = _service(lesson, _tier(_Priced(cost=7), ledger, quota=LearnerQuota(5, 1_000_000)))
    assert "generation" in (svc.explain(_STUDENT, OBJECTIVE_CODE, locale="en") or {})
    # The 50 µ$ estimate was replaced by the 7 µ$ actually billed; no reservation is left open.
    assert ledger.usage_for(_STUDENT).cost_micros == 7 and ledger.calls == 1
    assert ledger.records[0].provider == "stub-gateway"


def test_an_unbilled_failure_releases_the_reservation(lesson: LessonView) -> None:
    class _Down(StubLLMGateway):
        def complete(self, request: LLMRequest) -> LLMResponse:
            raise ProviderUnavailableError("down")  # nothing billed

    ledger = InMemoryCostLedger()
    svc = _service(lesson, _tier(_Down(), ledger, quota=LearnerQuota(1, 1_000_000)))
    for _ in range(3):  # the quota of one call is never consumed by calls that were not billed
        result = svc.explain(_STUDENT, OBJECTIVE_CODE, locale="en") or {}
        assert result["generation"]["status"] == "unavailable"
    assert ledger.usage_for(_STUDENT) == UsageSummary(0, 0, 0)


def test_a_billed_failure_settles_and_counts(lesson: LessonView) -> None:
    billed = LLMResponse("", Tier.LIGHT, 30, "anthropic", True, 20, 10, 99)

    class _Refuses(StubLLMGateway):
        def complete(self, request: LLMRequest) -> LLMResponse:
            raise ProviderUnavailableError("refusal", billed=billed)

    ledger = InMemoryCostLedger()
    svc = _service(lesson, _tier(_Refuses(), ledger, quota=LearnerQuota(1, 1_000_000)))
    assert svc.explain(_STUDENT, OBJECTIVE_CODE, locale="en")["generation"]["status"] == (  # type: ignore[index]
        "unavailable"
    )
    assert ledger.usage_for(_STUDENT) == UsageSummary(1, 30, 99)
    assert "generation" not in (svc.explain(_STUDENT, OBJECTIVE_CODE, locale="en") or {})


def test_admit_is_the_hook_a_second_generative_method_reuses() -> None:
    ledger = InMemoryCostLedger()
    tier = _tier(StubLLMGateway(), ledger, quota=LearnerQuota(1, 1_000_000))
    held = tier.admit(_STUDENT, _NOW, purpose="ai_teacher.tutoring_turn")
    assert isinstance(held, CallReservation)
    assert tier.admit(_STUDENT, _NOW) == LEARNER_QUOTA_EXHAUSTED  # the open reservation counts
    held.close()  # not called after all: released
    again = tier.admit(_STUDENT, _NOW)
    assert isinstance(again, CallReservation)
    again.record(UsageRecord("p", Tier.LIGHT, 1, 1, 3, "ai_teacher.tutoring_turn"))
    again.close()  # settled: close() is a no-op
    assert ledger.usage_for(_STUDENT) == UsageSummary(1, 2, 3)
    # With no quota and no platform cap there is nothing to reserve: usage is simply recorded.
    free = _tier(StubLLMGateway(), InMemoryCostLedger()).admit(_STUDENT, _NOW)
    assert isinstance(free, CallReservation) and free.reservation_id is None


def test_the_default_estimate_covers_a_worst_case_call_at_the_adapter_prices() -> None:
    worst = la.cost_micros(
        la.EXPLANATION_MODEL,
        input_tokens=DEFAULT_CALL_ESTIMATE.prompt_tokens,
        output_tokens=la.MAX_OUTPUT_TOKENS,
        cache_write_tokens=0,
        cache_read_tokens=0,
        inference_geo="us",
    )
    assert DEFAULT_CALL_ESTIMATE.completion_tokens == la.MAX_OUTPUT_TOKENS
    assert DEFAULT_CALL_ESTIMATE.cost_micros >= worst


# ---------------------------------------------------------------- app wiring + metrics


def test_the_platform_cap_setting_reaches_the_tier_and_the_metrics() -> None:
    app = create_app(
        Settings(database_url="", ai_provider="stub", ai_platform_daily_cost_micros=5_000_000)
    )
    assert app.state.ai_generative.platform_daily_cost_micros == 5_000_000
    app.state.ai_cost_ledger.record(
        UsageRecord("stub", Tier.LIGHT, 1, 1, 4_200_000, "x", "s", time.time())
    )
    text = TestClient(app).get("/metrics").text
    assert "taleem_ai_platform_daily_cost_micros 4200000.0" in text
    assert "taleem_ai_platform_daily_cost_cap_micros 5000000.0" in text


def test_without_a_cap_only_the_spend_gauge_is_exported() -> None:
    app = create_app(Settings(database_url=""))
    text = TestClient(app).get("/metrics").text
    assert "taleem_ai_platform_daily_cost_micros 0.0" in text
    assert "taleem_ai_platform_daily_cost_cap_micros" not in text
