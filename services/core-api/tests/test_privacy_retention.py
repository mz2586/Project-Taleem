"""Retention configuration (per data class, per market) and the unscheduled purge job.

Defaults must equal the policy text in ``privacy/domain/policy.py``: every period unset, so the job
deletes nothing. Configured periods purge only when the operator both enables the job and asks for
a non-dry run; a class some store cannot purge is blocked everywhere; erasure tombstones, live
refresh tokens, unpublished outbox events and in-flight AI reservations are never purged; a second
run deletes nothing. Synthetic rows only.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from taleem_core.contexts.identity.adapters.persistence.models import AuditRow, RefreshTokenRow
from taleem_core.contexts.learning.adapters.persistence.models import AIUsageRow, LearningOutboxRow
from taleem_core.contexts.privacy.adapters.identity_data import TOMBSTONE_ACTION
from taleem_core.contexts.privacy.application.retention_job import run_retention_purge
from taleem_core.contexts.privacy.application.service import PrivacyService
from taleem_core.contexts.privacy.domain.policy import (
    RETENTION_CLASSES,
    PolicyError,
    PrivacyConfig,
    RetentionPolicy,
)
from taleem_core.main import create_app
from taleem_core.platform.config import Settings

PG_URL = os.environ.get("CS_DATABASE_URL")
_NOW = 10_000.0  # a synthetic clock far before any real row, so a shared database is safe
_OLD = 100.0
_RECENT = 9_900.0
_PERIOD = 1_000.0  # cutoff = 9_000


def _app(database_url: str = "") -> FastAPI:
    return create_app(Settings(database_url=database_url, kdf_iterations=1_000))


def _svc(app: FastAPI, config: PrivacyConfig) -> PrivacyService:
    base: PrivacyService = app.state.privacy_service
    return PrivacyService(
        base._identity,  # noqa: SLF001 - same stores, a different policy
        base._stores,  # noqa: SLF001
        config,
        clock=lambda: _NOW,
    )


def _all_classes(period: float) -> str:
    purgeable = ("security_audit", "session_credentials", "learning_events", "ai_usage")
    return "{" + ", ".join(f'"{c}": {period}' for c in purgeable) + "}"


def _seed(app: FastAPI) -> dict[str, str]:
    tag = uuid.uuid4().hex[:12]
    ids = {
        "audit_old": f"aud_old_{tag}",
        "audit_tomb": f"aud_tomb_{tag}",
        "audit_new": f"aud_new_{tag}",
        "tok_old_expired": f"tok_oe_{tag}",
        "tok_old_live": f"tok_ol_{tag}",
        "outbox_published": str(uuid.uuid4()),
        "outbox_pending": str(uuid.uuid4()),
        "learner": f"stu_ret_{tag}",
    }

    def audit(event_id: str, at: float, action: str) -> AuditRow:
        return AuditRow(
            event_id=event_id,
            at=at,
            action=action,
            actor_ref="sys_synthetic",
            actor_role="system",
            subject_ref="sys_synthetic",
            correlation_id="",
            detail={},
        )

    def token(token_id: str, expires_at: float) -> RefreshTokenRow:
        return RefreshTokenRow(
            token_id=token_id,
            token_hash="0" * 64,
            subject_ref="sys_synthetic",
            role="guardian",
            device_id="",
            family_id=f"fam_{tag}",
            issued_at=_OLD,
            expires_at=expires_at,
        )

    with app.state.identity_session_factory() as s, s.begin():
        s.add_all(
            [
                audit(ids["audit_old"], _OLD, "signed_in"),
                audit(ids["audit_tomb"], _OLD, TOMBSTONE_ACTION),
                audit(ids["audit_new"], _RECENT, "signed_in"),
                token(ids["tok_old_expired"], expires_at=_OLD + 10),
                token(ids["tok_old_live"], expires_at=_NOW + 10_000),
            ]
        )

    def outbox(row_id: str, published: bool) -> LearningOutboxRow:
        return LearningOutboxRow(
            id=row_id,
            aggregate_type="synthetic",
            aggregate_id=ids["learner"],
            event_type="synthetic.event",
            payload={},
            occurred_at=_OLD,
            published_at=datetime.now(UTC) if published else None,
        )

    def usage(state: str) -> AIUsageRow:
        return AIUsageRow(
            learner_ref=ids["learner"],
            provider="stub",
            tier="light",
            purpose="",
            recorded_at=_OLD,
            state=state,
        )

    with app.state.learning_session_factory() as s, s.begin():
        s.add_all(
            [
                outbox(ids["outbox_published"], published=True),
                outbox(ids["outbox_pending"], published=False),
                usage("settled"),
                usage("reserved"),
            ]
        )
    return ids


def _present(app: FastAPI, ids: dict[str, str]) -> dict[str, Any]:
    with app.state.identity_session_factory() as s:
        audits = set(s.scalars(select(AuditRow.event_id)).all())
        tokens = set(s.scalars(select(RefreshTokenRow.token_id)).all())
    with app.state.learning_session_factory() as s:
        outbox = set(s.scalars(select(LearningOutboxRow.id)).all())
        usage = sorted(
            s.scalars(select(AIUsageRow.state).where(AIUsageRow.learner_ref == ids["learner"]))
        )
    return {
        "audit_old": ids["audit_old"] in audits,
        "audit_tomb": ids["audit_tomb"] in audits,
        "audit_new": ids["audit_new"] in audits,
        "tok_old_expired": ids["tok_old_expired"] in tokens,
        "tok_old_live": ids["tok_old_live"] in tokens,
        "outbox_published": ids["outbox_published"] in outbox,
        "outbox_pending": ids["outbox_pending"] in outbox,
        "usage": usage,
    }


_UNTOUCHED = {
    "audit_old": True,
    "audit_tomb": True,
    "audit_new": True,
    "tok_old_expired": True,
    "tok_old_live": True,
    "outbox_published": True,
    "outbox_pending": True,
    "usage": ["reserved", "settled"],
}


# ------------------------------------------------------------------------------- configuration


def test_defaults_match_the_policy_text_every_period_unset() -> None:
    policy = RetentionPolicy()
    assert all(policy.period(c) is None for c in RETENTION_CLASSES)
    assert all(policy.purge_period(c) is None for c in RETENTION_CLASSES)
    assert "pending counsel sign-off (FD-05)" in policy.approval
    assert "PENDING M-Gov" in policy.approval
    config = PrivacyConfig.from_env({}, production=True)
    assert config.purge_enabled is False
    assert config.retention.describe()["markets"] == {}


def test_market_overrides_and_the_conservative_purge_period() -> None:
    policy = RetentionPolicy.from_json(
        '{"default": {"ai_usage": 100, "security_audit": 50},'
        ' "markets": {"PK-NCP": {"ai_usage": 300}, "XX-TEST": {"security_audit": null}}}'
    )
    assert policy.period("ai_usage") == 100
    assert policy.period("ai_usage", "PK-NCP") == 300
    assert policy.period("ai_usage", "XX-TEST") == 100  # not overridden: inherits the default
    assert policy.period("ai_usage", "unknown-market") == 100
    # Rows carry no market: the longest period wins, and unset anywhere means never purged.
    assert policy.purge_period("ai_usage") == 300
    assert policy.purge_period("security_audit") is None
    assert policy.purge_period("learning_records") is None
    flat = RetentionPolicy.from_json('{"ai_usage": 60}')
    assert flat.period("ai_usage") == 60 and flat.purge_period("ai_usage") == 60


@pytest.mark.parametrize(
    "raw",
    [
        '{"default": {"forever": 1}}',
        '{"markets": {"PK-NCP": {"ai_usage": 0}}}',
        '{"markets": {"PK-NCP": {"ai_usage": true}}}',
        '{"markets": []}',
        '{"default": {}, "extra": {}}',
        '{"markets": {"": {"ai_usage": 5}}}',
        '{"ai_usage": "30d"}',
    ],
)
def test_invalid_retention_configuration_is_refused(raw: str) -> None:
    with pytest.raises(PolicyError):
        RetentionPolicy.from_json(raw)


def test_purge_enabled_only_by_explicit_true() -> None:
    for value, expected in (("true", True), ("TRUE", True), ("1", False), ("yes", False)):
        env = {"TALEEM_RETENTION_PURGE_ENABLED": value}
        assert PrivacyConfig.from_env(env, production=False).purge_enabled is expected


def test_policy_endpoint_reports_markets_and_purge_state() -> None:
    app = _app()
    svc = _svc(
        app,
        PrivacyConfig(
            retention=RetentionPolicy.from_json(
                '{"default": {"ai_usage": 100}, "markets": {"PK-NCP": {"ai_usage": 200}}}'
            )
        ),
    )
    retention = svc.policy()["retention"]
    assert retention["periods_seconds"]["ai_usage"] == 100
    assert retention["markets"]["PK-NCP"]["ai_usage"] == 200
    assert retention["purge_periods_seconds"]["ai_usage"] == 200
    assert retention["purge_enabled"] is False


# ------------------------------------------------------------------------------- the purge job


def test_default_configuration_deletes_nothing_even_when_asked() -> None:
    app = _app()
    ids = _seed(app)
    svc = _svc(app, PrivacyConfig(purge_enabled=True))
    report = svc.retention_purge(dry_run=False)
    assert {c["status"] for c in report["classes"]} == {"skipped: period not set"}
    assert report["rows_deleted"] == 0
    assert _present(app, ids) == _UNTOUCHED


def test_not_enabled_means_dry_run_whatever_the_caller_asks() -> None:
    app = _app()
    ids = _seed(app)
    config = PrivacyConfig(retention=RetentionPolicy.from_json(_all_classes(_PERIOD)))
    report = _svc(app, config).retention_purge(dry_run=False)
    assert report["dry_run"] is True and report["purge_enabled"] is False
    assert report["rows_deleted"] == 0
    rows = {c["data_class"]: c for c in report["classes"]}
    assert rows["security_audit"]["status"] == "dry-run: nothing deleted"
    assert rows["security_audit"]["rows"]["identity.audit_event"] >= 1
    assert _present(app, ids) == _UNTOUCHED


def test_enabled_purge_respects_every_guard_and_is_idempotent() -> None:
    app = _app()
    ids = _seed(app)
    config = PrivacyConfig(
        retention=RetentionPolicy.from_json(_all_classes(_PERIOD)), purge_enabled=True
    )
    svc = _svc(app, config)
    preview = svc.retention_purge()  # the default is still a dry run
    assert preview["dry_run"] is True and _present(app, ids) == _UNTOUCHED

    report = svc.retention_purge(dry_run=False)
    assert report["dry_run"] is False and report["rows_deleted"] >= 4
    assert _present(app, ids) == {
        "audit_old": False,
        "audit_tomb": True,  # an erasure tombstone is retained-set evidence, never age-purged
        "audit_new": True,
        "tok_old_expired": False,
        "tok_old_live": True,  # a live refresh token is never purged
        "outbox_published": False,
        "outbox_pending": True,  # an unpublished event is still owed to its consumers
        "usage": ["reserved"],  # an in-flight reservation is a budget hold
    }
    again = svc.retention_purge(dry_run=False)
    assert again["rows_deleted"] == 0


def test_a_class_some_store_cannot_purge_is_blocked_everywhere() -> None:
    app = _app()
    config = PrivacyConfig(
        retention=RetentionPolicy.from_json('{"learning_records": 1}'), purge_enabled=True
    )
    report = _svc(app, config).retention_purge(dry_run=False)
    row = next(c for c in report["classes"] if c["data_class"] == "learning_records")
    assert row["status"].startswith("blocked:")
    assert "learning" in row["status"] and "records" in row["status"]
    assert row["rows"] == {} and report["rows_deleted"] == 0


def test_job_function_is_usable_without_the_service() -> None:
    app = _app()
    ports = app.state.privacy_service.ports
    report = run_retention_purge(ports, PrivacyConfig(), now=_NOW)
    assert report["dry_run"] is True and report["rows_deleted"] == 0


@pytest.mark.skipif(not PG_URL, reason="CS_DATABASE_URL not set (PostgreSQL required)")
def test_enabled_purge_over_postgres() -> None:
    from alembic import command
    from alembic.config import Config

    base = Path(__file__).resolve().parents[1]
    cfg = Config(str(base / "alembic.ini"))
    cfg.set_main_option("script_location", str(base / "alembic"))
    command.upgrade(cfg, "head")
    app = _app(PG_URL or "")
    try:
        ids = _seed(app)
        config = PrivacyConfig(
            retention=RetentionPolicy.from_json(_all_classes(_PERIOD)), purge_enabled=True
        )
        svc = _svc(app, config)
        svc.retention_purge(dry_run=False)
        present = _present(app, ids)
        assert present["audit_tomb"] and present["tok_old_live"] and present["outbox_pending"]
        assert not present["audit_old"] and not present["outbox_published"]
        assert present["usage"] == ["reserved"]
        assert svc.retention_purge(dry_run=False)["rows_deleted"] == 0
        # Clean the synthetic rows the purge was designed to keep.
        with app.state.identity_session_factory() as s, s.begin():
            for model, key in ((AuditRow, "audit_"), (RefreshTokenRow, "tok_")):
                for name, value in ids.items():
                    if name.startswith(key) and (row := s.get(model, value)) is not None:
                        s.delete(row)
        with app.state.learning_session_factory() as s, s.begin():
            for row in s.scalars(
                select(AIUsageRow).where(AIUsageRow.learner_ref == ids["learner"])
            ).all():
                s.delete(row)
            if (pending := s.get(LearningOutboxRow, ids["outbox_pending"])) is not None:
                s.delete(pending)
    finally:
        for attr in ("identity_session_factory", "learning_session_factory"):
            engine = getattr(app.state, attr).kw.get("bind")
            if engine is not None:
                engine.dispose()
