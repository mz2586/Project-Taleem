"""0025_end_of_grade_exams: a single linear parent, ORM parity, reversible (up/down/up), and a
rollback never deletes a learner's examination sitting or promotion event.

The migration is hand-authored PostgreSQL (jsonb, partial indexes, ``to_regclass``), like every
migration here, so the alembic up/down/up runs are PostgreSQL-gated (``CS_DATABASE_URL``). On
SQLite the same tables are built from the ORM (the unit suite's schema) and created, dropped and
created again, with the CHECKs and the one-open-examination index exercised.
"""

from __future__ import annotations

import importlib.util
import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from taleem_core.contexts.learning.adapters.persistence.models import (
    EXAM_KINDS,
    SITTING_STATUSES,
    ExamSittingRow,
    GradePromotionRow,
)
from taleem_core.contexts.learning.domain.examination import (
    EXAM_KINDS as DOMAIN_KINDS,
)
from taleem_core.contexts.learning.domain.examination import (
    EXAM_PREFIX,
    PROMOTION_PREFIX,
)

PG_URL = os.environ.get("CS_DATABASE_URL")
_pg_only = pytest.mark.skipif(not PG_URL, reason="CS_DATABASE_URL not set (PostgreSQL required)")
_BASE = Path(__file__).resolve().parents[1]
_PARENT = "0024_media_blob"  # on main (coordinator); renumbered at merge if the chain differs
_TABLES = (ExamSittingRow.__table__, GradePromotionRow.__table__)  # type: ignore[attr-defined]


def _cfg() -> object:
    from alembic.config import Config

    cfg = Config(str(_BASE / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BASE / "alembic"))
    return cfg


def _module() -> object:
    path = _BASE / "alembic" / "versions" / "0025_end_of_grade_exams.py"
    spec = importlib.util.spec_from_file_location("m0025", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0025_has_one_parent_and_a_short_revision_id() -> None:
    module = _module()
    assert (module.revision, module.down_revision) == (  # type: ignore[attr-defined]
        "0025_end_of_grade_exams",
        _PARENT,
    )
    assert len(module.revision) <= 32  # type: ignore[attr-defined]
    others = [p.name for p in (_BASE / "alembic" / "versions").glob("*.py")]
    assert sum(1 for n in others if n.startswith("0025_")) == 1


def test_the_migration_matches_the_orm_and_the_domain() -> None:
    module = _module()
    assert module.SITTING_STATUSES == SITTING_STATUSES  # type: ignore[attr-defined]
    assert module.EXAM_KINDS == EXAM_KINDS == DOMAIN_KINDS  # type: ignore[attr-defined]
    assert module.EXAM_PREFIX == EXAM_PREFIX  # type: ignore[attr-defined]
    assert module.PROMOTION_PREFIX == PROMOTION_PREFIX  # type: ignore[attr-defined]
    up = " ".join(module.UPGRADE_STATEMENTS)  # type: ignore[attr-defined]
    down = " ".join(module.DOWNGRADE_STATEMENTS)  # type: ignore[attr-defined]
    for table in _TABLES:
        assert table.schema == "learning"
        assert f"learning.{table.name}" in up and f"learning.{table.name}" in down
        for column in table.columns:
            assert f" {column.name} " in up, (table.name, column.name)
        checks = {c.name for c in table.constraints if c.name and c.name.startswith("ck_")}
        assert checks and all(name in up for name in checks)
    indexes = {i.name: i for i in ExamSittingRow.__table__.indexes}  # type: ignore[attr-defined]
    assert set(indexes) == set(module.INDEXES)  # type: ignore[attr-defined]
    assert indexes["uq_exam_in_progress"].unique
    for name in module.INDEXES:  # type: ignore[attr-defined]
        assert name in up and name in down
    assert "uq_promotion_student_grade" in up


# ------------------------------------------------------------------------- SQLite (ORM)


def _sqlite() -> Engine:
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _attach(conn: object, _record: object) -> None:
        conn.execute("ATTACH DATABASE ':memory:' AS learning")  # type: ignore[attr-defined]

    return engine


_SIT = (
    "INSERT INTO learning.exam_sitting (sitting_id, student_ref, pack_id, grade_key, subject_key, "
    "subject_title, kind, status, items, blueprint, answers, pass_percent, time_limit_s, "
    "started_at, expires_at, lock_version) VALUES (:id, 'stu', 'PK-NCP', 'G4', :subject, '{}', "
    ":kind, :status, '[]', '{}', '{}', 60, 90, 1, 2, 1)"
)


def test_sqlite_create_drop_create_with_checks_and_the_one_open_index() -> None:
    engine = _sqlite()
    with engine.begin() as conn:  # one connection: the attached schema lives on it
        for table in _TABLES:
            table.create(conn)
        assert {"exam_sitting", "grade_promotion"} <= _names_on(conn)
        for table in reversed(_TABLES):
            table.drop(conn)
        assert not {"exam_sitting", "grade_promotion"} & _names_on(conn)
        for table in _TABLES:
            table.create(conn)
        assert {"exam_sitting", "grade_promotion"} <= _names_on(conn)
        args = {"subject": "math", "kind": "end_of_grade", "status": "in_progress"}
        conn.execute(text(_SIT), {"id": f"exs_{uuid.uuid4().hex}", **args})
        for bad in (
            {"id": f"exs_{uuid.uuid4().hex}", **args, "subject": "science"},  # one open at a time
            {"id": f"exs_{uuid.uuid4().hex}", **args, "status": "passedx"},
            {"id": f"exs_{uuid.uuid4().hex}", **args, "status": "failed", "kind": "quiz"},
            {"id": f"xyz_{uuid.uuid4().hex}", **args, "status": "failed"},
        ):
            nested = conn.begin_nested()
            with pytest.raises(IntegrityError):
                conn.execute(text(_SIT), bad)
            nested.rollback()
        conn.execute(text(_SIT), {"id": f"exs_{uuid.uuid4().hex}", **args, "status": "failed"})
        promo = (
            "INSERT INTO learning.grade_promotion (promotion_id, student_ref, pack_id, grade_key, "
            "promoted_at, overall_percent, subjects, unexamined, accredited) VALUES "
            "(:id, 'stu', 'PK-NCP', 'G4', 1, 80, '[]', '[]', :acc)"
        )
        conn.execute(text(promo), {"id": "gpr_1", "acc": False})
        for bad_promo in ({"id": "gpr_2", "acc": False}, {"id": "gpr_3", "acc": True}):
            nested = conn.begin_nested()
            with pytest.raises(IntegrityError):  # one per grade; never accredited
                conn.execute(text(promo), bad_promo)
            nested.rollback()


def _names_on(conn: object) -> set[str]:
    return set(inspect(conn).get_table_names(schema="learning"))  # type: ignore[arg-type]


# --------------------------------------------------------------------- PostgreSQL (alembic)


def _pg_tables() -> set[str]:
    engine = create_engine(PG_URL or "")
    try:
        return set(inspect(engine).get_table_names(schema="learning"))
    finally:
        engine.dispose()


@_pg_only
def test_up_down_up() -> None:
    from alembic import command

    command.upgrade(_cfg(), "head")
    assert {"exam_sitting", "grade_promotion"} <= _pg_tables()
    command.downgrade(_cfg(), _PARENT)
    assert not {"exam_sitting", "grade_promotion"} & _pg_tables()
    command.upgrade(_cfg(), "head")
    assert {"exam_sitting", "grade_promotion"} <= _pg_tables()


@_pg_only
def test_downgrade_refuses_while_a_sitting_exists() -> None:
    from alembic import command

    command.upgrade(_cfg(), "head")
    engine = create_engine(PG_URL or "")
    sid = f"exs_{uuid.uuid4().hex}"
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO learning.exam_sitting (sitting_id, student_ref, pack_id, "
                    "grade_key, subject_key, kind, status, pass_percent, time_limit_s, "
                    "started_at, expires_at) VALUES (:id, 'stu_mig', 'PK-NCP', 'G4', 'math', "
                    "'end_of_grade', 'failed', 60, 90, 1, 2)"
                ),
                {"id": sid},
            )
        with pytest.raises(RuntimeError, match="examination sittings"):
            command.downgrade(_cfg(), _PARENT)
        assert "exam_sitting" in _pg_tables()
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM learning.exam_sitting WHERE student_ref = 'stu_mig'"))
        engine.dispose()
        command.upgrade(_cfg(), "head")
