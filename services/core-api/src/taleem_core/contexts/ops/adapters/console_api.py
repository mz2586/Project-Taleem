"""FastAPI router for the operations and governance console (``/v1/ops``).

- ``GET /audit`` — the identity audit log, filtered by actor / action / subject / time, newest
  first, keyset-paginated. Read-only (there is no route that edits or deletes an entry) and
  itself audited: every page served is an ``ops.audit_viewed`` event. ``read ops.audit``:
  ``system`` and ``platform_admin``.
- ``GET /audit/actions`` — the closed list of action names the filter accepts (same permission).
- ``GET /on-call`` — who is on call now and next, coverage, and the anonymised queue overview.
  ``read safeguarding.on_call``: ``safeguarding_lead``, ``platform_admin``, ``system``.
- ``POST /on-call/shifts`` and ``POST /on-call/shifts/{id}:cancel`` — keep the roster.
  ``manage safeguarding.on_call``: the same three roles. Every change is audited.

Every other role (learner, guardian, teacher, mentor, Studio staff) is denied by the PDP. The
router is mounted behind the live staff-account gate, so a suspended admin's or lead's still-valid
token stops here too.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from ....auth.dependencies import authorize
from ....auth.jwt_verifier import Claims
from ..application.on_call import OnCallService


class AuditReader(Protocol):
    def review(
        self,
        *,
        viewer_ref: str,
        viewer_role: str,
        actor_ref: str | None = None,
        action: str | None = None,
        subject_ref: str | None = None,
        since: float | None = None,
        until: float | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]: ...

    def actions(self) -> list[str]: ...


class ShiftIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    staff_ref: str = Field(alias="staffRef", min_length=1, max_length=64)
    tier: str = Field(min_length=1, max_length=16)
    starts_at: float = Field(alias="startsAt", ge=0)
    ends_at: float = Field(alias="endsAt", ge=0)


def build_ops_console_router(
    audit: AuditReader,
    on_call: OnCallService,
    claims_dependency: Callable[..., Claims],
) -> APIRouter:
    router = APIRouter(prefix="/v1/ops", tags=["ops"])

    # -------------------------------------------------------------------------- audit review

    @router.get("/audit")
    def audit_log(
        actor: str | None = Query(default=None, max_length=64),
        action: str | None = Query(default=None, max_length=64),
        subject: str | None = Query(default=None, max_length=64),
        since: float | None = Query(default=None, alias="from", ge=0),
        until: float | None = Query(default=None, alias="to", ge=0),
        cursor: str | None = Query(default=None, max_length=256),
        limit: int = Query(default=50, ge=1, le=200),
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        authorize(claims, "read", "ops.audit")
        return audit.review(
            viewer_ref=claims.sub,
            viewer_role=claims.role,
            actor_ref=actor,
            action=action,
            subject_ref=subject,
            since=since,
            until=until,
            cursor=cursor,
            limit=limit,
        )

    @router.get("/audit/actions")
    def audit_actions(claims: Claims = Depends(claims_dependency)) -> dict[str, Any]:
        authorize(claims, "read", "ops.audit")
        return {"actions": audit.actions()}

    # ---------------------------------------------------------------------------- on-call

    @router.get("/on-call")
    def on_call_view(claims: Claims = Depends(claims_dependency)) -> dict[str, Any]:
        authorize(claims, "read", "safeguarding.on_call")
        return on_call.overview()

    @router.post("/on-call/shifts", status_code=201)
    def add_shift(body: ShiftIn, claims: Claims = Depends(claims_dependency)) -> dict[str, Any]:
        authorize(claims, "manage", "safeguarding.on_call")
        return on_call.add_shift(
            actor_ref=claims.sub,
            actor_role=claims.role,
            staff_ref=body.staff_ref,
            tier=body.tier,
            starts_at=body.starts_at,
            ends_at=body.ends_at,
        )

    @router.post("/on-call/shifts/{shift_id}:cancel")
    def cancel_shift(shift_id: str, claims: Claims = Depends(claims_dependency)) -> dict[str, Any]:
        authorize(claims, "manage", "safeguarding.on_call")
        return on_call.cancel_shift(actor_ref=claims.sub, actor_role=claims.role, shift_id=shift_id)

    return router
