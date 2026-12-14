"""Safeguarding on-call tooling: the roster and the on-call view of the queue.

- **Who is on call** — shifts covering now, and the next fourteen days of planned shifts. A shift
  may only name a live ``safeguarding_lead`` staff account; the view flags a lead whose account has
  since been suspended or locked (``lead_active: false``), because that shift is no longer covered.
- **The queue as on-call sees it** — the safeguarding service's anonymised overview: counts,
  oldest unacknowledged age, escalation and overdue state per item; never a concern id, a learner
  ref, a category or a word the child wrote.
- **Every roster change is audited** in the identity audit log (who added or cancelled which
  shift), so the audit review screen shows it.

Ports are structural (``Protocol``) so this module imports no other context.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from ....platform.errors import Problem, not_found, validation_error
from ..domain.on_call import InvalidShiftError, OnCallShift

LEAD_ROLE = "safeguarding_lead"
LOOKAHEAD_SECONDS = 14 * 24 * 60 * 60
ROSTER_LIMIT = 200


@dataclass(frozen=True)
class LeadInfo:
    staff_ref: str
    display_name: str
    role: str
    active: bool


class LeadDirectory(Protocol):
    def lead(self, staff_ref: str) -> LeadInfo | None: ...


class QueueOverview(Protocol):
    def on_call_overview(self) -> dict[str, Any]: ...


class Roster(Protocol):
    def add(self, shift: OnCallShift) -> None: ...
    def get(self, shift_id: str) -> OnCallShift | None: ...
    def save_cancellation(self, shift: OnCallShift) -> None: ...
    def window(self, *, since: float, until: float, limit: int) -> list[OnCallShift]: ...


class RosterAudit(Protocol):
    def shift_added(self, *, actor_ref: str, actor_role: str, shift: OnCallShift) -> None: ...
    def shift_cancelled(self, *, actor_ref: str, actor_role: str, shift: OnCallShift) -> None: ...


def _invalid(exc: InvalidShiftError) -> Problem:
    return validation_error(str(exc), errors=[{"code": "SHIFT_INVALID", "field": exc.field}])


class OnCallService:
    def __init__(
        self,
        roster: Roster,
        leads: LeadDirectory,
        queue: QueueOverview,
        audit: RosterAudit,
        clock: Callable[[], float],
    ) -> None:
        self._roster = roster
        self._leads = leads
        self._queue = queue
        self._audit = audit
        self._now = clock

    def _view(self, shift: OnCallShift) -> dict[str, Any]:
        lead = self._leads.lead(shift.staff_ref)
        return {
            "shift_id": shift.shift_id,
            "staff_ref": shift.staff_ref,
            "display_name": lead.display_name if lead is not None else None,
            "lead_active": bool(lead and lead.active and lead.role == LEAD_ROLE),
            "tier": shift.tier.value,
            "starts_at": shift.starts_at,
            "ends_at": shift.ends_at,
            "created_by": shift.created_by,
            "created_at": shift.created_at,
            "cancelled_at": shift.cancelled_at,
        }

    def overview(self) -> dict[str, Any]:
        now = self._now()
        shifts = [
            s
            for s in self._roster.window(
                since=now, until=now + LOOKAHEAD_SECONDS, limit=ROSTER_LIMIT
            )
            if not s.cancelled
        ]
        on_call = [self._view(s) for s in shifts if s.covers(now)]
        upcoming = [self._view(s) for s in shifts if s.starts_at > now]
        covered = {
            tier: any(v["tier"] == tier and v["lead_active"] for v in on_call)
            for tier in ("primary", "backup")
        }
        return {
            "generated_at": now,
            "on_call": on_call,
            "upcoming": upcoming,
            "coverage": covered,
            "queue": self._queue.on_call_overview(),
        }

    def add_shift(
        self,
        *,
        actor_ref: str,
        actor_role: str,
        staff_ref: str,
        tier: str,
        starts_at: float,
        ends_at: float,
    ) -> dict[str, Any]:
        try:
            shift = OnCallShift.plan(
                staff_ref=staff_ref,
                tier=tier,
                starts_at=starts_at,
                ends_at=ends_at,
                created_by=actor_ref,
                now=self._now(),
            )
        except InvalidShiftError as exc:
            raise _invalid(exc) from exc
        lead = self._leads.lead(shift.staff_ref)
        if lead is None or lead.role != LEAD_ROLE or not lead.active:
            raise _invalid(
                InvalidShiftError(
                    "staffRef must name an active safeguarding lead account", field="staffRef"
                )
            )
        self._roster.add(shift)
        self._audit.shift_added(actor_ref=actor_ref, actor_role=actor_role, shift=shift)
        return self._view(shift)

    def cancel_shift(self, *, actor_ref: str, actor_role: str, shift_id: str) -> dict[str, Any]:
        shift = self._roster.get(shift_id)
        if shift is None:
            raise not_found("shift not found")
        if shift.cancel(by=actor_ref, now=self._now()):
            self._roster.save_cancellation(shift)
            self._audit.shift_cancelled(actor_ref=actor_ref, actor_role=actor_role, shift=shift)
        return self._view(shift)
