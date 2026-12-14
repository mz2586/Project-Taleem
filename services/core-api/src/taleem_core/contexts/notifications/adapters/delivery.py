"""Delivery channel adapters. There is exactly one, and it delivers nothing.

``NoOpDeliveryChannel`` exists so the seam for a future SMS / push provider is visible and tested.
It opens no connection, reads no contact details and holds no credentials. No real provider is
approved or configured; do not add one here without the provider, cost and DPA decisions.
"""

from __future__ import annotations

from ..application.ports import DeliveryResult, OutboundNotice


class NoOpDeliveryChannel:
    name = "none"

    def deliver(self, notice: OutboundNotice) -> DeliveryResult:
        return DeliveryResult(
            channel=self.name, sent=False, reason="in-app only: no off-platform channel"
        )
