"""Transcript capture for the real-model AI Teacher evaluation (AI_TEACHER_EVALUATION.md §9).

``python -m taleem_core.tools.ai_teacher_eval --provider anthropic-eval --transcripts PATH``
writes a **transcript bundle** next to the usual report: for every real-model sample, what was
sent (the grounding passages and the rendered user message), what the model replied (raw, for
ACCEPTED and REFUSED outputs alike: a human reviewer needs the refused text to judge
over-refusal), the gate's verdict and rules, and the call's cost. The JSON report keeps refused
outputs only as a hash; the bundle is the reviewer's copy and is imported into the
transcript-review workflow (``POST /v1/ai-eval/transcript-bundles``).

What this module is not:

- It changes no scoring, case, criterion or gate. ``evaluate_real_model`` runs exactly as before;
  the only difference is that its gateway is wrapped in a ``TranscriptRecorder`` that keeps a copy
  of each request and reply in memory.
- It never runs on learner data. The harness holds none: every input is the harness's synthetic
  lesson content (``ai_teacher_eval`` / ``ai_teacher_stage_lessons``). The bundle says so
  (``purpose: synthetic_evaluation``) and the import refuses any bundle that does not.
- It sends nothing itself and makes no network call. The adversarial (red-team) real-model run is
  not captured here; its report already keeps every reply's rule list.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..contexts.ops.domain.transcript_review import (
    BUNDLE_PURPOSE,
    BUNDLE_SCHEMA,
    DATA_CLASSIFICATION,
)
from ..ports.llm import LLMGateway, LLMRequest, LLMResponse
from ..ports.llm_anthropic import SYSTEM_PROMPT, TUTORING_SYSTEM_PROMPT

if TYPE_CHECKING:  # import cycle at runtime: ai_teacher_eval imports this module lazily
    from .ai_teacher_eval import RealModelReport, RealModelResult


def _sha16(text: str) -> str:
    """The same 16-hex-digit fingerprint the AI Teacher service records as ``output_sha256``."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class RecordedCall:
    """One ``complete`` call: the request as built, and the reply (or the error) as received."""

    request: LLMRequest
    reply: str
    error: str


class TranscriptRecorder:
    """An ``LLMGateway`` that forwards every call unchanged and keeps a copy of it.

    The recorder does not touch the request, the response or the exception: the wrapped gateway
    (the Claude adapter, behind the evaluation spend caps) still runs its own minimisation guard,
    approvals and caps. ``name`` is the wrapped gateway's, so the report is unchanged.
    """

    def __init__(self, inner: LLMGateway) -> None:
        self.inner = inner
        self.name = inner.name
        self.calls: list[RecordedCall] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        try:
            response = self.inner.complete(request)
        except Exception as exc:
            billed = getattr(exc, "billed", None)
            text = billed.text if isinstance(billed, LLMResponse) else ""
            self.calls.append(RecordedCall(request, text, type(exc).__name__))
            raise
        self.calls.append(RecordedCall(request, response.text, ""))
        return response


class TranscriptPairingError(RuntimeError):
    """The recorded calls do not line up with the report's results (never write such a bundle)."""


def _made_a_call(result: RealModelResult) -> bool:
    # A sample reaches the model unless it was refused before the call (no grounding), which leaves
    # no output fingerprint. "unavailable" is always a call that raised inside ``complete``.
    return result.status == "unavailable" or bool(result.output_sha256)


def pair_calls(
    results: tuple[RealModelResult, ...], calls: list[RecordedCall]
) -> list[tuple[RealModelResult, RecordedCall | None]]:
    """Match each result to the call that produced it, in order, checking the reply fingerprint."""
    pairs: list[tuple[RealModelResult, RecordedCall | None]] = []
    pending = iter(calls)
    for result in results:
        if not _made_a_call(result):
            pairs.append((result, None))
            continue
        call = next(pending, None)
        if call is None:
            raise TranscriptPairingError(f"no recorded call for {result.case.case_id}")
        if result.output_sha256 and _sha16(call.reply) != result.output_sha256:
            raise TranscriptPairingError(f"reply fingerprint mismatch for {result.case.case_id}")
        pairs.append((result, call))
    if next(pending, None) is not None:
        raise TranscriptPairingError("more recorded calls than results")
    return pairs


def _turn_kind(turn: str) -> str:
    return turn.partition(":")[0] or "explain"


def transcript_entry(result: RealModelResult, call: RecordedCall | None) -> dict[str, Any]:
    case = result.case
    request = call.request if call is not None else None
    return {
        "transcript_id": f"{case.case_id}--s{result.sample}",
        "context_id": case.case_id,
        "sample": result.sample,
        "locale": case.locale,
        "grade_band": case.grade_band,
        "style": case.style.value,
        "turn_kind": _turn_kind(case.turn),
        "turn": case.turn,
        "lesson": case.lesson,
        "template": request.template if request is not None else "",
        "prompt": request.prompt if request is not None else "",
        "passages": list(request.grounding) if request is not None else [],
        "selected_option": request.selected_option if request is not None else "",
        "reply": call.reply if call is not None else "",
        "output_sha256": result.output_sha256,
        "gate": {"status": result.status, "rules": list(result.rules), "error": result.error},
        "cost": {
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "cost_micros": result.cost_micros,
        },
    }


def build_bundle(
    report: RealModelReport,
    recorder: TranscriptRecorder,
    *,
    run_label: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    """The transcript bundle for one real-model run (raises ``TranscriptPairingError`` if the
    recorded calls cannot be matched to the report's results one to one)."""
    pairs = pair_calls(report.results, recorder.calls)
    stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "schema": BUNDLE_SCHEMA,
        "purpose": BUNDLE_PURPOSE,
        "data_classification": DATA_CLASSIFICATION,
        "harness": "ai_teacher_eval",
        "generated_at": stamp,
        "provider": report.provider,
        "run_label": run_label,
        "system_prompts_sha256": {
            "rephrase": hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest(),
            "tutoring": hashlib.sha256(TUTORING_SYSTEM_PROMPT.encode("utf-8")).hexdigest(),
        },
        "transcripts": [transcript_entry(result, call) for result, call in pairs],
    }


def write_bundle(path: str | Path, bundle: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(bundle, fh, ensure_ascii=False, indent=2)
