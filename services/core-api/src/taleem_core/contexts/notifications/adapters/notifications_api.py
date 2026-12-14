"""FastAPI routers for /v1/notifications/** (contract: packages/contracts/notifications.openapi).

Every route is recipient-scoped: the token's role and subject select the notifications, so nobody
can list or mark another person's. Deny-by-default PDP on ``notifications.own`` first, then:

- ``student``: ``/v1/notifications/learners/{ref}`` — ``ref`` must be the token subject (another
  learner's ref is a 403, the IDOR guard). Mounted behind the live learner gate and listed as
  child-facing for the kill switch.
- ``guardian``: ``/v1/notifications/guardian`` — their own notifications about their own children
  (optionally one child). Not child-facing: a guardian keeps them during an incident.
- ``teacher``: ``/v1/notifications/teacher`` — their own, only about learners they may see now.

A role on another role's route family is a 404. Marking read is idempotent (offline replay safe);
a notification that is not the caller's is a 404, the same as one that does not exist.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, Query

from ....auth.dependencies import authorize, require_owner_or
from ....auth.jwt_verifier import Claims
from ....platform.errors import not_found
from ..application.service import NotificationService
from ..domain.notification import DEFAULT_LIST, MAX_LIST

RESOURCE = "notifications.own"


def _only(claims: Claims, role: str) -> None:
    if claims.role != role:
        raise not_found("notifications not found")


def build_notifications_learner_router(
    service: NotificationService, claims_dependency: Callable[..., Claims]
) -> APIRouter:
    """The learner's own notifications. Mount behind the learner gate."""
    router = APIRouter(prefix="/v1/notifications/learners", tags=["notifications"])

    def own(claims: Claims, student_ref: str, action: str) -> None:
        authorize(claims, action, RESOURCE)
        _only(claims, "student")
        require_owner_or(claims, student_ref, privileged_roles=())

    @router.get("/{student_ref}")
    def learner_list(
        student_ref: str,
        limit: int = Query(default=DEFAULT_LIST, ge=1, le=MAX_LIST),
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        own(claims, student_ref, "read")
        return service.list_for(role="student", actor_ref=claims.sub, limit=limit)

    @router.post("/{student_ref}/items/{notification_id}:read")
    def learner_mark_read(
        student_ref: str, notification_id: str, claims: Claims = Depends(claims_dependency)
    ) -> dict[str, Any]:
        own(claims, student_ref, "mark_read")
        return service.mark_read(
            role="student", actor_ref=claims.sub, notification_id=notification_id
        )

    return router


def _adult_routes(
    router: APIRouter,
    role: str,
    service: NotificationService,
    claims_dependency: Callable[..., Claims],
    *,
    child_filter: bool,
) -> None:
    def gate(claims: Claims, action: str) -> None:
        authorize(claims, action, RESOURCE)
        _only(claims, role)

    if child_filter:

        @router.get("")
        def guardian_list(
            limit: int = Query(default=DEFAULT_LIST, ge=1, le=MAX_LIST),
            student_ref: str | None = Query(default=None, min_length=1, max_length=64),
            claims: Claims = Depends(claims_dependency),
        ) -> dict[str, Any]:
            gate(claims, "read")
            return service.list_for(
                role=role, actor_ref=claims.sub, limit=limit, student_ref=student_ref
            )

    else:

        @router.get("")
        def teacher_list(
            limit: int = Query(default=DEFAULT_LIST, ge=1, le=MAX_LIST),
            claims: Claims = Depends(claims_dependency),
        ) -> dict[str, Any]:
            gate(claims, "read")
            return service.list_for(role=role, actor_ref=claims.sub, limit=limit)

    @router.post("/items/{notification_id}:read")
    def adult_mark_read(
        notification_id: str, claims: Claims = Depends(claims_dependency)
    ) -> dict[str, Any]:
        gate(claims, "mark_read")
        return service.mark_read(role=role, actor_ref=claims.sub, notification_id=notification_id)


def build_notifications_guardian_router(
    service: NotificationService, claims_dependency: Callable[..., Claims]
) -> APIRouter:
    router = APIRouter(prefix="/v1/notifications/guardian", tags=["notifications"])
    _adult_routes(router, "guardian", service, claims_dependency, child_filter=True)
    return router


def build_notifications_teacher_router(
    service: NotificationService, claims_dependency: Callable[..., Claims]
) -> APIRouter:
    router = APIRouter(prefix="/v1/notifications/teacher", tags=["notifications"])
    _adult_routes(router, "teacher", service, claims_dependency, child_filter=False)
    return router
