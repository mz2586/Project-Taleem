"""FastAPI router for grade placement (GradePlacementService; contract:
``packages/contracts/learning.openapi.yaml``).

    GET  /v1/learning/students/{ref}/grade-placement                      — state, next question,
                                                                              or the result + seed
    POST /v1/learning/students/{ref}/grade-placement                      — start (or resume)
    POST /v1/learning/students/{ref}/grade-placement/{id}:answer          — answer the question

Who may call (deny-by-default PDP resource ``learning.placement``, then the relationship here):

- ``student``: their own placement only (any other learner: 403, like every learner route).
  Mounted behind the live learner permission gate.
- ``guardian``: their own linked child only (any other child: 404, the same answer as identity's),
  and only while the child's live consent and account permit learning (``learner_refusal``) —
  the guardian path re-checks it here because the route gate lets adult tokens through.
- everyone else (teacher, mentor, operator, staff): 403 (no allow rule).

No response carries an answer key or says whether an answer was right.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from ....auth.dependencies import authorize, require_owner_or
from ....auth.jwt_verifier import Claims
from ....platform.errors import Problem, not_found
from ..application.grade_placement_service import GradePlacementService
from ..domain.grade_placement import PlacementMode
from .api import AnswerFields

_RESOURCE = "learning.placement"
_REF = 255


class GradePlacementStartIn(BaseModel):
    mode: Literal["standard", "early_years"] = "standard"
    assisted: bool = False
    pack_id: str | None = Field(default=None, min_length=1, max_length=32)


class GradePlacementAnswerIn(AnswerFields):
    item_ref: str = Field(min_length=1, max_length=_REF)
    response_time_ms: int = Field(default=0, ge=0)


@dataclass
class GradePlacementApiDeps:
    service: GradePlacementService
    # ``guardian_of(student_ref)`` -> the guardian ref, or None (no such learner).
    guardian_of: Callable[[str], str | None]
    # ``learner_refusal(student_ref)`` -> None when the learner may use learning data now.
    learner_refusal: Callable[[str], str | None]


def build_grade_placement_router(
    deps: GradePlacementApiDeps, claims_dependency: Callable[..., Claims]
) -> APIRouter:
    router = APIRouter(prefix="/v1/learning", tags=["placement"])
    service = deps.service
    base = "/students/{student_ref}/grade-placement"

    def _relationship(claims: Claims, student_ref: str, action: str) -> str:
        """Authorize, and return who is answering (``learner`` / ``guardian``)."""
        authorize(claims, action, _RESOURCE)
        if claims.role == "guardian":
            if deps.guardian_of(student_ref) != claims.sub:
                raise not_found("learner not found")
            refusal = deps.learner_refusal(student_ref)
            if refusal is not None:
                raise Problem(
                    403,
                    refusal,
                    "Learner may not use learning features",
                    "this learner's consent or account status does not permit using learning data",
                )
            return "guardian"
        require_owner_or(claims, student_ref, privileged_roles=())
        return "learner"

    @router.get(base)
    def status(
        student_ref: str,
        pack_id: str | None = Query(default=None, min_length=1, max_length=32),
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        _relationship(claims, student_ref, "read")
        return service.status(student_ref, pack_id)

    @router.post(base, status_code=201)
    def start(
        student_ref: str,
        body: GradePlacementStartIn,
        response: Response,
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        _relationship(claims, student_ref, "operate")
        view, created = service.start(
            student_ref,
            mode=PlacementMode(body.mode),
            assisted=body.assisted,
            pack_id=body.pack_id,
        )
        if not created:
            response.status_code = 200  # the placement in progress, resumed
        return {**view, "resumed": not created}

    @router.post(base + "/{placement_id}:answer")
    def answer(
        student_ref: str,
        placement_id: str,
        body: GradePlacementAnswerIn,
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        by = _relationship(claims, student_ref, "operate")
        return service.answer(
            student_ref,
            placement_id,
            item_ref=body.item_ref,
            given=body.answer(),
            by=by,
            response_time_ms=body.response_time_ms,
        )

    return router
