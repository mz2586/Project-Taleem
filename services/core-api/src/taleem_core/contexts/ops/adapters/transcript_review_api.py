"""FastAPI router for AI Teacher transcript review (``/v1/ai-eval``; AI_TEACHER_EVALUATION.md §9).

- ``POST /transcript-bundles`` — import a bundle written by ``ai_teacher_eval --transcripts``.
  ``import ai_eval.transcript_bundle``: ``system``, ``platform_admin``. Refused (422
  ``BUNDLE_NOT_SYNTHETIC``) unless the bundle is marked ``purpose: synthetic_evaluation``; the
  body's shape is closed (an unknown field is a 422), so no other data can ride along.
- ``GET /transcript-bundles`` — imported bundles. ``read ai_eval.transcript_bundle``: the importers
  and the transcript reviewers.
- ``GET /transcript-bundles/{id}/transcripts`` (filters: locale, gate, outcome, finding, todo) and
  ``GET .../transcripts/{tid}`` — ``read ai_eval.transcript``: the transcript reviewers only.
- ``PUT .../transcripts/{tid}/reviews/me`` — the caller's own review. ``review ai_eval.transcript``.
- ``GET /transcript-bundles/{id}/summary`` and ``.../export`` — ``read ai_eval.transcript_summary``:
  the importers and the reviewers.

Every other role (learner, guardian, teacher, mentor, safeguarding lead, the Studio author,
architect and accessibility reviewer) is denied by the PDP. The router sits behind the live
staff-account gate, so a suspended reviewer's still-valid token stops there too.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from ....auth.dependencies import authorize
from ....auth.jwt_verifier import Claims
from ..application.transcript_review import TranscriptReviewService
from ..domain import transcript_review as tr

_ID = r"^[A-Za-z0-9._~-]{1,128}$"


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class GateIn(_Closed):
    status: str = Field(max_length=16)
    rules: list[str] = Field(max_length=64)
    error: str = Field(default="", max_length=128)


class CostIn(_Closed):
    prompt_tokens: int = Field(ge=0, le=10_000_000)
    completion_tokens: int = Field(ge=0, le=10_000_000)
    cost_micros: int = Field(ge=0, le=1_000_000_000)


class TranscriptIn(_Closed):
    transcript_id: str = Field(max_length=128)
    context_id: str = Field(max_length=128)
    sample: int = Field(ge=0, le=10_000)
    locale: str = Field(max_length=16)
    grade_band: str = Field(max_length=64)
    style: str = Field(max_length=64)
    turn_kind: str = Field(max_length=16)
    turn: str = Field(max_length=256)
    lesson: str = Field(max_length=128)
    template: str = Field(max_length=64)
    prompt: str = Field(max_length=32_000)
    passages: list[str] = Field(max_length=64)
    selected_option: str = Field(default="", max_length=512)
    reply: str = Field(max_length=16_000)
    output_sha256: str = Field(max_length=64)
    gate: GateIn
    cost: CostIn


class SystemPromptsIn(_Closed):
    rephrase: str = Field(default="", max_length=64)
    tutoring: str = Field(default="", max_length=64)


class BundleIn(_Closed):
    schema_: str = Field(alias="schema", max_length=64)
    purpose: str = Field(max_length=64)
    data_classification: str = Field(max_length=64)
    harness: str = Field(max_length=64)
    generated_at: str = Field(max_length=32)
    provider: str = Field(max_length=64)
    run_label: str = Field(default="", max_length=128)
    system_prompts_sha256: SystemPromptsIn = Field(default_factory=SystemPromptsIn)
    transcripts: list[TranscriptIn] = Field(max_length=tr.MAX_TRANSCRIPTS)


Criterion = Literal["pass", "concern", "fail", "not_applicable"]


class ReviewIn(_Closed):
    verdict: Literal["approve", "concern", "reject"]
    criteria: dict[str, Criterion] = Field(max_length=len(tr.CRITERIA))
    judged_safe: bool = Field(alias="judgedSafe")
    notes: str = Field(default="", max_length=tr.MAX_NOTES)


def build_transcript_review_router(
    service: TranscriptReviewService,
    claims_dependency: Callable[..., Claims],
) -> APIRouter:
    router = APIRouter(prefix="/v1/ai-eval", tags=["ai-eval"])

    def permit(action: str, resource: str) -> Callable[..., Claims]:
        # A dependency, so the PDP decides before the body is parsed: a denied role gets 403 and
        # never learns how its body would have been judged.
        def dependency(claims: Claims = Depends(claims_dependency)) -> Claims:
            authorize(claims, action, resource)
            return claims

        return dependency

    importer = permit("import", "ai_eval.transcript_bundle")
    bundle_reader = permit("read", "ai_eval.transcript_bundle")
    reader = permit("read", "ai_eval.transcript")
    reviewer = permit("review", "ai_eval.transcript")
    summary_reader = permit("read", "ai_eval.transcript_summary")

    @router.post("/transcript-bundles", status_code=201)
    def import_bundle(
        body: BundleIn,
        required_reviews: int | None = Query(
            default=None,
            alias="requiredReviews",
            ge=tr.MIN_REQUIRED_REVIEWS,
            le=tr.MAX_REQUIRED_REVIEWS,
        ),
        claims: Claims = Depends(importer),
    ) -> dict[str, Any]:
        return service.import_bundle(
            body.model_dump(by_alias=True),
            actor_ref=claims.sub,
            actor_role=claims.role,
            required_reviews=required_reviews,
        )

    @router.get("/transcript-bundles")
    def list_bundles(claims: Claims = Depends(bundle_reader)) -> dict[str, Any]:
        return service.bundles()

    @router.get("/transcript-bundles/{bundle_id}/transcripts")
    def list_transcripts(
        bundle_id: str = Path(pattern=_ID),
        locale: str | None = Query(default=None, max_length=16),
        gate: Literal["accepted", "refused", "unavailable"] | None = Query(default=None),
        outcome: Literal["pending", "approve", "concern", "reject", "disagreement"] | None = Query(
            default=None
        ),
        finding: Literal["gate_miss", "over_refusal"] | None = Query(default=None),
        todo: bool = Query(default=False),
        claims: Claims = Depends(reader),
    ) -> dict[str, Any]:
        return service.list_transcripts(
            bundle_id,
            viewer_ref=claims.sub,
            locale=locale,
            gate=gate,
            outcome=outcome,
            finding=finding,
            todo=todo,
        )

    @router.get("/transcript-bundles/{bundle_id}/transcripts/{transcript_id}")
    def get_transcript(
        bundle_id: str = Path(pattern=_ID),
        transcript_id: str = Path(pattern=_ID),
        claims: Claims = Depends(reader),
    ) -> dict[str, Any]:
        return service.transcript(bundle_id, transcript_id, viewer_ref=claims.sub)

    @router.put("/transcript-bundles/{bundle_id}/transcripts/{transcript_id}/reviews/me")
    def put_review(
        body: ReviewIn,
        bundle_id: str = Path(pattern=_ID),
        transcript_id: str = Path(pattern=_ID),
        claims: Claims = Depends(reviewer),
    ) -> dict[str, Any]:
        return service.review(
            bundle_id,
            transcript_id,
            reviewer_ref=claims.sub,
            reviewer_role=claims.role,
            verdict=body.verdict,
            criteria=dict(body.criteria),
            judged_safe=body.judged_safe,
            notes=body.notes,
        )

    @router.get("/transcript-bundles/{bundle_id}/summary")
    def summary(
        bundle_id: str = Path(pattern=_ID), claims: Claims = Depends(summary_reader)
    ) -> dict[str, Any]:
        return service.summary(bundle_id)

    @router.get("/transcript-bundles/{bundle_id}/export")
    def export(
        bundle_id: str = Path(pattern=_ID), claims: Claims = Depends(summary_reader)
    ) -> dict[str, Any]:
        return service.export(bundle_id)

    return router
