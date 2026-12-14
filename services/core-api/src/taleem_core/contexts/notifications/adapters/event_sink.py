"""The ``DomainEventSink`` other contexts emit into: hands each event to the notification service.

It never raises: a producer's write has already committed, and a notification that could not be
created must not turn that success into an error. Failures are logged with the event type only.
Safeguarding events are refused here as well as in the service (defence in depth).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from ....ports.domain_events import DomainEvent
from ..domain.notification import is_forbidden_event

_log = logging.getLogger("taleem.notifications")


class NotificationEventSink:
    def __init__(self, handle: Callable[[DomainEvent], object]) -> None:
        self._handle = handle

    def emit(self, event: DomainEvent) -> None:
        if is_forbidden_event(event.type):
            return
        try:
            self._handle(event)
        except Exception:  # noqa: BLE001 - never fail the producer's committed write
            _log.warning("notification not created", extra={"event_type": event.type})
