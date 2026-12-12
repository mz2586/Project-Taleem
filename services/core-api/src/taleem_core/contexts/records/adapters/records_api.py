"""FastAPI routers for /v1/records/** (contract: packages/contracts/records.openapi.yaml).

Who may call what (deny-by-default PDP on ``records.academic_record``, then the relationship in
the service):

- ``student``: their own records under ``/v1/records/learners/{ref}`` (read, and ask Taleem to
  issue a report card or transcript). Mounted behind the live learner permission gate and listed
  as child-facing for the kill switch.
- ``teacher`` (optional path, read only): the same learner routes, for a learner in one of their
  own classes whom they may see now; anyone else is a 404.
- ``guardian``: their own child under ``/v1/records/children/{ref}`` (read and issue) while the
  child's learning consent is live; another family's child is a 404. Not child-facing: a guardian
  keeps access to their child's records during an incident.
- **public** (no token): ``POST /v1/records/verify`` answers valid / invalid for a document id and
  hash, and ``GET /v1/records/signing-keys`` publishes the public keys. Neither reveals a learner.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from ....auth.dependencies import authorize
from ....auth.jwt_verifier import Claims
from ....platform.errors import not_found
from ..application.service import RecordsService

RESOURCE = "records.academic_record"


class ReportCardIn(BaseModel):
    """``POST …/report-cards``: one closed period of the pack calendar (a term key, or
    ``year``) in one academic year (default: the current one). The card is reporting's."""

    model_config = ConfigDict(extra="forbid")
    period_key: str = Field(min_length=1, max_length=32)
    academic_year: str | None = Field(default=None, min_length=4, max_length=16)


class VerifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: str = Field(min_length=1, max_length=64)
    content_hash: str = Field(min_length=1, max_length=128)


def _routes(
    router: APIRouter,
    base: str,
    service: RecordsService,
    claims_dependency: Callable[..., Claims],
    issue_guard: Callable[[str], None],
    roles: tuple[str, ...],
) -> None:
    def on_this_route(claims: Claims) -> None:
        # Each role has one route family (a guardian's is not child-facing); any other: 404.
        if claims.role not in roles:
            raise not_found("learner not found")

    def reader(claims: Claims, student_ref: str) -> None:
        authorize(claims, "read", RESOURCE)
        on_this_route(claims)
        service.require_reader(role=claims.role, actor_ref=claims.sub, student_ref=student_ref)

    def issuer(claims: Claims, student_ref: str) -> None:
        authorize(claims, "issue", RESOURCE)
        on_this_route(claims)
        service.require_issuer(role=claims.role, actor_ref=claims.sub, student_ref=student_ref)
        issue_guard(f"{claims.role}:{claims.sub}")

    @router.get(base)
    def overview(student_ref: str, claims: Claims = Depends(claims_dependency)) -> dict[str, Any]:
        reader(claims, student_ref)
        return service.overview(student_ref)

    @router.get(base + "/documents")
    def documents(student_ref: str, claims: Claims = Depends(claims_dependency)) -> dict[str, Any]:
        reader(claims, student_ref)
        return {"documents": service.documents(student_ref)}

    @router.get(base + "/documents/{document_id}")
    def document(
        student_ref: str, document_id: str, claims: Claims = Depends(claims_dependency)
    ) -> dict[str, Any]:
        reader(claims, student_ref)
        found = service.document(document_id=document_id, role=claims.role, actor_ref=claims.sub)
        if not any(d["document_id"] == document_id for d in service.documents(student_ref)):
            raise not_found("record not found")
        return found

    @router.post(base + "/report-cards", status_code=201)
    def issue_report_card(
        student_ref: str, body: ReportCardIn, claims: Claims = Depends(claims_dependency)
    ) -> dict[str, Any]:
        issuer(claims, student_ref)
        return service.issue_report_card(
            student_ref,
            period_key=body.period_key,
            academic_year=body.academic_year,
            requested_by_role=claims.role,
        )

    @router.post(base + "/transcripts", status_code=201)
    def issue_transcript(
        student_ref: str, claims: Claims = Depends(claims_dependency)
    ) -> dict[str, Any]:
        issuer(claims, student_ref)
        return service.issue_transcript(student_ref, requested_by_role=claims.role)


def build_records_learner_router(
    service: RecordsService,
    claims_dependency: Callable[..., Claims],
    *,
    issue_guard: Callable[[str], None] = lambda _key: None,
) -> APIRouter:
    """The learner's own records (and a teacher's read). Mount behind the learner gate."""
    router = APIRouter(prefix="/v1/records", tags=["records"])
    _routes(
        router,
        "/learners/{student_ref}",
        service,
        claims_dependency,
        issue_guard,
        roles=("student", "teacher"),
    )
    return router


def build_records_guardian_router(
    service: RecordsService,
    claims_dependency: Callable[..., Claims],
    *,
    issue_guard: Callable[[str], None] = lambda _key: None,
) -> APIRouter:
    """A guardian's own child's records."""
    router = APIRouter(prefix="/v1/records", tags=["records"])
    _routes(
        router,
        "/children/{student_ref}",
        service,
        claims_dependency,
        issue_guard,
        roles=("guardian",),
    )
    return router


def build_records_public_router(
    service: RecordsService,
    *,
    verify_guard: Callable[[Request], None] = lambda _request: None,
) -> APIRouter:
    """Public verification (no token): valid / invalid, and the public signing keys."""
    router = APIRouter(prefix="/v1/records", tags=["records"])

    @router.post("/verify")
    def verify(body: VerifyIn, request: Request) -> dict[str, Any]:
        verify_guard(request)
        return service.verify(document_id=body.document_id, content_hash=body.content_hash)

    @router.get("/signing-keys")
    def signing_keys() -> dict[str, list[dict[str, str]]]:
        return service.signing_keys()

    return router
