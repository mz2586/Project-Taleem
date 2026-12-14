"""Domain-event sink port (pure stdlib): how a context announces that something happened.

A producing context (school, reporting, learning) emits a ``DomainEvent`` *after* its own
transaction committed. The event carries **references and enumerated values only** — ids, codes,
timestamps, booleans — never free text a learner, guardian or teacher typed, and never anything
from a safeguarding concern. Consumers (today: the in-app notifications context) are wired in
``main.py``; a producer never knows who listens.

Emitting must never fail or slow the producer's own write: ``NullEventSink`` is the default, and
every real sink swallows (and logs, refs only) its own failures.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

# A value an event may carry: a reference, a code, a number, a flag. No nested structures.
EventValue = str | int | float | bool | None


@dataclass(frozen=True)
class DomainEvent:
    """``type`` is ``<context-noun>.<past-tense verb>`` (``homework.assigned``).

    ``subject_ref`` is the learner the event is about (the pseudonymous ``student_ref``).
    """

    type: str
    subject_ref: str
    occurred_at: float
    refs: Mapping[str, EventValue] = field(default_factory=dict)


@runtime_checkable
class DomainEventSink(Protocol):
    def emit(self, event: DomainEvent) -> None: ...


class NullEventSink:
    """Drops every event (the default for a producer nobody listens to)."""

    def emit(self, event: DomainEvent) -> None:
        return None


class RecordingEventSink:
    """Keeps every event in memory (tests)."""

    def __init__(self) -> None:
        self.events: list[DomainEvent] = []

    def emit(self, event: DomainEvent) -> None:
        self.events.append(event)
