"""Ports of the notifications context (implemented in ``adapters/``, wired in ``main.py``)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from ..domain.notification import Notification


class NotificationStore(Protocol):
    def add(self, notification: Notification) -> bool:
        """Store one notification; False (and nothing stored) when the recipient already has one
        with the same ``dedupe_key`` (the event was delivered twice)."""
        ...

    def for_recipient(self, role: str, recipient_ref: str, limit: int) -> list[Notification]:
        """Newest first."""
        ...

    def get(self, notification_id: str) -> Notification | None: ...

    def mark_read(self, notification_id: str, at: float) -> None:
        """Set ``read_at`` if it is not set yet (idempotent)."""
        ...


class RecipientDirectory(Protocol):
    """Live relationships, read per call (nothing cached)."""

    def guardian_of(self, student_ref: str) -> str | None: ...

    def learner_active(self, student_ref: str) -> bool:
        """The learner gate passes (an account, live learning consent, not suspended)."""
        ...

    def teacher_sees(self, teacher_ref: str, student_refs: Iterable[str]) -> set[str]:
        """The learners among ``student_refs`` this teacher may see right now (in one of their own
        classes, with progress sharing allowed)."""
        ...


# ------------------------------------------------------------------ future off-platform delivery


@dataclass(frozen=True)
class OutboundNotice:
    """What a delivery channel would be handed: references only. A future SMS / push adapter
    resolves the recipient's contact details and the localized wording itself, under its own
    approved data-processing agreement. Never learning data, never free text."""

    notification_id: str
    recipient_role: str
    recipient_ref: str
    kind: str


@dataclass(frozen=True)
class DeliveryResult:
    channel: str
    sent: bool
    reason: str


class DeliveryChannel(Protocol):
    """An off-platform channel (SMS, push). **No provider is approved**: the only implementation
    is ``NoOpDeliveryChannel``, which sends nothing. Adding a real one needs the provider, cost and
    DPA decisions first (doc 30 open questions; master scope register item 21)."""

    @property
    def name(self) -> str: ...

    def deliver(self, notice: OutboundNotice) -> DeliveryResult: ...
