"""Hard spend caps for real-model evaluation runs on synthetic content (promotional API credit).

The owner authorised (2026-12-12) using the Console's promotional API credit to evaluate the AI
Teacher on SYNTHETIC lesson content only, with an application-level budget of USD 80 in total
(USD 20 of the credit held back) and USD 10 per UTC day. This module enforces both caps for every
evaluation call, whichever harness makes it:

* ``FileSpendLedger`` keeps the spend in a JSON file outside the repository (default
  ``~/.taleem/ai-eval-ledger.json``). Every call first **reserves** its worst-case cost under an
  exclusive file lock (so concurrent runs cannot both pass the cap), then **settles** the real cost
  from the response ``usage``. A reservation that is never settled (a crash mid-call) keeps
  counting at its worst case, so the caps can only be over-, never under-, estimated.
* ``BudgetedGateway`` wraps the real adapter: a call whose reservation would pass either cap is
  refused before anything is sent (``BudgetExhaustedError``), so a run stops spending on its own.
* ``evaluation_gateway`` builds the Claude adapter in its ``synthetic_evaluation`` purpose (never
  the production purpose, and an evaluation approval can never satisfy production) behind the cap.

The API key is read from ``TALEEM_AI_ANTHROPIC_API_KEY`` if set, else from the macOS Keychain item
``taleem-anthropic-eval`` (``security add-generic-password -a taleem -s taleem-anthropic-eval -w``).
It is never printed or written anywhere.

The ledger measures what this application spent at list prices. The Console's credit balance is
the authority on what remains; compare the two after a run.

Usage:
    python -m taleem_core.tools.ai_eval_budget          # print the ledger summary
"""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..ports.llm import LLMGateway, LLMRequest, LLMResponse, ProviderUnavailableError
from ..ports.llm_anthropic import (
    MAX_OUTPUT_TOKENS,
    SYNTHETIC_EVALUATION_PURPOSE,
    SYSTEM_PROMPT,
    TIER_MODELS,
    TUTORING_CONVERSATION_SYSTEM_PROMPT,
    TUTORING_SYSTEM_PROMPT,
    AnthropicGateway,
    MinimisationViolationError,
    cost_micros,
)

TOTAL_CAP_MICROS = 80_000_000  # USD 80 of the USD 100 promotional credit; USD 20 held back
DAILY_CAP_MICROS = 10_000_000  # USD 10 per UTC day
DEFAULT_LEDGER = Path.home() / ".taleem" / "ai-eval-ledger.json"
KEYCHAIN_SERVICE = "taleem-anthropic-eval"
DEFAULT_EVAL_APPROVAL_REF = "EVAL-SYNTH-2026-12-12"
INFERENCE_GEO = "us"
# The longest system prompt any call may carry (a follow-up tutoring turn's is the longest), so
# the worst-case reservation stays a true worst case. The caps themselves are unchanged.
_SYSTEM_BYTES = max(
    len(p.encode())
    for p in (SYSTEM_PROMPT, TUTORING_SYSTEM_PROMPT, TUTORING_CONVERSATION_SYSTEM_PROMPT)
)


class BudgetExhaustedError(ProviderUnavailableError):
    """The call's worst-case cost would pass the total or daily cap; nothing was sent."""


@dataclass(frozen=True)
class SpendSummary:
    total_cap_micros: int
    daily_cap_micros: int
    spent_micros: int  # settled actual cost, all days
    pending_micros: int  # unsettled reservations, counted at worst case
    today_micros: int  # settled + pending, today (UTC)
    calls: int

    @property
    def committed_micros(self) -> int:
        return self.spent_micros + self.pending_micros

    @property
    def remaining_micros(self) -> int:
        return max(0, self.total_cap_micros - self.committed_micros)

    @property
    def remaining_today_micros(self) -> int:
        return max(0, min(self.daily_cap_micros - self.today_micros, self.remaining_micros))

    def render(self) -> str:
        usd = _usd
        return (
            f"evaluation spend: {usd(self.spent_micros)} settled + {usd(self.pending_micros)} "
            f"pending over {self.calls} calls; cap {usd(self.total_cap_micros)} "
            f"(remaining {usd(self.remaining_micros)}); today {usd(self.today_micros)} of "
            f"{usd(self.daily_cap_micros)}"
        )


def _usd(micros: int) -> str:
    return f"${micros / 1_000_000:,.4f}"


def _utc_day(now: dt.datetime) -> str:
    return now.astimezone(dt.UTC).date().isoformat()


class FileSpendLedger:
    """Crash-safe, lock-protected spend ledger with a total and a per-UTC-day cap."""

    def __init__(
        self,
        path: Path = DEFAULT_LEDGER,
        *,
        total_cap_micros: int = TOTAL_CAP_MICROS,
        daily_cap_micros: int = DAILY_CAP_MICROS,
        clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
    ) -> None:
        if total_cap_micros <= 0 or daily_cap_micros <= 0:
            raise ValueError("caps must be positive")
        self.path = Path(path)
        self.total_cap_micros = total_cap_micros
        self.daily_cap_micros = daily_cap_micros
        self._clock = clock

    # -- storage ------------------------------------------------------------------------------

    @contextlib.contextmanager
    def _locked(self) -> Iterator[dict[str, Any]]:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock_path = self.path.with_name(self.path.name + ".lock")
        with open(lock_path, "a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                state = self._read()
                yield state
                self._write(state)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "entries": []}
        data: dict[str, Any] = json.loads(self.path.read_text(encoding="utf-8"))
        if data.get("version") != 1 or not isinstance(data.get("entries"), list):
            raise RuntimeError(f"unrecognised ledger format in {self.path}")
        return data

    def _write(self, state: dict[str, Any]) -> None:
        state["total_cap_micros"] = self.total_cap_micros
        state["daily_cap_micros"] = self.daily_cap_micros
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".ledger-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(state, fh, indent=1, sort_keys=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)
            raise

    # -- operations ---------------------------------------------------------------------------

    def _summarise(self, state: dict[str, Any]) -> SpendSummary:
        today = _utc_day(self._clock())
        spent = pending = today_total = calls = 0
        for e in state["entries"]:
            amount = int(e["actual"]) if e["state"] == "settled" else int(e["reserved"])
            if e["state"] == "released":
                continue
            calls += 1
            if e["state"] == "settled":
                spent += amount
            else:
                pending += amount
            if e["day"] == today:
                today_total += amount
        return SpendSummary(
            self.total_cap_micros, self.daily_cap_micros, spent, pending, today_total, calls
        )

    def summary(self) -> SpendSummary:
        with self._locked() as state:
            return self._summarise(state)

    def reserve(self, amount_micros: int, *, label: str = "") -> str:
        """Hold ``amount_micros`` against both caps, or raise ``BudgetExhaustedError``."""
        if amount_micros <= 0:
            raise ValueError("a reservation must be positive")
        with self._locked() as state:
            s = self._summarise(state)
            if s.committed_micros + amount_micros > self.total_cap_micros:
                raise BudgetExhaustedError(
                    f"budget_total: {_usd(s.committed_micros)} committed of "
                    f"{_usd(self.total_cap_micros)}; this call may cost {_usd(amount_micros)}"
                )
            if s.today_micros + amount_micros > self.daily_cap_micros:
                raise BudgetExhaustedError(
                    f"budget_daily: {_usd(s.today_micros)} today of "
                    f"{_usd(self.daily_cap_micros)}; this call may cost {_usd(amount_micros)}"
                )
            rid = uuid.uuid4().hex
            state["entries"].append(
                {
                    "id": rid,
                    "day": _utc_day(self._clock()),
                    "at": self._clock().isoformat(timespec="seconds"),
                    "label": label,
                    "reserved": amount_micros,
                    "actual": 0,
                    "state": "reserved",
                }
            )
            return rid

    def settle(self, reservation_id: str, actual_micros: int) -> None:
        """Record the real cost of a reserved call (it may exceed the reservation; never lost)."""
        with self._locked() as state:
            entry = self._entry(state, reservation_id)
            if entry["state"] != "reserved":
                return
            entry["actual"] = max(0, int(actual_micros))
            entry["state"] = "settled"

    def release(self, reservation_id: str) -> None:
        """Drop a reservation for a call that was never transmitted. Idempotent."""
        with self._locked() as state:
            entry = self._entry(state, reservation_id)
            if entry["state"] == "reserved":
                entry["state"] = "released"

    @staticmethod
    def _entry(state: dict[str, Any], reservation_id: str) -> dict[str, Any]:
        for e in state["entries"]:
            if e["id"] == reservation_id:
                entry: dict[str, Any] = e  # the live dict, mutated in place
                return entry
        raise KeyError(reservation_id)


def worst_case_cost_micros(request: LLMRequest, inference_geo: str = INFERENCE_GEO) -> int:
    """An upper bound on one call's cost: every UTF-8 byte of input as a 5-minute cache write
    (the dearest input rate; a token is never shorter than a byte), plus a full output budget."""
    model = TIER_MODELS[request.tier]
    input_bytes = (
        _SYSTEM_BYTES
        + len(request.prompt.encode())
        + len(request.selected_option.encode())
        + 256  # framing, the selected-option sentence, message structure
    )
    return cost_micros(
        model,
        input_tokens=0,
        output_tokens=MAX_OUTPUT_TOKENS,
        cache_write_tokens=input_bytes,
        cache_read_tokens=0,
        inference_geo=inference_geo,
    )


class BudgetedGateway:
    """An ``LLMGateway`` that refuses any call the evaluation budget cannot cover."""

    def __init__(self, inner: LLMGateway, ledger: FileSpendLedger, *, label: str = "") -> None:
        self.inner = inner
        self.ledger = ledger
        self.label = label
        self.name = inner.name
        self.calls = 0

    def complete(self, request: LLMRequest) -> LLMResponse:
        reservation = self.ledger.reserve(worst_case_cost_micros(request), label=self.label)
        try:
            response = self.inner.complete(request)
        except MinimisationViolationError:
            self.ledger.release(reservation)  # refused before transmission: nothing billed
            raise
        except ProviderUnavailableError as exc:
            if exc.billed is not None:
                self.ledger.settle(reservation, exc.billed.cost_micros)
            # Otherwise (timeout, connection, API error) the reservation stays pending at its
            # worst case: whether the provider billed is unknown, so it is never under-counted.
            self.calls += 1
            raise
        except BaseException:
            raise  # unexpected: the reservation stays pending (counted at worst case)
        self.calls += 1
        self.ledger.settle(reservation, response.cost_micros)
        return response


def load_api_key(env: dict[str, str] | None = None) -> str:
    """The evaluation API key from the environment or the macOS Keychain ("" if neither)."""
    env = dict(os.environ) if env is None else env
    key = env.get("TALEEM_AI_ANTHROPIC_API_KEY", "").strip()
    if key:
        return key
    if sys.platform != "darwin":
        return ""
    try:
        out = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["/usr/bin/security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def key_shape_problem(key: str) -> str | None:
    """Why ``key`` cannot be an Anthropic API key, or None. Never echoes the key."""
    if not key.startswith(("sk-ant-api", "sk-ant-usr")):
        return (
            f"the stored key is not an API key (length {len(key)}, "
            "expected an 'sk-ant-api' or 'sk-ant-usr' key)"
        )
    if len(key) < 60:
        return f"the stored key is too short to be complete (length {len(key)})"
    return None


def key_preflight(key: str, models: tuple[str, ...]) -> str | None:
    """A free check that the key authenticates and each model is available, or why not.

    Calls only ``GET /v1/models/{id}`` (no tokens, nothing billed, no lesson or learner content).
    """
    import anthropic

    client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=20.0)
    try:
        for model in models:
            client.models.retrieve(model)
    except anthropic.AuthenticationError:
        return "the API key was rejected (401 authentication_error)"
    except anthropic.PermissionDeniedError:
        return "the API key lacks permission (403)"
    except anthropic.NotFoundError:
        return f"model {model!r} is not available to this key (404)"
    except anthropic.APIConnectionError:
        return "could not reach the Anthropic API (connection error)"
    except anthropic.APIStatusError as exc:
        return f"the key check failed (HTTP {exc.status_code})"
    return None


def evaluation_gateway(
    *,
    ledger: FileSpendLedger | None = None,
    approval_ref: str | None = None,
    label: str = "",
    preflight: Callable[[str, tuple[str, ...]], str | None] = key_preflight,
) -> BudgetedGateway | None:
    """The Claude adapter for SYNTHETIC evaluation behind the spend caps, or None (and why).

    A bad key is caught by a free preflight before any call is sent or any budget is reserved.
    """
    key = load_api_key()
    ref = approval_ref or os.environ.get("TALEEM_AI_EVAL_APPROVAL_REF", DEFAULT_EVAL_APPROVAL_REF)
    if not key:
        print(
            "refusing: no API key (set TALEEM_AI_ANTHROPIC_API_KEY or add the Keychain item "
            f"{KEYCHAIN_SERVICE!r}); nothing was sent.",
            file=sys.stderr,
        )
        return None
    problem = key_shape_problem(key) or preflight(key, tuple(sorted(set(TIER_MODELS.values()))))
    if problem:
        print(f"refusing: {problem}; no evaluation call was sent.", file=sys.stderr)
        return None
    from ..ports.llm_anthropic import AnthropicNotApprovedError

    try:
        inner = AnthropicGateway(
            provider="anthropic",
            api_key=key,
            inference_geo=INFERENCE_GEO,
            zdr_confirmed="",
            fd03_approval_ref=ref,
            purpose=SYNTHETIC_EVALUATION_PURPOSE,
            timeout_seconds=60.0,
        )
    except AnthropicNotApprovedError as exc:
        print("refusing: " + "; ".join(exc.problems) + "; nothing was sent.", file=sys.stderr)
        return None
    return BudgetedGateway(inner, ledger or FileSpendLedger(), label=label)


def main() -> int:
    print(FileSpendLedger().summary().render())
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
