"""Notification service: events in, one notification per recipient; read and mark-read your own.

Reading is recipient-scoped: the caller's role and token subject select the rows, so no request
can name another person's notifications. On top of that, every read re-checks the live
relationship — a guardian sees notifications only about a child still linked to them; a teacher
only about a learner they may see now (own class, sharing allowed). A notification that fails
that check is answered exactly like one that does not exist (404 on mark-read).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from ....platform.errors import not_found
from ....platform.ids import uuid7
from ....ports.domain_events import DomainEvent
from ..domain.notification import (
    DEFAULT_LIST,
    MAX_LIST,
    NOTIFICATION_PREFIX,
    ROUTES,
    Audience,
    Notification,
    dedupe_key,
    is_forbidden_event,
    params_for,
)
from .ports import DeliveryChannel, NotificationStore, OutboundNotice, RecipientDirectory

_log = logging.getLogger("taleem.notifications")


class NotificationService:
    def __init__(
        self,
        store: NotificationStore,
        directory: RecipientDirectory,
        clock: Callable[[], float],
        channel: DeliveryChannel,
    ) -> None:
        self._store = store
        self._directory = directory
        self._now = clock
        self.channel = channel

    # ------------------------------------------------------------------------------ events in

    def handle(self, event: DomainEvent) -> list[Notification]:
        """Create the notifications one event calls for (none for an unknown or a safeguarding
        event). Idempotent: the same event twice notifies each recipient once."""
        if is_forbidden_event(event.type):
            return []
        route = ROUTES.get(event.type)
        if route is None or not event.subject_ref:
            return []
        key = dedupe_key(route.kind, event)
        if key is None:
            return []
        created: list[Notification] = []
        for audience in route.audiences:
            recipient = self._recipient(audience, event)
            if recipient is None:
                continue
            note = Notification(
                notification_id=f"{NOTIFICATION_PREFIX}{uuid7()}",
                recipient_role=audience.value,
                recipient_ref=recipient,
                subject_ref=event.subject_ref,
                kind=route.kind.value,
                params=params_for(route.kind, audience, event.refs),
                dedupe_key=key,
                created_at=self._now(),
            )
            if self._store.add(note):
                created.append(note)
                self._offer(note)
        return created

    def _recipient(self, audience: Audience, event: DomainEvent) -> str | None:
        learner = event.subject_ref
        if audience is Audience.LEARNER:
            return learner if self._directory.learner_active(learner) else None
        if audience is Audience.GUARDIAN:
            return self._directory.guardian_of(learner)
        teacher = event.refs.get("teacher_ref")
        if not isinstance(teacher, str) or not teacher:
            return None
        return teacher if learner in self._directory.teacher_sees(teacher, [learner]) else None

    def _offer(self, note: Notification) -> None:
        """Hand the stored notification to the delivery channel (the no-op one: nothing leaves
        the platform). A channel failure never undoes the in-app notification."""
        try:
            self.channel.deliver(
                OutboundNotice(
                    notification_id=note.notification_id,
                    recipient_role=note.recipient_role,
                    recipient_ref=note.recipient_ref,
                    kind=note.kind,
                )
            )
        except Exception:  # noqa: BLE001 - delivery is best effort; the in-app copy stands
            _log.warning("notification delivery failed", extra={"kind": note.kind})

    # ------------------------------------------------------------------------------ reading

    def _visible(self, role: str, actor_ref: str, notes: list[Notification]) -> list[Notification]:
        if role == Audience.GUARDIAN.value:
            mine = {
                ref
                for ref in {n.subject_ref for n in notes}
                if self._directory.guardian_of(ref) == actor_ref
            }
            return [n for n in notes if n.subject_ref in mine]
        if role == Audience.TEACHER.value:
            seen = self._directory.teacher_sees(actor_ref, sorted({n.subject_ref for n in notes}))
            return [n for n in notes if n.subject_ref in seen]
        return notes

    def list_for(
        self,
        *,
        role: str,
        actor_ref: str,
        limit: int = DEFAULT_LIST,
        student_ref: str | None = None,
    ) -> dict[str, Any]:
        limit = max(1, min(limit, MAX_LIST))
        if student_ref is not None and self._directory.guardian_of(student_ref) != actor_ref:
            raise not_found("learner not found")  # another family's child: as if it did not exist
        notes = self._visible(role, actor_ref, self._store.for_recipient(role, actor_ref, MAX_LIST))
        if student_ref is not None:
            notes = [n for n in notes if n.subject_ref == student_ref]
        unread = sum(1 for n in notes if not n.read)
        return {"notifications": [n.view() for n in notes[:limit]], "unread": unread}

    def mark_read(self, *, role: str, actor_ref: str, notification_id: str) -> dict[str, Any]:
        """Idempotent: marking an already-read notification answers the same."""
        note = self._store.get(notification_id)
        if (
            note is None
            or note.recipient_role != role
            or note.recipient_ref != actor_ref
            or not self._visible(role, actor_ref, [note])
        ):
            raise not_found("notification not found")
        if note.read_at is None:
            self._store.mark_read(notification_id, self._now())
            note = self._store.get(notification_id) or note
        return note.view()
