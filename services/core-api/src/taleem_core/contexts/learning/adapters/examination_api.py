"""FastAPI adapter: end-of-grade examinations (EXAMINATION_CONTRACT.md; contract:
``packages/contracts/learning.openapi.yaml``).

Who may call what (deny-by-default PDP, then the relationship here):

- ``student``: their own examinations — the overview, and their own sittings (start or resume /
  resume / answer / submit). Mounted behind the live learner permission gate.
- ``guardian``: their own child's examination results and promotion events
  (``/v1/guardian/children/{ref}/exams``; anyone else's child: 404).

Online only. Answers are scored on the server against the pinned item; no response carries an
answer key while a sitting is open, and no per-item right/wrong is revealed before submission.
Every response is labelled internal and not accredited.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import Field

from ....auth.dependencies import authorize, require_owner_or
from ....auth.jwt_verifier import Claims
from ....platform.errors import Problem, not_found
from ..application.examination_service import ExaminationService
from ..domain.examination import ExamSitting
from ..domain.progression import ProgressionError
from ..domain.scorer import AnswerKindMismatchError
from .api import AnswerFields

_EXAM = "learning.examination"
_RECORD = "learning.record"
_STATUS: dict[str, int] = {
    "EXAM_SUBJECT_NOT_FOUND": 404,
    "EXAM_NOT_FOUND": 404,
    "ITEM_NOT_IN_EXAM": 404,
    "EXAM_EXPIRED": 410,
    "RETAKE_NOT_YET": 429,
}
_REF = 255


class ExamAnswerIn(AnswerFields):
    item_ref: str = Field(min_length=1, max_length=_REF)
    response_time_ms: int = Field(default=0, ge=0)


@dataclass
class ExaminationApiDeps:
    service: ExaminationService
    # ``guardian_of(student_ref)`` -> the guardian ref, or None (no such learner).
    guardian_of: Callable[[str], str | None]


def _problem(exc: ProgressionError) -> Problem:
    return Problem(
        _STATUS.get(exc.code, 409), exc.code, "Examination", str(exc), extensions=dict(exc.detail)
    )


def build_examination_router(
    deps: ExaminationApiDeps, claims_dependency: Callable[..., Claims]
) -> APIRouter:
    router = APIRouter(tags=["learning"])
    service = deps.service
    base = "/v1/learning/students/{student_ref}/exams"
    sittings = base + "/{subject_key}/sittings"

    def _guarded(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except ProgressionError as exc:
            raise _problem(exc) from exc

    def _own(claims: Claims, student_ref: str) -> None:
        authorize(claims, "operate", _EXAM)
        require_owner_or(claims, student_ref, privileged_roles=())

    def _sitting(
        student_ref: str, subject_key: str, sitting_id: str, claims: Claims
    ) -> ExamSitting:
        """The learner's own sitting of that subject (any mismatch reads as not found)."""
        _own(claims, student_ref)
        sitting = service.get(sitting_id)
        if (
            sitting is None
            or sitting.student_ref != student_ref
            or sitting.subject_key != subject_key
        ):
            raise not_found("examination not found")
        return sitting

    @router.get(base)
    def overview(student_ref: str, claims: Claims = Depends(claims_dependency)) -> dict[str, Any]:
        _own(claims, student_ref)
        return service.overview(student_ref)

    @router.post(sittings, status_code=201)
    def start(
        student_ref: str,
        subject_key: str,
        response: Response,
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        _own(claims, student_ref)
        view, created = _guarded(lambda: service.start(student_ref, subject_key))
        if not created:
            response.status_code = 200  # the open sitting, resumed
        return {**view, "resumed": not created}

    @router.get(sittings + "/{sitting_id}")
    def resume(
        student_ref: str,
        subject_key: str,
        sitting_id: str,
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        _sitting(student_ref, subject_key, sitting_id, claims)
        return dict(_guarded(lambda: service.current(sitting_id)))

    @router.post(sittings + "/{sitting_id}:answer")
    def answer(
        student_ref: str,
        subject_key: str,
        sitting_id: str,
        body: ExamAnswerIn,
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        _sitting(student_ref, subject_key, sitting_id, claims)
        given = body.answer()
        try:
            return dict(
                _guarded(
                    lambda: service.answer(
                        sitting_id, body.item_ref, given, response_time_ms=body.response_time_ms
                    )
                )
            )
        except AnswerKindMismatchError as exc:
            raise Problem(
                422, "ANSWER_KIND_MISMATCH", "Answer does not fit the item", str(exc)
            ) from exc

    @router.post(sittings + "/{sitting_id}:submit")
    def submit(
        student_ref: str,
        subject_key: str,
        sitting_id: str,
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        _sitting(student_ref, subject_key, sitting_id, claims)
        return dict(_guarded(lambda: service.submit(sitting_id)))

    @router.get("/v1/guardian/children/{student_ref}/exams")
    def child_exams(
        student_ref: str, claims: Claims = Depends(claims_dependency)
    ) -> dict[str, Any]:
        """A guardian's own child (any other child: 404, the same answer as identity's)."""
        authorize(claims, "read", _RECORD)
        if claims.role != "guardian" or deps.guardian_of(student_ref) != claims.sub:
            raise not_found("learner not found")
        return {"student_ref": student_ref, **service.results(student_ref)}

    return router
