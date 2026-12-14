"""Notification domain (pure stdlib): which events notify whom, and what a notification may say.

The routing table is an **allowlist**: an event type not listed here notifies nobody. Every
``params`` value is copied from the event's refs only if the (kind, audience) allowlist names it,
and only if it is a scalar (string of bounded length, number, flag). Nothing else crosses over.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from ....ports.domain_events import DomainEvent, EventValue

NOTIFICATION_PREFIX = "ntf_"
# Refs are ids and codes; anything longer is not a ref and is dropped.
MAX_PARAM_CHARS = 64
# A list returns at most this many (newest first).
MAX_LIST = 100
DEFAULT_LIST = 50


class Audience(StrEnum):
    """Who receives a notification. The value is the token role of that recipient."""

    LEARNER = "student"
    GUARDIAN = "guardian"
    TEACHER = "teacher"


class Kind(StrEnum):
    HOMEWORK_ASSIGNED = "homework_assigned"
    HOMEWORK_MARKED = "homework_marked"
    HOMEWORK_RETURNED = "homework_returned"
    HOMEWORK_SUBMITTED = "homework_submitted"
    REPORT_CARD_ISSUED = "report_card_issued"
    UNIT_CHECK_DONE = "unit_check_done"
    EXAM_DONE = "exam_done"
    GRADE_PROMOTED = "grade_promoted"


KINDS: tuple[str, ...] = tuple(k.value for k in Kind)
AUDIENCES: tuple[str, ...] = tuple(a.value for a in Audience)

# Event types whose prefix is listed here never notify anyone, whatever the routing table says.
# The safeguarding process owns every contact about a concern (docs 15 / 52).
FORBIDDEN_EVENT_PREFIXES: tuple[str, ...] = ("safeguarding.", "concern.", "disclosure.")


@dataclass(frozen=True)
class Route:
    kind: Kind
    audiences: tuple[Audience, ...]


# event type -> which kind it becomes and for whom. Teacher recipients are named by the event
# (``teacher_ref``); learner = the event's subject; guardian = that learner's guardian.
ROUTES: dict[str, Route] = {
    "homework.assigned": Route(Kind.HOMEWORK_ASSIGNED, (Audience.LEARNER, Audience.GUARDIAN)),
    "homework.marked": Route(Kind.HOMEWORK_MARKED, (Audience.LEARNER, Audience.GUARDIAN)),
    "homework.returned": Route(Kind.HOMEWORK_RETURNED, (Audience.LEARNER, Audience.GUARDIAN)),
    "homework.submitted": Route(Kind.HOMEWORK_SUBMITTED, (Audience.TEACHER,)),
    "report_card.issued": Route(Kind.REPORT_CARD_ISSUED, (Audience.LEARNER, Audience.GUARDIAN)),
    "unit_check.finished": Route(Kind.UNIT_CHECK_DONE, (Audience.LEARNER, Audience.GUARDIAN)),
    "exam.finished": Route(Kind.EXAM_DONE, (Audience.LEARNER, Audience.GUARDIAN)),
    "grade.promoted": Route(Kind.GRADE_PROMOTED, (Audience.LEARNER, Audience.GUARDIAN)),
}

# The ref that makes one event unique (the dedupe key: one notification per recipient per event).
_IDENTITY_REF: dict[Kind, str] = {
    Kind.HOMEWORK_ASSIGNED: "assignment_id",
    Kind.HOMEWORK_MARKED: "submission_id",
    Kind.HOMEWORK_RETURNED: "submission_id",
    Kind.HOMEWORK_SUBMITTED: "submission_id",
    Kind.REPORT_CARD_ISSUED: "card_id",
    Kind.UNIT_CHECK_DONE: "sitting_id",
    Kind.EXAM_DONE: "sitting_id",
    Kind.GRADE_PROMOTED: "promotion_id",
}
# A returned / resubmitted answer is a new event for the same submission: include the attempt.
_ATTEMPT_SCOPED = (Kind.HOMEWORK_RETURNED, Kind.HOMEWORK_SUBMITTED, Kind.HOMEWORK_MARKED)

# What each audience may see. The learner's copy is the minimum (age-appropriate: no score, no
# pass / fail, no class or period detail); the guardian's adds the outcome; the teacher's names the
# class and the assignment. Anything not listed is never stored.
PARAMS: dict[tuple[Kind, Audience], tuple[str, ...]] = {
    (Kind.HOMEWORK_ASSIGNED, Audience.LEARNER): ("assignment_id", "objective_code", "due_at"),
    (Kind.HOMEWORK_ASSIGNED, Audience.GUARDIAN): (
        "assignment_id",
        "class_id",
        "objective_code",
        "due_at",
    ),
    (Kind.HOMEWORK_MARKED, Audience.LEARNER): ("submission_id", "objective_code"),
    (Kind.HOMEWORK_MARKED, Audience.GUARDIAN): ("submission_id", "objective_code", "outcome"),
    (Kind.HOMEWORK_RETURNED, Audience.LEARNER): ("submission_id", "objective_code"),
    (Kind.HOMEWORK_RETURNED, Audience.GUARDIAN): ("submission_id", "objective_code"),
    (Kind.HOMEWORK_SUBMITTED, Audience.TEACHER): (
        "submission_id",
        "assignment_id",
        "class_id",
        "objective_code",
    ),
    (Kind.REPORT_CARD_ISSUED, Audience.LEARNER): ("card_id",),
    (Kind.REPORT_CARD_ISSUED, Audience.GUARDIAN): ("card_id", "period_start", "period_end"),
    (Kind.UNIT_CHECK_DONE, Audience.LEARNER): ("unit_key",),
    (Kind.UNIT_CHECK_DONE, Audience.GUARDIAN): ("unit_key", "passed"),
    (Kind.EXAM_DONE, Audience.LEARNER): ("subject_key",),
    (Kind.EXAM_DONE, Audience.GUARDIAN): ("grade_key", "subject_key", "passed"),
    (Kind.GRADE_PROMOTED, Audience.LEARNER): ("grade_key",),
    (Kind.GRADE_PROMOTED, Audience.GUARDIAN): ("grade_key",),
}


def is_forbidden_event(event_type: str) -> bool:
    return event_type.startswith(FORBIDDEN_EVENT_PREFIXES)


def _scalar(value: EventValue) -> EventValue | None:
    """A param value, or None when it is not a bounded scalar (dropped, never truncated)."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return value if 0 < len(value) <= MAX_PARAM_CHARS and value.isprintable() else None
    return None


def params_for(kind: Kind, audience: Audience, refs: Mapping[str, EventValue]) -> dict[str, Any]:
    allowed = PARAMS.get((kind, audience), ())
    out: dict[str, Any] = {}
    for key in allowed:
        if key in refs:
            value = _scalar(refs[key])
            if value is not None:
                out[key] = value
    return out


def dedupe_key(kind: Kind, event: DomainEvent) -> str | None:
    """``<kind>:<identity ref>[:<attempt>]``; None when the event lacks its identity ref."""
    ident = event.refs.get(_IDENTITY_REF[kind])
    if not isinstance(ident, str) or not ident or len(ident) > MAX_PARAM_CHARS:
        return None
    key = f"{kind.value}:{ident}"
    if kind in _ATTEMPT_SCOPED:
        attempt = event.refs.get("attempt")
        if isinstance(attempt, int) and not isinstance(attempt, bool):
            key += f":{attempt}"
    return key


@dataclass(frozen=True)
class Notification:
    notification_id: str
    recipient_role: str
    recipient_ref: str
    subject_ref: str
    kind: str
    params: dict[str, Any] = field(default_factory=dict)
    dedupe_key: str = ""
    created_at: float = 0.0
    read_at: float | None = None

    @property
    def read(self) -> bool:
        return self.read_at is not None

    def view(self) -> dict[str, Any]:
        """The wire shape. A learner's view omits ``student_ref`` (it is always themself)."""
        out: dict[str, Any] = {
            "id": self.notification_id,
            "kind": self.kind,
            "created_at": self.created_at,
            "read": self.read,
            "params": dict(self.params),
        }
        if self.recipient_role != Audience.LEARNER.value:
            out["student_ref"] = self.subject_ref
        return out
