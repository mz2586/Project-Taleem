"""Audit-log review for the operations console (read-only, and itself audited).

The identity audit trail is append-only by construction (the port has no update or delete); this
service adds the one read an operator needs — filter by actor, action, subject and time, newest
first, keyset-paginated — and nothing that could change a row.

Every page served is recorded as an ``ops.audit_viewed`` event in the same transaction: who looked,
in which role, with which filters, and how many entries they were shown. The view is appended
*after* the read, so a page never contains its own view record.

Entries are refs plus PII-light detail (counts, scopes, versions) as written by the identity
contexts: no names, no email addresses, no learner free text.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Callable
from typing import Any

from ....platform.correlation import get_correlation_id
from ....platform.errors import Problem, validation_error
from ..domain.audit import AuditAction, AuditEvent
from .ports import IdentityUnitOfWork

DEFAULT_PAGE = 50
MAX_PAGE = 200
MAX_FILTER = 64
# The pseudo-subject a view of the whole log is recorded against (``subject_ref`` is required).
AUDIT_LOG_SUBJECT = "audit_log"


def _invalid(field: str, message: str) -> Problem:
    return validation_error(message, errors=[{"code": "INVALID_FILTER", "field": field}])


def encode_cursor(event: AuditEvent) -> str:
    raw = f"{event.at!r}|{event.event_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[float, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        at_text, event_id = base64.urlsafe_b64decode(padded.encode()).decode().split("|", 1)
        at = float(at_text)
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise _invalid("cursor", "cursor is not one this server issued") from exc
    if not event_id or len(event_id) > MAX_FILTER:
        raise _invalid("cursor", "cursor is not one this server issued")
    return at, event_id


def _ref_filter(field: str, value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if len(value) > MAX_FILTER:
        raise _invalid(field, f"{field} is longer than {MAX_FILTER} characters")
    return value


class AuditReviewService:
    def __init__(
        self, uow_factory: Callable[[], IdentityUnitOfWork], clock: Callable[[], float]
    ) -> None:
        self._uow = uow_factory
        self._now = clock

    @staticmethod
    def actions() -> list[str]:
        return [a.value for a in AuditAction]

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
        limit: int = DEFAULT_PAGE,
    ) -> dict[str, Any]:
        actor = _ref_filter("actor", actor_ref)
        subject = _ref_filter("subject", subject_ref)
        act = _ref_filter("action", action)
        if act is not None and act not in {a.value for a in AuditAction}:
            raise _invalid("action", "action is not a known audit action")
        if since is not None and until is not None and since > until:
            raise _invalid("from", "from must not be after to")
        if not 1 <= limit <= MAX_PAGE:
            raise _invalid("limit", f"limit must be between 1 and {MAX_PAGE}")
        before = decode_cursor(cursor) if cursor else None

        with self._uow() as uow:
            events = uow.audit.query(
                actor_ref=actor,
                action=act,
                subject_ref=subject,
                since=since,
                until=until,
                before=before,
                limit=limit + 1,
            )
            page, more = events[:limit], len(events) > limit
            filters: dict[str, Any] = {
                k: v
                for k, v in {
                    "actor": actor,
                    "action": act,
                    "subject": subject,
                    "from": since,
                    "to": until,
                    "paged": bool(before),
                }.items()
                if v not in (None, False)
            }
            uow.audit.append(
                AuditEvent.record(
                    action=AuditAction.OPS_AUDIT_VIEWED,
                    actor_ref=viewer_ref,
                    actor_role=viewer_role,
                    subject_ref=AUDIT_LOG_SUBJECT,
                    now=self._now(),
                    correlation_id=get_correlation_id() or "",
                    detail={"filters": filters, "returned": len(page)},
                )
            )
            uow.commit()
        return {
            "events": [e.to_dict() for e in page],
            "next_cursor": encode_cursor(page[-1]) if more and page else None,
        }

    def record(
        self,
        *,
        action: AuditAction,
        actor_ref: str,
        actor_role: str,
        subject_ref: str,
        detail: dict[str, Any],
    ) -> None:
        """Append one event (the on-call roster's writes go through here)."""
        with self._uow() as uow:
            uow.audit.append(
                AuditEvent.record(
                    action=action,
                    actor_ref=actor_ref,
                    actor_role=actor_role,
                    subject_ref=subject_ref,
                    now=self._now(),
                    correlation_id=get_correlation_id() or "",
                    detail=detail,
                )
            )
            uow.commit()
