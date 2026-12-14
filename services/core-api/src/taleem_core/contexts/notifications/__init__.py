"""Notifications context: the IN-APP notification channel (NOTIFICATIONS_CONTRACT).

Domain events from other contexts (homework assigned / marked / returned / submitted, report card
issued, unit check finished, examination finished, grade promoted) become one stored notification
per recipient — the learner, their guardian, or the class teacher. Each recipient reads and marks
read only their own notifications.

What a notification may say is fixed here, not by the producer:

- a ``kind`` from a closed list and a few ``params`` from a per-kind, per-audience allowlist
  (references, codes, dates, flags). **No free text** — no learner answer, no teacher feedback,
  no message body. Clients render the words from ``kind`` in the reader's language.
- **Safeguarding never notifies.** No safeguarding event maps to a notification, and the event sink
  refuses any ``safeguarding.*`` event outright: the safeguarding process owns every contact with
  a family about a concern.
- **Child-facing notifications are minimal**: a learner's copy carries fewer params than the
  guardian's (no scores, no pass / fail), and the client words them gently.

There is **no off-platform delivery**. ``application/ports.py`` declares a ``DeliveryChannel`` port
for a future SMS / push provider; the only adapter is ``NoOpDeliveryChannel``, which sends nothing.
No provider is approved, configured or reachable from this code.

Other contexts are reached only through ``application/ports.py``, wired in ``main.py``.
"""
