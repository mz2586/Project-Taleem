"""Durable per-learner AI usage ledger (migration 0007) — contract, retention, cross-instance quota.

The same contract is asserted for the in-memory ledger (dev/test) and the SQL ledger (production):
per-learner and per-period aggregates, an operator view across learners, and ``purge_older_than``
for the future retention schedule. The table holds counts and a pseudonymous ref only — no text.
PostgreSQL-gated tests prove the migration is reversible and that two app instances enforce ONE
quota for the same learner.
"""

from __future__ import annotations

import itertools
import os
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from taleem_core.auth.jwt_verifier import sign_hs256
from taleem_core.contexts.identity.domain.consent import ConsentEvidence, ConsentScope
from taleem_core.contexts.learning.adapters.persistence.ai_usage_ledger import (
    SqlLearnerUsageLedger,
    lock_bucket,
)
from taleem_core.contexts.learning.adapters.persistence.base import (
    LearningBase,
    create_learning_engine,
    create_learning_session_factory,
)
from taleem_core.contexts.learning.adapters.persistence.models import (
    AI_USAGE_LOCK_BUCKETS,
    AIUsageRow,
)
from taleem_core.contexts.learning.domain.ai_teacher_gate import GENERATIVE_FLAG
from taleem_core.main import create_app
from taleem_core.platform.config import Settings
from taleem_core.ports.llm import (
    LEARNER_QUOTA_EXHAUSTED,
    PLATFORM_SPEND_CAP_EXHAUSTED,
    InMemoryCostLedger,
    LearnerQuota,
    LearnerUsageLedger,
    ReservationOutcome,
    Tier,
    UsageRecord,
    UsageSummary,
)
from taleem_core.vertical_slice.fractions_lesson import OBJECTIVE_CODE

PG_URL = os.environ.get("CS_DATABASE_URL")
_pg_only = pytest.mark.skipif(not PG_URL, reason="CS_DATABASE_URL not set (PostgreSQL required)")
_SECRET = "dev-only-not-secret"  # noqa: S105 (local-env dev secret)


def _sqlite_ledger() -> SqlLearnerUsageLedger:
    engine = create_learning_engine("sqlite://")
    LearningBase.metadata.create_all(engine)
    return SqlLearnerUsageLedger(create_learning_session_factory(engine))


@pytest.fixture(params=["memory", "sql"])
def ledger(request: pytest.FixtureRequest) -> LearnerUsageLedger:
    return InMemoryCostLedger() if request.param == "memory" else _sqlite_ledger()


def _rec(ref: str, at: float, tokens: int = 5, cost: int = 0) -> UsageRecord:
    return UsageRecord("stub", Tier.LIGHT, tokens, 1, cost, "ai_teacher.rephrase", ref, at)


def test_ledger_contract_per_learner_and_period(ledger: LearnerUsageLedger) -> None:
    for ref, at, tokens, cost in (("a", 10.0, 5, 1), ("a", 90_000.0, 7, 2), ("b", 20.0, 11, 3)):
        ledger.record(_rec(ref, at, tokens, cost))
    assert ledger.usage_for("a") == UsageSummary(calls=2, tokens=14, cost_micros=3)
    assert ledger.usage_for("a", since=0, until=86_400) == UsageSummary(1, 6, 1)
    assert ledger.usage_for("a", since=86_400) == UsageSummary(1, 8, 2)
    assert ledger.usage_for("nobody") == UsageSummary(0, 0, 0)
    assert ledger.by_learner(until=86_400) == {
        "a": UsageSummary(1, 6, 1),
        "b": UsageSummary(1, 12, 3),
    }


def test_purge_older_than_supports_a_retention_schedule(ledger: LearnerUsageLedger) -> None:
    for at in (1.0, 2.0, 100.0):
        ledger.record(_rec("a", at))
    assert ledger.purge_older_than(50.0) == 2
    assert ledger.usage_for("a").calls == 1
    assert ledger.purge_older_than(50.0) == 0


def test_ledger_rows_hold_counts_and_a_pseudonymous_ref_only() -> None:
    columns = {c.name for c in AIUsageRow.__table__.columns}
    assert columns == {
        "id",
        "learner_ref",
        "provider",
        "tier",
        "purpose",
        "prompt_tokens",
        "completion_tokens",
        "cost_micros",
        "recorded_at",
        "state",  # migration 0023: reserved | settled
    }
    assert not any(word in c for c in columns for word in ("text", "prompt_text", "output", "name"))


def test_default_sqlite_app_uses_the_in_memory_ledger() -> None:
    app = create_app(Settings(database_url=""))
    assert isinstance(app.state.ai_cost_ledger, InMemoryCostLedger)


# ---------------------------------------------------------------- PostgreSQL-gated


def _alembic_config() -> Any:
    from alembic.config import Config

    base = Path(__file__).resolve().parents[1]
    cfg = Config(str(base / "alembic.ini"))
    cfg.set_main_option("script_location", str(base / "alembic"))
    return cfg


def _has_table() -> bool:
    engine = create_learning_engine(PG_URL or "")
    try:
        return "ai_usage_ledger" in inspect(engine).get_table_names(schema="learning")
    finally:
        engine.dispose()


@_pg_only
def test_migration_0007_is_reversible() -> None:
    from alembic import command

    cfg = _alembic_config()
    command.upgrade(cfg, "head")
    try:
        assert _has_table()
        command.downgrade(cfg, "0006_rate_limit")
        assert not _has_table()
        command.upgrade(cfg, "head")
        assert _has_table()
    finally:
        command.upgrade(cfg, "head")


@_pg_only
def test_two_ledgers_on_separate_engines_see_the_same_usage() -> None:
    from alembic import command

    command.upgrade(_alembic_config(), "head")
    engines = [create_learning_engine(PG_URL or "") for _ in range(2)]
    try:
        a, b = (SqlLearnerUsageLedger(create_learning_session_factory(e)) for e in engines)
        ref = f"stu-{uuid.uuid4().hex[:10]}"
        a.record(_rec(ref, 1_000.0, tokens=3))
        b.record(_rec(ref, 1_001.0, tokens=4))
        assert a.usage_for(ref) == b.usage_for(ref) == UsageSummary(2, 9, 0)
        assert b.purge_older_than(1_000.5) >= 1
        assert a.usage_for(ref).calls == 1
    finally:
        for e in engines:
            e.dispose()


def _auth(sub: str) -> dict[str, str]:
    exp = int(time.time()) + 3600
    token = sign_hs256({"sub": sub, "role": "student", "exp": exp}, _SECRET)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def pg_apps() -> Iterator[tuple[FastAPI, FastAPI]]:
    from alembic import command

    cfg = _alembic_config()
    command.downgrade(cfg, "base")  # a clean schema: the lesson is published exactly once below
    command.upgrade(cfg, "head")
    settings = Settings(
        database_url=PG_URL or "",
        kdf_iterations=1_000,
        enabled_flags_csv=GENERATIVE_FLAG,
        ai_provider="stub",
        ai_learner_daily_calls=2,
    )
    yield create_app(settings), create_app(settings)


@_pg_only
def test_quota_is_enforced_once_across_two_app_instances(pg_apps: tuple[FastAPI, FastAPI]) -> None:
    from tests.test_ai_teacher import _publish_fractions

    app_a, app_b = pg_apps
    assert isinstance(app_a.state.ai_cost_ledger, SqlLearnerUsageLedger)
    _publish_fractions(app_a)

    identity = app_a.state.identity_service
    guardian = identity.register_guardian(
        email=f"quota-{uuid.uuid4().hex[:8]}@example.org",
        passphrase="a-guardian-passphrase",  # noqa: S106 (test fixture)
        display_name="Amina",
    )["guardian"]["guardian_ref"]
    student = identity.enrol_learner(guardian_ref=guardian, display_name="Sara", pin="4826")[
        "student_ref"
    ]
    identity.grant_consent(
        guardian_ref=guardian,
        student_ref=student,
        scopes={ConsentScope.LEARNING_DATA, ConsentScope.AI_TEACHING},
        evidence=ConsentEvidence(attestation="test"),
    )

    def explain(app: FastAPI) -> dict[str, Any]:
        client = TestClient(app)
        h = _auth(student)
        sid = client.post("/v1/learning/sessions", json={"student_ref": student}, headers=h).json()[
            "session_id"
        ]
        r = client.post(
            f"/v1/learning/sessions/{sid}:explain",
            json={"objective_code": OBJECTIVE_CODE, "locale": "en"},
            headers=h,
        )
        assert r.status_code == 200, r.text
        body: dict[str, Any] = r.json()
        return body

    first, second, third = explain(app_a), explain(app_b), explain(app_a)
    assert first["generation"]["status"] == "accepted"
    assert second["generation"]["status"] == "accepted"
    # The quota (2/day) was spent across BOTH instances: the third call is templated, not an error.
    assert "generation" not in third
    assert app_b.state.ai_cost_ledger.usage_for(student).calls == 2


# ---------------------------------------------------------------- reservations (migration 0023)

_DAY = 86_400.0


def _estimate(ref: str, at: float = 1_000.0, cost: int = 100) -> UsageRecord:
    return UsageRecord("reservation", Tier.STANDARD, 70, 30, cost, "ai_teacher.rephrase", ref, at)


def test_a_reservation_counts_at_once_then_settles_to_the_real_usage(
    ledger: LearnerUsageLedger,
) -> None:
    quota = LearnerQuota(max_calls=5, max_tokens=10_000)
    held = ledger.reserve(_estimate("a"), quota=quota, platform_daily_cost_cap_micros=None)
    assert held.granted and held.reservation_id is not None
    assert ledger.usage_for("a") == UsageSummary(calls=1, tokens=100, cost_micros=100)
    ledger.settle(held.reservation_id, _rec("a", 1_000.0, tokens=5, cost=7))
    assert ledger.usage_for("a") == UsageSummary(calls=1, tokens=6, cost_micros=7)
    ledger.release(held.reservation_id)  # a settled reservation is never released
    assert ledger.usage_for("a").calls == 1


def test_a_released_reservation_leaves_nothing(ledger: LearnerUsageLedger) -> None:
    held = ledger.reserve(_estimate("a"), quota=None, platform_daily_cost_cap_micros=None)
    assert held.reservation_id is not None
    ledger.release(held.reservation_id)
    ledger.release(held.reservation_id)  # idempotent
    assert ledger.usage_for("a") == UsageSummary(0, 0, 0)


def test_reserve_refuses_an_exhausted_learner_and_an_exhausted_platform(
    ledger: LearnerUsageLedger,
) -> None:
    quota = LearnerQuota(max_calls=1, max_tokens=10_000)
    assert ledger.reserve(_estimate("a"), quota=quota, platform_daily_cost_cap_micros=None).granted
    # An OPEN reservation already counts: a second call for the same learner is refused.
    again = ledger.reserve(_estimate("a"), quota=quota, platform_daily_cost_cap_micros=None)
    assert again == ReservationOutcome(None, LEARNER_QUOTA_EXHAUSTED)
    # The platform cap is the UTC day's cost over every learner (open reservations included).
    capped = ledger.reserve(_estimate("b"), quota=quota, platform_daily_cost_cap_micros=100)
    assert capped == ReservationOutcome(None, PLATFORM_SPEND_CAP_EXHAUSTED)
    assert ledger.reserve(_estimate("b"), quota=quota, platform_daily_cost_cap_micros=101).granted
    # A new UTC day starts a new platform window.
    tomorrow = _estimate("c", at=1_000.0 + _DAY)
    assert ledger.reserve(tomorrow, quota=quota, platform_daily_cost_cap_micros=100).granted
    assert ledger.platform_usage(since=0, until=_DAY) == UsageSummary(2, 200, 200)


def _file_ledger(tmp_path: Path) -> SqlLearnerUsageLedger:
    engine = create_learning_engine(f"sqlite:///{tmp_path / 'ledger.db'}")
    LearningBase.metadata.create_all(engine)
    return SqlLearnerUsageLedger(create_learning_session_factory(engine))


def _race(reserve: Callable[[], ReservationOutcome], threads: int) -> list[ReservationOutcome]:
    """Run ``reserve()`` on ``threads`` threads released at the same instant."""
    start = threading.Barrier(threads)
    results: list[ReservationOutcome] = []
    lock = threading.Lock()

    def worker() -> None:
        start.wait()
        outcome = reserve()
        with lock:
            results.append(outcome)

    pool = [threading.Thread(target=worker) for _ in range(threads)]
    for t in pool:
        t.start()
    for t in pool:
        t.join(timeout=60)
    assert len(results) == threads
    return results


@pytest.mark.parametrize("kind", ["memory", "sqlite-file"])
def test_concurrent_reservations_never_overshoot_the_quota(kind: str, tmp_path: Path) -> None:
    # Before migration 0023, N racing requests could each pass the quota check before any of them
    # recorded its usage (overshoot N-1). Each thread here has its own connection (file SQLite).
    ledger: LearnerUsageLedger = (
        InMemoryCostLedger() if kind == "memory" else _file_ledger(tmp_path)
    )
    quota = LearnerQuota(max_calls=3, max_tokens=1_000_000)
    outcomes = _race(
        lambda: ledger.reserve(
            _estimate("racer"), quota=quota, platform_daily_cost_cap_micros=None
        ),
        threads=12,
    )
    assert sum(o.granted for o in outcomes) == 3
    assert {o.denied for o in outcomes if not o.granted} == {LEARNER_QUOTA_EXHAUSTED}
    assert ledger.usage_for("racer").calls == 3


def test_lock_stripes_match_the_migration() -> None:
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "alembic/versions/0023_ai_usage_reservations.py"
    spec = importlib.util.spec_from_file_location("m0023", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.LOCK_BUCKETS == AI_USAGE_LOCK_BUCKETS
    assert module.down_revision == "0022_concern_open_per_submission"
    stripes = {lock_bucket(f"stu-{i}") for i in range(4_000)}
    assert stripes == set(range(AI_USAGE_LOCK_BUCKETS))  # every seeded row is used
    assert lock_bucket("stu-1") == 146  # sha256-based: the same stripe on every instance


def _has_reservation_schema() -> bool:
    engine = create_learning_engine(PG_URL or "")
    try:
        inspector = inspect(engine)
        columns = {c["name"] for c in inspector.get_columns("ai_usage_ledger", schema="learning")}
        tables = inspector.get_table_names(schema="learning")
        return "ai_usage_lock" in tables and "state" in columns
    finally:
        engine.dispose()


@_pg_only
def test_migration_0023_is_reversible() -> None:
    from alembic import command

    cfg = _alembic_config()
    command.upgrade(cfg, "head")
    try:
        assert _has_reservation_schema()
        command.downgrade(cfg, "0022_concern_open_per_submission")
        assert not _has_reservation_schema()
        command.upgrade(cfg, "head")
        assert _has_reservation_schema()
    finally:
        command.upgrade(cfg, "head")


@_pg_only
def test_concurrent_reservations_across_engines_never_overshoot_on_postgres() -> None:
    # Two engines stand in for two app instances; every thread reserves through its own pooled
    # connection. The row lock on the learner's stripe serialises the check and the insert.
    from alembic import command

    command.upgrade(_alembic_config(), "head")
    engines = [create_learning_engine(PG_URL or "") for _ in range(2)]
    try:
        ledgers = [SqlLearnerUsageLedger(create_learning_session_factory(e)) for e in engines]
        ref = f"stu-{uuid.uuid4().hex[:10]}"
        quota = LearnerQuota(max_calls=3, max_tokens=1_000_000)
        turn = itertools.count()
        now = time.time()

        def reserve() -> ReservationOutcome:
            ledger = ledgers[next(turn) % 2]
            return ledger.reserve(
                _estimate(ref, at=now), quota=quota, platform_daily_cost_cap_micros=None
            )

        outcomes = _race(reserve, threads=10)
        assert sum(o.granted for o in outcomes) == 3
        assert ledgers[1].usage_for(ref).calls == 3
    finally:
        for e in engines:
            e.dispose()
