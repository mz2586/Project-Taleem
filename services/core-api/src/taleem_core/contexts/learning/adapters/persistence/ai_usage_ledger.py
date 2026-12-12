"""Durable, shared per-learner AI usage ledger (``learning.ai_usage_ledger``, migrations 0007/0023).

Implements the ``LearnerUsageLedger`` port in SQL so the AI Teacher's per-learner quota and the
platform's daily spend cap hold across every instance and survive restarts. Each gateway call is
one row of counts — provider, tier, tokens, cost — attributed to the learner's pseudonymous
``student_ref``. No prompt or output text is ever stored. ``purge_older_than`` is the hook for the
future retention schedule.

Quota semantics across instances (migration 0023): before a call, ``reserve`` takes a row lock on
the learner's stripe of ``learning.ai_usage_lock`` (a conditional UPDATE; no learner data in that
table), re-reads the learner's usage for the period *including open reservations*, and inserts a
``reserved`` row carrying the call's estimated tokens and cost — all in one transaction. A second
instance reserving for the same learner waits on the row lock, then sees the first reservation, so
N concurrent instances can no longer each pass the check on the same remaining budget. After the
call, ``settle`` replaces the estimate with the real ``usage``; ``release`` deletes it when nothing
was billed. On SQLite (tests) the first UPDATE takes the database write lock, which serialises the
same way.

The platform's daily spend cap is checked inside the same transaction, but only learners in the
same stripe are serialised against each other: concurrent calls for learners in different stripes
can overshoot the platform cap by at most their in-flight reservations (each the worst-case
estimate of one call). The cap is a coarse budget guard; the per-learner quota is exact.
"""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.sql import Select

from .....ports.llm import (
    LEARNER_QUOTA_EXHAUSTED,
    PLATFORM_SPEND_CAP_EXHAUSTED,
    LearnerQuota,
    ReservationOutcome,
    UsageRecord,
    UsageSummary,
    utc_day_start,
)
from .models import AI_USAGE_LOCK_BUCKETS, AIUsageLockRow, AIUsageRow

RESERVED = "reserved"
SETTLED = "settled"


def lock_bucket(learner_ref: str) -> int:
    """The learner's lock stripe: a stable hash, so every instance picks the same row."""
    digest = hashlib.sha256(learner_ref.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % AI_USAGE_LOCK_BUCKETS


def _totals() -> tuple[Any, Any, Any]:
    return (
        func.count(AIUsageRow.id),
        func.coalesce(func.sum(AIUsageRow.prompt_tokens + AIUsageRow.completion_tokens), 0),
        func.coalesce(func.sum(AIUsageRow.cost_micros), 0),
    )


def _window(stmt: Select[Any], since: float, until: float | None) -> Select[Any]:
    stmt = stmt.where(AIUsageRow.recorded_at >= since)
    if until is not None:
        stmt = stmt.where(AIUsageRow.recorded_at < until)
    return stmt


def _summary(row: Any) -> UsageSummary:
    calls, tokens, cost = row
    return UsageSummary(calls=int(calls), tokens=int(tokens), cost_micros=int(cost))


class SqlLearnerUsageLedger:
    """``LearnerUsageLedger`` over the learning schema. Each method is its own short transaction."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    @staticmethod
    def _row(usage: UsageRecord, state: str) -> AIUsageRow:
        return AIUsageRow(
            learner_ref=usage.learner_ref,
            provider=usage.provider[:64],
            tier=usage.tier.value,
            purpose=usage.purpose[:64],
            prompt_tokens=max(0, usage.prompt_tokens),
            completion_tokens=max(0, usage.completion_tokens),
            cost_micros=max(0, usage.cost_micros),
            recorded_at=usage.recorded_at,
            state=state,
        )

    def record(self, usage: UsageRecord) -> None:
        with self._sf() as session:
            session.add(self._row(usage, SETTLED))
            session.commit()

    # ------------------------------------------------------------------ reservations

    @staticmethod
    def _lock(session: Session, bucket: int) -> None:
        """Take the stripe's row lock (PostgreSQL) / the write lock (SQLite) until commit."""
        bump = (
            update(AIUsageLockRow)
            .where(AIUsageLockRow.bucket == bucket)
            .values(reservations=AIUsageLockRow.reservations + 1)
        )
        if getattr(session.execute(bump), "rowcount", 0):
            return
        # Migration 0023 seeds every stripe; a schema built by ``create_all`` (tests) does not.
        dialect = session.get_bind().dialect.name
        seed: Any
        if dialect == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            seed = pg_insert(AIUsageLockRow).on_conflict_do_nothing(index_elements=["bucket"])
        elif dialect == "sqlite":
            from sqlalchemy.dialects.sqlite import insert as sqlite_insert

            seed = sqlite_insert(AIUsageLockRow).on_conflict_do_nothing(index_elements=["bucket"])
        else:  # pragma: no cover - only PostgreSQL and SQLite are supported
            seed = insert(AIUsageLockRow)
        session.execute(seed.values(bucket=bucket, reservations=0))
        session.execute(bump)

    def reserve(
        self,
        estimate: UsageRecord,
        *,
        quota: LearnerQuota | None,
        platform_daily_cost_cap_micros: int | None,
    ) -> ReservationOutcome:
        now = estimate.recorded_at
        with self._sf() as session:
            self._lock(session, lock_bucket(estimate.learner_ref))
            if quota is not None:
                learner = select(*_totals()).where(AIUsageRow.learner_ref == estimate.learner_ref)
                used = _summary(
                    session.execute(_window(learner, quota.period_start(now), None)).one()
                )
                if quota.exhausted(used):
                    session.rollback()
                    return ReservationOutcome(None, LEARNER_QUOTA_EXHAUSTED)
            if platform_daily_cost_cap_micros is not None:
                platform = _window(select(*_totals()), utc_day_start(now), None)
                spent = _summary(session.execute(platform).one()).cost_micros
                if spent >= platform_daily_cost_cap_micros:
                    session.rollback()
                    return ReservationOutcome(None, PLATFORM_SPEND_CAP_EXHAUSTED)
            row = self._row(estimate, RESERVED)
            session.add(row)
            session.flush()
            reservation_id = int(row.id)
            session.commit()
        return ReservationOutcome(reservation_id)

    def settle(self, reservation_id: int, actual: UsageRecord) -> None:
        values = {
            "provider": actual.provider[:64],
            "tier": actual.tier.value,
            "purpose": actual.purpose[:64],
            "prompt_tokens": max(0, actual.prompt_tokens),
            "completion_tokens": max(0, actual.completion_tokens),
            "cost_micros": max(0, actual.cost_micros),
            "state": SETTLED,
        }
        with self._sf() as session:
            result = session.execute(
                update(AIUsageRow)
                .where(AIUsageRow.id == reservation_id, AIUsageRow.state == RESERVED)
                .values(**values)
            )
            if not getattr(result, "rowcount", 0):
                # The reservation is gone (purged, or already settled): the call still happened
                # and was billed, so it is recorded rather than lost.
                session.add(self._row(actual, SETTLED))
            session.commit()

    def release(self, reservation_id: int) -> None:
        with self._sf() as session:
            session.execute(
                delete(AIUsageRow).where(
                    AIUsageRow.id == reservation_id, AIUsageRow.state == RESERVED
                )
            )
            session.commit()

    # ------------------------------------------------------------------ aggregates

    def usage_for(
        self, learner_ref: str, *, since: float = 0.0, until: float | None = None
    ) -> UsageSummary:
        stmt = _window(
            select(*_totals()).where(AIUsageRow.learner_ref == learner_ref), since, until
        )
        with self._sf() as session:
            return _summary(session.execute(stmt).one())

    def platform_usage(self, *, since: float = 0.0, until: float | None = None) -> UsageSummary:
        stmt = _window(select(*_totals()), since, until)
        with self._sf() as session:
            return _summary(session.execute(stmt).one())

    def by_learner(
        self, *, since: float = 0.0, until: float | None = None
    ) -> dict[str, UsageSummary]:
        stmt = _window(select(AIUsageRow.learner_ref, *_totals()), since, until)
        stmt = stmt.group_by(AIUsageRow.learner_ref).order_by(AIUsageRow.learner_ref)
        with self._sf() as session:
            rows = session.execute(stmt).all()
        return {str(ref): _summary((c, t, m)) for ref, c, t, m in rows}

    def purge_older_than(self, cutoff: float) -> int:
        with self._sf() as session:
            result = session.execute(delete(AIUsageRow).where(AIUsageRow.recorded_at < cutoff))
            session.commit()
        return int(getattr(result, "rowcount", 0) or 0)
