"""0030_placement: a single linear parent, ORM / domain parity, reversible (up/down/up), and a
rollback never deletes a learner's grade placement.

The PostgreSQL-gated tests apply the migrations, prove ``downgrade`` drops the table and a
re-upgrade restores it, the CHECKs and the one-in-progress index hold, and ``downgrade`` refuses
while a placement exists. Run when ``CS_DATABASE_URL`` is set; skipped otherwise.
"""

from __future__ import annotations

import importlib.util
import os
import uuid
from pathlib import Path
from types import ModuleType

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from taleem_core.contexts.learning.adapters.persistence.models import (
    GRADE_PLACEMENT_MODES,
    GRADE_PLACEMENT_STATUSES,
    GradePlacementRow,
)
from taleem_core.contexts.learning.domain.grade_placement import (
    PLACEMENT_PREFIX,
    PlacementMode,
    RecordStatus,
)

PG_URL = os.environ.get("CS_DATABASE_URL")
_pg_only = pytest.mark.skipif(not PG_URL, reason="CS_DATABASE_URL not set (PostgreSQL required)")
_BASE = Path(__file__).resolve().parents[1]
_PARENT = "0029_offline_packages"


def _cfg() -> object:
    from alembic.config import Config

    cfg = Config(str(_BASE / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BASE / "alembic"))
    return cfg


def _module() -> ModuleType:
    path = _BASE / "alembic" / "versions" / "0030_placement.py"
    spec = importlib.util.spec_from_file_location("m0030", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0030_follows_its_parent() -> None:
    module = _module()
    assert (module.revision, module.down_revision) == ("0030_placement", _PARENT)
    assert len(module.revision) <= 32
    parent = _BASE / "alembic" / "versions" / f"{_PARENT}.py"
    assert f'revision: str = "{_PARENT}"' in parent.read_text(encoding="utf-8")


def test_the_migration_matches_the_orm_and_the_domain() -> None:
    module = _module()
    assert tuple(s.value for s in RecordStatus) == module.STATUSES == GRADE_PLACEMENT_STATUSES
    assert tuple(m.value for m in PlacementMode) == module.MODES == GRADE_PLACEMENT_MODES
    assert module.PREFIX == PLACEMENT_PREFIX
    table = GradePlacementRow.__table__  # type: ignore[attr-defined]
    assert table.schema == "learning" and table.name == "grade_placement"
    up = " ".join(module.UPGRADE_STATEMENTS)
    for column in table.columns:
        assert f" {column.name} " in up, column.name
    indexes = {i.name: i for i in table.indexes}
    assert set(indexes) == set(module.INDEXES)
    assert indexes["uq_grade_placement_in_progress"].unique
    down = " ".join(module.DOWNGRADE_STATEMENTS)
    for name in module.INDEXES:
        assert name in up and name in down
    checks = {c.name for c in table.constraints if c.name and c.name.startswith("ck_")}
    assert checks == {
        "ck_grade_placement_status",
        "ck_grade_placement_mode",
        "ck_grade_placement_ref",
    }
    assert all(name in up for name in checks)


def _tables() -> set[str]:
    engine = create_engine(PG_URL or "")
    try:
        return set(inspect(engine).get_table_names(schema="learning"))
    finally:
        engine.dispose()


_INSERT = (
    "INSERT INTO learning.grade_placement (placement_id, student_ref, pack_id, mode, status, "
    "started_at) VALUES (:id, 'stu_mig', 'PK-NCP', :mode, :status, 1)"
)


@_pg_only
def test_up_down_up() -> None:
    from alembic import command

    command.upgrade(_cfg(), "head")
    assert "grade_placement" in _tables()
    command.downgrade(_cfg(), _PARENT)
    assert "grade_placement" not in _tables()
    command.upgrade(_cfg(), "head")
    assert "grade_placement" in _tables()


@_pg_only
def test_checks_the_in_progress_index_and_the_refused_downgrade() -> None:
    from alembic import command

    command.upgrade(_cfg(), "head")
    engine = create_engine(PG_URL or "")

    def row(prefix: str = PLACEMENT_PREFIX, **kw: str) -> dict[str, str]:
        return {"id": f"{prefix}{uuid.uuid4().hex}", "mode": "standard", **kw}

    try:
        with pytest.raises(IntegrityError), engine.begin() as conn:  # bad status
            conn.execute(text(_INSERT), row(status="paused"))
        with pytest.raises(IntegrityError), engine.begin() as conn:  # bad mode
            conn.execute(text(_INSERT), row(status="completed", mode="written"))
        with pytest.raises(IntegrityError), engine.begin() as conn:  # bad prefix
            conn.execute(text(_INSERT), row("xyz_", status="completed"))
        with engine.begin() as conn:
            conn.execute(text(_INSERT), row(status="in_progress"))
        with pytest.raises(IntegrityError), engine.begin() as conn:  # one in progress per learner
            conn.execute(text(_INSERT), row(status="in_progress"))
        with engine.begin() as conn:  # completed placements are many
            conn.execute(text(_INSERT), row(status="completed"))
            conn.execute(text(_INSERT), row(status="completed", mode="early_years"))
        with pytest.raises(RuntimeError, match="grade placement"):
            command.downgrade(_cfg(), _PARENT)
        with engine.connect() as conn:
            kept = conn.execute(
                text("SELECT count(*) FROM learning.grade_placement WHERE student_ref = 'stu_mig'")
            ).scalar()
        assert kept == 3
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM learning.grade_placement WHERE student_ref = 'stu_mig'"))
    finally:
        engine.dispose()
