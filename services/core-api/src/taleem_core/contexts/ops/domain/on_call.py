"""Safeguarding on-call roster (pure domain).

A shift names one safeguarding lead's staff account (``staff_ref``), a tier (``primary`` or
``backup``) and a half-open window ``[starts_at, ends_at)`` in epoch seconds. Shifts are never
edited or deleted: a mistake is cancelled (who and when are kept) and a new shift added, so the
roster's history answers "who was on call when this concern waited".

The roster says who should pick up the queue. It contacts nobody and grants nothing: reading a
concern still needs the safeguarding_lead role and a live account.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ....platform.ids import uuid7

SHIFT_PREFIX = "ocs_"
MAX_SHIFT_SECONDS = 14 * 24 * 60 * 60
# How far ahead a shift may be planned.
MAX_LEAD_SECONDS = 90 * 24 * 60 * 60
MAX_REF = 64


class Tier(StrEnum):
    PRIMARY = "primary"
    BACKUP = "backup"


class InvalidShiftError(ValueError):
    def __init__(self, message: str, *, field: str) -> None:
        super().__init__(message)
        self.field = field


@dataclass
class OnCallShift:
    shift_id: str
    staff_ref: str
    tier: Tier
    starts_at: float
    ends_at: float
    created_at: float
    created_by: str
    cancelled_at: float | None = None
    cancelled_by: str | None = None

    @staticmethod
    def plan(
        *,
        staff_ref: str,
        tier: str,
        starts_at: float,
        ends_at: float,
        created_by: str,
        now: float,
    ) -> OnCallShift:
        staff_ref = staff_ref.strip()
        if not staff_ref or len(staff_ref) > MAX_REF:
            raise InvalidShiftError("staffRef is required", field="staffRef")
        try:
            tier_value = Tier(tier)
        except ValueError as exc:
            raise InvalidShiftError("tier must be primary or backup", field="tier") from exc
        if ends_at <= starts_at:
            raise InvalidShiftError("endsAt must be after startsAt", field="endsAt")
        if ends_at - starts_at > MAX_SHIFT_SECONDS:
            raise InvalidShiftError("a shift may last at most 14 days", field="endsAt")
        if ends_at <= now:
            raise InvalidShiftError("a shift must not end in the past", field="endsAt")
        if starts_at - now > MAX_LEAD_SECONDS:
            raise InvalidShiftError("a shift may start at most 90 days ahead", field="startsAt")
        return OnCallShift(
            shift_id=f"{SHIFT_PREFIX}{uuid7()}",
            staff_ref=staff_ref,
            tier=tier_value,
            starts_at=starts_at,
            ends_at=ends_at,
            created_at=now,
            created_by=created_by,
        )

    @property
    def cancelled(self) -> bool:
        return self.cancelled_at is not None

    def covers(self, now: float) -> bool:
        return not self.cancelled and self.starts_at <= now < self.ends_at

    def cancel(self, *, by: str, now: float) -> bool:
        """Cancel once; ``False`` when it was already cancelled (idempotent)."""
        if self.cancelled:
            return False
        self.cancelled_at = now
        self.cancelled_by = by
        return True
