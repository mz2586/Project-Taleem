"""0035_envelope_keys: a single linear parent, ORM parity, and — on PostgreSQL — a backfill that
seals existing plaintext rows (evidence snapshots included, past the 0018 trigger), fills the blind
indexes, and a downgrade that opens everything back to plaintext and restores the old schema.

The PostgreSQL-gated tests run when ``CS_DATABASE_URL`` is set. They insert synthetic plaintext
rows at 0034, upgrade, check the stored values, downgrade to 0034, check the plaintext and the
restored constraints, and leave the database at head.
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

from taleem_core.auth.envelope import install_field_cipher, is_blind_index, is_sealed
from taleem_core.contexts.identity.adapters.persistence.models import DataKeyRow

PG_URL = os.environ.get("CS_DATABASE_URL")
_pg_only = pytest.mark.skipif(not PG_URL, reason="CS_DATABASE_URL not set (PostgreSQL required)")
_BASE = Path(__file__).resolve().parents[1]
_PREVIOUS = "0034_notifications"
_WORDS = "synthetic homework words for the migration"


def _cfg() -> object:
    from alembic.config import Config

    cfg = Config(str(_BASE / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BASE / "alembic"))
    return cfg


def _module() -> object:
    path = _BASE / "alembic" / "versions" / "0035_envelope_keys.py"
    spec = importlib.util.spec_from_file_location("m0035", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0035_follows_the_notifications_migration() -> None:
    module = _module()
    assert (module.revision, module.down_revision) == (  # type: ignore[attr-defined]
        "0035_envelope_keys",
        _PREVIOUS,
    )
    assert len(module.revision) <= 32  # type: ignore[attr-defined]


def test_the_migration_creates_every_data_key_column() -> None:
    ddl = _module().UPGRADE_STATEMENTS[0]  # type: ignore[attr-defined]
    for column in DataKeyRow.__table__.columns:
        assert f"\n        {column.name} " in ddl, column.name


@pytest.fixture
def pg() -> Iterator[Engine]:
    from alembic import command

    install_field_cipher(None)
    command.upgrade(_cfg(), "head")
    engine = create_engine(PG_URL or "")
    try:
        yield engine
    finally:
        command.upgrade(_cfg(), "head")
        engine.dispose()


def _seed(engine: Engine) -> dict[str, str]:
    """Plaintext rows as a 0034 database holds them."""
    tag = uuid.uuid4().hex[:10]
    ids = {
        "guardian": f"grd_{tag}",
        "learner": f"stu_{tag}",
        "email": f"mig-{tag}@example.com",
        "sub": f"sub_{tag}",
        "concern": f"sgc_{tag}",
        "note": f"note_{tag}",
    }
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO identity.guardian_account (guardian_ref, email, passphrase_hash, "
                "display_name, family_code, locale, status, failed_attempts, created_at, version) "
                "VALUES (:g, :e, 'x', 'Migration Parent', :fc, 'en', 'active', 0, 1, 1)"
            ),
            {"g": ids["guardian"], "e": ids["email"], "fc": f"M{tag}"[:16]},
        )
        conn.execute(
            text(
                "INSERT INTO identity.learner_account (student_ref, guardian_ref, display_name, "
                "roster_key, pin_hash, grade_band, grade_level, locale, status, failed_attempts, "
                "created_at, known_devices, version) VALUES (:s, :g, 'Migration Child', "
                "'migrationchild', 'x', 'middle', 4, 'en', 'active', 0, 1, '[]', 1)"
            ),
            {"s": ids["learner"], "g": ids["guardian"]},
        )
        conn.execute(
            text(
                "INSERT INTO school.submission (submission_id, organization_id, objective_code, "
                "item_ref, student_ref, text, status, attempt, feedback, submitted_at, created_at, "
                "version, source) VALUES (:id, '', 'OBJ', 'hw-1', :s, :t, 'submitted', 1, "
                "'nice', 1, 1, 1, 'self_paced')"
            ),
            {"id": ids["sub"], "s": ids["learner"], "t": _WORDS},
        )
        conn.execute(
            text(
                "INSERT INTO safeguarding.concern (concern_id, subject_ref, raised_by_ref, "
                "raised_by_role, category, priority, status, created_at, free_text) VALUES "
                "(:id, :s, :s, 'student', 'other', 'T3', 'open', 1, 'a synthetic worry')"
            ),
            {"id": ids["concern"], "s": ids["learner"]},
        )
        conn.execute(
            text(
                "INSERT INTO safeguarding.concern_note (note_id, concern_id, author_ref, body, "
                "created_at) VALUES (:n, :c, 'lead', 'a synthetic note', 2)"
            ),
            {"n": ids["note"], "c": ids["concern"]},
        )
        conn.execute(
            text(
                "INSERT INTO safeguarding.concern_evidence (concern_id, submission_id, text, "
                "attempt, submitted_at, item_ref, objective_code, text_sha256, created_at) "
                "VALUES (:c, :sub, :t, 1, 1, 'hw-1', 'OBJ', :h, 2)"
            ),
            {
                "c": ids["concern"],
                "sub": ids["sub"],
                "t": _WORDS,
                "h": hashlib.sha256(_WORDS.encode()).hexdigest(),
            },
        )
    return ids


def _values(engine: Engine, ids: dict[str, str]) -> dict[str, object]:
    with engine.connect() as conn:
        g = (
            conn.execute(
                text("SELECT * FROM identity.guardian_account WHERE guardian_ref = :g"),
                {"g": ids["guardian"]},
            )
            .mappings()
            .one()
        )
        learner = (
            conn.execute(
                text("SELECT * FROM identity.learner_account WHERE student_ref = :s"),
                {"s": ids["learner"]},
            )
            .mappings()
            .one()
        )
        sub = (
            conn.execute(
                text("SELECT text, feedback FROM school.submission WHERE submission_id = :i"),
                {"i": ids["sub"]},
            )
            .mappings()
            .one()
        )
        concern = conn.execute(
            text("SELECT free_text FROM safeguarding.concern WHERE concern_id = :c"),
            {"c": ids["concern"]},
        ).scalar_one()
        note = conn.execute(
            text("SELECT body FROM safeguarding.concern_note WHERE note_id = :n"),
            {"n": ids["note"]},
        ).scalar_one()
        evidence = conn.execute(
            text("SELECT text FROM safeguarding.concern_evidence WHERE concern_id = :c"),
            {"c": ids["concern"]},
        ).scalar_one()
    return {
        "email": g["email"],
        "email_bidx": g.get("email_bidx"),
        "guardian_name": g["display_name"],
        "learner_name": learner["display_name"],
        "roster_key": learner["roster_key"],
        "text": sub["text"],
        "feedback": sub["feedback"],
        "free_text": concern,
        "note": note,
        "evidence": evidence,
    }


def _cleanup(engine: Engine, ids: dict[str, str]) -> None:
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL taleem.privacy_erasure = 'on'"))
        for sql, key in (
            ("DELETE FROM safeguarding.concern_evidence WHERE concern_id = :v", "concern"),
            ("DELETE FROM safeguarding.concern_note WHERE note_id = :v", "note"),
            ("DELETE FROM safeguarding.concern WHERE concern_id = :v", "concern"),
            ("DELETE FROM school.submission WHERE submission_id = :v", "sub"),
            ("DELETE FROM identity.learner_account WHERE student_ref = :v", "learner"),
            ("DELETE FROM identity.guardian_account WHERE guardian_ref = :v", "guardian"),
        ):
            conn.execute(text(sql), {"v": ids[key]})
        if "data_key" in inspect(conn).get_table_names(schema="identity"):
            conn.execute(
                text("DELETE FROM identity.data_key WHERE subject_ref IN (:g, :s)"),
                {"g": ids["guardian"], "s": ids["learner"]},
            )


@_pg_only
def test_orm_parity(pg: Engine) -> None:
    reflected = {c["name"]: c for c in inspect(pg).get_columns("data_key", schema="identity")}
    orm = {c.name: c for c in DataKeyRow.__table__.columns}
    assert set(reflected) == set(orm)
    for name, column in orm.items():
        assert bool(reflected[name]["nullable"]) == bool(column.nullable), name


@_pg_only
def test_upgrade_seals_and_downgrade_restores(pg: Engine) -> None:
    from alembic import command

    command.downgrade(_cfg(), _PREVIOUS)
    ids = _seed(pg)
    try:
        command.upgrade(_cfg(), "head")
        sealed = _values(pg, ids)
        for column in ("email", "guardian_name", "learner_name", "text", "feedback"):
            assert is_sealed(sealed[column]), column
        for column in ("free_text", "note", "evidence"):
            assert is_sealed(sealed[column]), column
        assert is_blind_index(sealed["email_bidx"]) and is_blind_index(sealed["roster_key"])
        assert _WORDS not in str(sealed) and ids["email"] not in str(sealed)

        # Idempotent: a second backfill changes nothing.
        from sqlalchemy.orm import Session

        from taleem_core.auth.envelope import field_cipher
        from taleem_core.tools.envelope_backfill import backfill

        with Session(bind=pg) as s:
            assert sum(backfill(s, field_cipher(), commit=True).values()) == 0
        assert _values(pg, ids) == sealed

        command.downgrade(_cfg(), _PREVIOUS)
        restored = _values(pg, ids)
        assert restored["email"] == ids["email"] and restored["guardian_name"] == "Migration Parent"
        assert restored["learner_name"] == "Migration Child"
        assert restored["roster_key"] == "migrationchild"
        assert restored["text"] == _WORDS and restored["evidence"] == _WORDS
        assert (
            restored["note"] == "a synthetic note" and restored["free_text"] == "a synthetic worry"
        )
        assert "email_bidx" not in {
            c["name"] for c in inspect(pg).get_columns("guardian_account", schema="identity")
        }
        assert "data_key" not in inspect(pg).get_table_names(schema="identity")
        # The email UNIQUE constraint and the length CHECKs are back.
        with pg.connect() as conn:
            names = set(
                conn.execute(
                    text(
                        "SELECT conname FROM pg_constraint WHERE conname IN ("
                        "'guardian_account_email_key', 'ck_submission_text_bounded', "
                        "'ck_concern_text_bounded', 'ck_concern_note_bounded')"
                    )
                ).scalars()
            )
        assert names == {
            "guardian_account_email_key",
            "ck_submission_text_bounded",
            "ck_concern_text_bounded",
            "ck_concern_note_bounded",
        }
    finally:
        command.upgrade(_cfg(), "head")
        _cleanup(pg, ids)


def test_the_sealed_bound_covers_the_longest_plaintext() -> None:
    from taleem_core.auth.envelope import Sealed

    module = _module()
    # The largest plaintext of each column seals within its bound (4-byte characters, worst case).
    for chars in (500, 1000, 2000):
        ct = Sealed("0" * 32, b"\0" * 12, b"\0" * (4 * chars + 16)).encode()
        assert len(ct) <= module._sealed_length(chars)  # type: ignore[attr-defined]


@_pg_only
def test_the_form_aware_checks_refuse_oversized_and_malformed_values(pg: Engine) -> None:
    from sqlalchemy.exc import IntegrityError

    insert = text(
        "INSERT INTO safeguarding.concern (concern_id, subject_ref, raised_by_ref, raised_by_role, "
        "category, priority, status, created_at, free_text) VALUES "
        "(:id, 'stu_chk', 'stu_chk', 'student', 'other', 'T3', 'open', 1, :t)"
    )
    envelope = "ev1:" + "a" * 32 + ":" + "A" * 16 + ":"
    for bad in (
        "x" * 501,  # plaintext over the original bound
        "ev1:not-an-envelope",  # looks sealed but is not
        envelope + "B" * 3000,  # longer than any 500-character plaintext seals to
    ):
        with pytest.raises(IntegrityError), pg.begin() as conn:
            conn.execute(insert, {"id": f"sgc_{uuid.uuid4().hex}", "t": bad})
    ok = f"sgc_{uuid.uuid4().hex}"
    with pg.begin() as conn:
        conn.execute(insert, {"id": ok, "t": envelope + "B" * 40})
        conn.execute(text("DELETE FROM safeguarding.concern WHERE concern_id = :id"), {"id": ok})
