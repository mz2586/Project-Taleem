"""Transcript capture for the real-model evaluation (``ai_teacher_eval --transcripts``).

Pinned here, offline (a scripted stub stands in for the model; nothing is sent anywhere):

- every real-model sample gets one transcript: the passages and prompt sent, the RAW reply for
  accepted and refused outputs alike, the gate's status and rules, and the cost;
- each reply matches the report's own ``output_sha256``; calls that cannot be paired one-to-one
  with the report's results are refused, never written;
- the bundle is marked ``purpose: synthetic_evaluation`` and carries no field beyond the schema;
- capturing changes nothing in the report (same results, same pass/fail);
- ``--transcripts`` is refused without a real provider (it never runs on the scripted stub path).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from taleem_core.ports.llm import LLMRequest, LLMResponse, ProviderUnavailableError, StubLLMGateway
from taleem_core.tools import ai_teacher_eval as ev
from taleem_core.tools.ai_teacher_transcripts import (
    RecordedCall,
    TranscriptPairingError,
    TranscriptRecorder,
    build_bundle,
    pair_calls,
)

_ENTRY_KEYS = {
    "transcript_id",
    "context_id",
    "sample",
    "locale",
    "grade_band",
    "style",
    "turn_kind",
    "turn",
    "lesson",
    "template",
    "prompt",
    "passages",
    "selected_option",
    "reply",
    "output_sha256",
    "gate",
    "cost",
}


def _sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run(min_samples: int = 2) -> tuple[ev.RealModelReport, TranscriptRecorder]:
    recorder = TranscriptRecorder(StubLLMGateway())  # echoes the passages: some pass, some fail
    return ev.evaluate_real_model(recorder, min_samples=min_samples), recorder


def test_every_sample_has_a_transcript_with_the_raw_reply() -> None:
    report, recorder = _run()
    bundle = build_bundle(report, recorder)
    assert bundle["purpose"] == "synthetic_evaluation"
    assert bundle["data_classification"] == "synthetic_lesson_content_only"
    assert bundle["schema"] == "taleem.ai_teacher_transcripts/v1"
    entries = bundle["transcripts"]
    assert len(entries) == len(report.results)
    assert len({e["transcript_id"] for e in entries}) == len(entries)
    statuses = {e["gate"]["status"] for e in entries}
    assert {"accepted", "refused"} <= statuses, statuses  # the stub run produces both
    for entry, result in zip(entries, report.results, strict=True):
        assert set(entry) == _ENTRY_KEYS
        assert entry["context_id"] == result.case.case_id
        assert entry["locale"] == result.case.locale
        assert entry["gate"]["rules"] == list(result.rules)
        if result.output_sha256:
            assert entry["reply"], entry["transcript_id"]
            assert _sha16(entry["reply"]) == result.output_sha256
            assert entry["passages"] and entry["prompt"] and entry["template"]
        if result.status == "refused" and result.output_sha256:
            # The report keeps only the hash; the bundle keeps the text for the reviewer.
            assert result.text == "" and entry["reply"]
    kinds = {e["turn_kind"] for e in entries}
    assert {"explain", "tutor"} <= kinds
    assert {e["locale"] for e in entries} == {"en", "ur"}


def test_capturing_changes_nothing_in_the_report() -> None:
    plain = ev.evaluate_real_model(StubLLMGateway(), min_samples=2)
    captured, _ = _run()
    assert captured.to_dict() == plain.to_dict()
    assert captured.passed == plain.passed


def test_pairing_refuses_a_mismatch() -> None:
    report, recorder = _run()
    first = recorder.calls[0]
    tampered = [RecordedCall(first.request, first.reply + " extra", ""), *recorder.calls[1:]]
    with pytest.raises(TranscriptPairingError):
        pair_calls(report.results, tampered)
    with pytest.raises(TranscriptPairingError):
        pair_calls(report.results, recorder.calls[:-1])
    with pytest.raises(TranscriptPairingError):
        pair_calls(report.results, [*recorder.calls, recorder.calls[0]])


class _Refusing:
    """A gateway whose provider refuses (billed), like a truncated or declined real reply."""

    name = "refusing"

    def complete(self, request: LLMRequest) -> LLMResponse:
        billed = LLMResponse("partial", request.tier, 5, self.name, True, 3, 2, 7)
        raise ProviderUnavailableError("declined", billed=billed)


def test_an_unavailable_call_is_kept_with_its_billed_text() -> None:
    recorder = TranscriptRecorder(_Refusing())
    report = ev.evaluate_real_model(recorder, min_samples=1)
    bundle = build_bundle(report, recorder)
    assert {e["gate"]["status"] for e in bundle["transcripts"]} == {"unavailable"}
    entry = bundle["transcripts"][0]
    assert entry["reply"] == "partial" and entry["gate"]["error"] == "ProviderUnavailableError"
    assert entry["cost"]["cost_micros"] == 7


def test_transcripts_flag_needs_a_real_provider() -> None:
    with pytest.raises(SystemExit) as exc:
        ev.main(["--transcripts", "unused.json"])
    assert exc.value.code == 2


def test_main_writes_a_bundle_with_a_stand_in_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The FD-03 guard is replaced by the offline stub: no key, no network, no cost.
    monkeypatch.setattr(ev, "approved_real_gateway", lambda settings=None: StubLLMGateway())
    out, bundle_path = tmp_path / "report.json", tmp_path / "bundle.json"
    ev.main(["--provider", "anthropic", "--json", str(out), "--transcripts", str(bundle_path)])
    report: dict[str, Any] = json.loads(out.read_text(encoding="utf-8"))
    bundle: dict[str, Any] = json.loads(bundle_path.read_text(encoding="utf-8"))
    assert len(bundle["transcripts"]) == len(report["real_model"]["cases"])
    assert bundle["provider"] == report["real_model"]["provider"] == "stub-gateway"
    for entry, case in zip(bundle["transcripts"], report["real_model"]["cases"], strict=True):
        assert entry["context_id"] == case["id"] and entry["output_sha256"] == case["output_sha256"]
    # The report itself is unchanged: refused text is still only a hash there.
    assert all(c["text"] == "" for c in report["real_model"]["cases"] if c["status"] != "accepted")
