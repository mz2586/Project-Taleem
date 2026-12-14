"""Retention purge job: delete rows past their configured retention period. Not scheduled.

Nothing calls this automatically. An operator (or, once approved, a scheduler) calls
:func:`run_retention_purge`; it is **dry-run unless both** ``PrivacyConfig.purge_enabled``
(``TALEEM_RETENTION_PURGE_ENABLED=true``) **and** ``dry_run=False`` are given. Every period it
applies comes from configuration (``TALEEM_RETENTION_PERIODS``); with the defaults — every period
unset, pending counsel sign-off (FD-05) and M-Gov approval (doc 57) — it deletes nothing.

Safety rules, per data class:

- **Unset ⇒ skipped.** A class is purged only with a ``RetentionPolicy.purge_period`` (the longest
  period over the default and every market override; unset anywhere ⇒ unset).
- **All stores or none.** If any store holding rows of the class cannot purge it, the class is
  reported ``blocked`` and *no* store is touched for it — never a partial purge.
- **Idempotent.** Each store deletes ``WHERE <timestamp> < cutoff`` (plus its own guards: only
  published outbox events, settled AI usage, expired refresh tokens, never an erasure tombstone),
  so a repeat run with the same clock deletes nothing more.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ....platform import observability
from ..domain.policy import RETENTION_CLASSES, PrivacyConfig
from .ports import LearnerDataPort, RetentionPurgePort


def _purger(port: LearnerDataPort, data_class: str) -> RetentionPurgePort | None:
    if isinstance(port, RetentionPurgePort) and data_class in port.purgeable_classes():
        return port
    return None


def run_retention_purge(
    ports: Sequence[LearnerDataPort],
    config: PrivacyConfig,
    *,
    now: float,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Purge (or, by default, report) every data class past its period. Returns a report."""
    applying = (not dry_run) and config.purge_enabled
    retention = config.retention
    classes: list[dict[str, Any]] = []
    for data_class, description in RETENTION_CLASSES.items():
        row: dict[str, Any] = {"data_class": data_class, "description": description}
        period = retention.purge_period(data_class)
        if period is None:
            classes.append({**row, "status": "skipped: period not set", "rows": {}})
            continue
        cutoff = now - period
        holders = [p for p in ports if p.count_older_than(data_class, cutoff) is not None]
        unable = sorted(p.name for p in holders if _purger(p, data_class) is None)
        if unable:
            classes.append(
                {
                    **row,
                    "period_seconds": period,
                    "cutoff": cutoff,
                    "status": f"blocked: no purge for this class in store(s) {unable}",
                    "rows": {},
                }
            )
            continue
        counts: dict[str, int] = {}
        for port in holders:
            purger = _purger(port, data_class)
            assert purger is not None  # noqa: S101 - established just above
            for table, n in purger.purge_older_than(
                data_class, cutoff, now=now, dry_run=not applying
            ).items():
                counts[f"{port.name}.{table}"] = n
        classes.append(
            {
                **row,
                "period_seconds": period,
                "cutoff": cutoff,
                "status": "purged" if applying else "dry-run: nothing deleted",
                "rows": counts,
            }
        )
    deleted = sum(sum(c["rows"].values()) for c in classes) if applying else 0
    if applying:
        observability.record_event("taleem_privacy_retention_purges_total")
        observability.log_event("retention_purge_completed", rows_deleted=deleted)
    return {
        "generated_at": now,
        "dry_run": not applying,
        "purge_enabled": config.purge_enabled,
        "approval": retention.approval,
        "rows_deleted": deleted,
        "classes": classes,
    }
