"""Hard spend caps for synthetic real-model evaluation, and the evaluation/production split."""

from __future__ import annotations

import contextlib
import datetime as dt
import threading
from pathlib import Path

import pytest

from taleem_core.ports.llm import LLMRequest, LLMResponse, ProviderUnavailableError, Tier
from taleem_core.ports.llm_anthropic import (
    SYNTHETIC_EVALUATION_PURPOSE,
    MinimisationViolationError,
    anthropic_config_problems,
)
from taleem_core.tools import ai_eval_budget as b


class _Clock:
    def __init__(self) -> None:
        self.now = dt.datetime(2026, 12, 12, 9, 0, tzinfo=dt.UTC)

    def __call__(self) -> dt.datetime:
        return self.now


def _ledger(tmp_path: Path, total: int = 1000, daily: int = 600, clock: _Clock | None = None):
    return b.FileSpendLedger(
        tmp_path / "ledger.json",
        total_cap_micros=total,
        daily_cap_micros=daily,
        clock=clock or _Clock(),
    )


def test_reserve_settle_and_summary(tmp_path: Path) -> None:
    led = _ledger(tmp_path)
    rid = led.reserve(300)
    assert led.summary().pending_micros == 300
    led.settle(rid, 120)
    s = led.summary()
    assert (s.spent_micros, s.pending_micros, s.today_micros, s.calls) == (120, 0, 120, 1)
    assert s.remaining_micros == 880


def test_daily_cap_refuses_then_resets_next_utc_day(tmp_path: Path) -> None:
    clock = _Clock()
    led = _ledger(tmp_path, clock=clock)
    led.settle(led.reserve(500), 500)
    with pytest.raises(b.BudgetExhaustedError, match="budget_daily"):
        led.reserve(200)
    clock.now += dt.timedelta(days=1)
    led.reserve(200)  # a new day


def test_total_cap_refuses_across_days(tmp_path: Path) -> None:
    clock = _Clock()
    led = _ledger(tmp_path, clock=clock)
    led.settle(led.reserve(550), 550)
    clock.now += dt.timedelta(days=1)
    led.settle(led.reserve(400), 400)
    with pytest.raises(b.BudgetExhaustedError, match="budget_total"):
        led.reserve(100)


def test_unsettled_reservation_counts_at_worst_case_and_release_drops_it(tmp_path: Path) -> None:
    led = _ledger(tmp_path)
    rid = led.reserve(590)
    with pytest.raises(b.BudgetExhaustedError):
        led.reserve(20)
    led.release(rid)
    led.release(rid)  # idempotent
    led.reserve(20)


def test_ledger_persists_and_survives_a_new_instance(tmp_path: Path) -> None:
    led = _ledger(tmp_path)
    led.settle(led.reserve(250), 250)
    again = _ledger(tmp_path)
    assert again.summary().spent_micros == 250


def test_concurrent_reservations_never_exceed_the_cap(tmp_path: Path) -> None:
    led = _ledger(tmp_path, total=1000, daily=1000)
    granted: list[str] = []

    def worker() -> None:
        for _ in range(10):
            with contextlib.suppress(b.BudgetExhaustedError):
                granted.append(led.reserve(50))

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(granted) == 20 and led.summary().committed_micros == 1000


# ------------------------------------------------------------------------------- gateway


class _Fake:
    name = "fake"

    def __init__(self, outcome: object) -> None:
        self.outcome = outcome
        self.calls = 0

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        assert isinstance(self.outcome, LLMResponse)
        return self.outcome


def _resp(cost: int) -> LLMResponse:
    return LLMResponse("ok", Tier.STANDARD, 10, "fake", True, cost_micros=cost)


_REQ = LLMRequest(prompt="Rephrase: Each part is one quarter.", tier=Tier.STANDARD)


def test_worst_case_bounds_a_typical_call() -> None:
    worst = b.worst_case_cost_micros(_REQ)
    # ~1024 output tokens at $10/M x 1.1 (~11.3k), plus every input byte as a cache write: since
    # §10.1 the system prompt states the gate's rules (~5.8 KB, so ~16k of the bound). The bound
    # is derived from the prompt; the caps themselves are unchanged.
    assert 10_000 < worst < 35_000


def test_budgeted_gateway_settles_the_real_cost(tmp_path: Path) -> None:
    led = _ledger(tmp_path, total=10**6, daily=10**6)
    gw = b.BudgetedGateway(_Fake(_resp(1234)), led)
    assert gw.complete(_REQ).text == "ok"
    s = led.summary()
    assert (s.spent_micros, s.pending_micros, gw.calls) == (1234, 0, 1)


def test_exhausted_budget_sends_nothing(tmp_path: Path) -> None:
    fake = _Fake(_resp(1))
    gw = b.BudgetedGateway(fake, _ledger(tmp_path, total=100, daily=100))
    with pytest.raises(b.BudgetExhaustedError):
        gw.complete(_REQ)
    assert fake.calls == 0
    assert isinstance(b.BudgetExhaustedError("x"), ProviderUnavailableError)


def test_billed_failure_settles_and_unbilled_failure_stays_pending(tmp_path: Path) -> None:
    led = _ledger(tmp_path, total=10**6, daily=10**6)
    billed = ProviderUnavailableError("refusal", billed=_resp(777))
    with pytest.raises(ProviderUnavailableError):
        b.BudgetedGateway(_Fake(billed), led).complete(_REQ)
    assert led.summary().spent_micros == 777
    with pytest.raises(ProviderUnavailableError):
        b.BudgetedGateway(_Fake(ProviderUnavailableError("timeout")), led).complete(_REQ)
    assert led.summary().pending_micros == b.worst_case_cost_micros(_REQ)


def test_minimisation_refusal_releases_the_reservation(tmp_path: Path) -> None:
    led = _ledger(tmp_path, total=10**6, daily=10**6)
    with pytest.raises(MinimisationViolationError):
        b.BudgetedGateway(_Fake(MinimisationViolationError("x")), led).complete(_REQ)
    assert led.summary().committed_micros == 0


def test_key_comes_from_env_first() -> None:
    assert b.load_api_key({"TALEEM_AI_ANTHROPIC_API_KEY": " sk-test "}) == "sk-test"


# --------------------------------------------------------------------- purpose split


_BASE = {"provider": "anthropic", "api_key": "sk-x", "inference_geo": "us"}


def test_synthetic_evaluation_needs_an_eval_ref_but_no_zdr() -> None:
    ok = anthropic_config_problems(
        **_BASE,
        zdr_confirmed="",
        fd03_approval_ref="EVAL-SYNTH-2026-12-12",
        purpose=SYNTHETIC_EVALUATION_PURPOSE,
    )
    assert ok == []
    bad = anthropic_config_problems(
        **_BASE, zdr_confirmed="true", fd03_approval_ref="FD03-1", purpose="synthetic_evaluation"
    )
    assert any("EVAL-SYNTH-" in p for p in bad)


def test_an_evaluation_approval_never_satisfies_production() -> None:
    problems = anthropic_config_problems(
        **_BASE, zdr_confirmed="true", fd03_approval_ref="EVAL-SYNTH-2026-12-12"
    )
    assert any("not FD-03 approval" in p for p in problems)
    assert (
        anthropic_config_problems(**_BASE, zdr_confirmed="true", fd03_approval_ref="FD03-1") == []
    )


def test_unknown_purpose_is_refused() -> None:
    assert anthropic_config_problems(
        **_BASE, zdr_confirmed="true", fd03_approval_ref="FD03-1", purpose="prod"
    )


_GOOD_KEY = "sk-ant-api03-" + "x" * 90  # synthetic shape only; never a real key


def test_key_shape_problem_never_echoes_the_key() -> None:
    assert b.key_shape_problem(_GOOD_KEY) is None
    assert b.key_shape_problem("sk-ant-usr-" + "y" * 90) is None  # user-scoped Console key
    short = b.key_shape_problem("abc123")
    assert short is not None and "abc123" not in short and "length 6" in short
    trunc = b.key_shape_problem("sk-ant-api03-short")
    assert trunc is not None and "too short" in trunc


def test_bad_key_refused_before_any_call_or_reservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    led = _ledger(tmp_path)
    monkeypatch.setenv("TALEEM_AI_ANTHROPIC_API_KEY", "abc123")
    called: list[str] = []
    gw = b.evaluation_gateway(ledger=led, preflight=lambda k, m: called.append(k) or None)
    assert gw is None and called == []  # shape check refuses before the network preflight
    assert led.summary().calls == 0 and led.summary().pending_micros == 0
    assert "abc123" not in capsys.readouterr().err


def test_preflight_failure_refuses_and_reserves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    led = _ledger(tmp_path)
    monkeypatch.setenv("TALEEM_AI_ANTHROPIC_API_KEY", _GOOD_KEY)
    gw = b.evaluation_gateway(ledger=led, preflight=lambda k, m: "the API key was rejected (401)")
    assert gw is None
    err = capsys.readouterr().err
    assert "401" in err and _GOOD_KEY not in err
    assert led.summary().pending_micros == 0


def test_preflight_pass_builds_the_budgeted_gateway(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    led = _ledger(tmp_path)
    monkeypatch.setenv("TALEEM_AI_ANTHROPIC_API_KEY", _GOOD_KEY)
    seen: list[tuple[str, ...]] = []
    gw = b.evaluation_gateway(ledger=led, preflight=lambda k, m: seen.append(m) or None)
    assert isinstance(gw, b.BudgetedGateway)
    assert seen and all(model.startswith("claude-") for model in seen[0])
