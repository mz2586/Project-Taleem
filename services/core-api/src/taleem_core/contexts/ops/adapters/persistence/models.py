"""ORM models for ops-context shared state (see alembic 0003_ops and 0032_ops_console).

``kill_switch`` is deliberately tiny and cheap to read on every request: it holds the operator halt
flag in a single row so the control is shared by every instance. ``on_call_shift`` is the
safeguarding on-call roster (staff refs and times only; cancelled, never deleted).
"""

from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import OPS_SCHEMA, OpsBase

KILL_SWITCH_ROW_ID = 1


class KillSwitchRow(OpsBase):
    """The operator halt flag. Exactly one row, enforced by a CHECK constraint."""

    __tablename__ = "kill_switch"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_kill_switch_singleton"),
        {"schema": OPS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    engaged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    changed_at: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)


class OnCallShiftRow(OpsBase):
    """One on-call shift. Never updated except to record a cancellation; never deleted."""

    __tablename__ = "on_call_shift"
    __table_args__ = (
        CheckConstraint("tier IN ('primary', 'backup')", name="ck_on_call_tier"),
        CheckConstraint("ends_at > starts_at", name="ck_on_call_window"),
        Index("ix_on_call_window", "ends_at", "starts_at"),
        {"schema": OPS_SCHEMA},
    )

    shift_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    staff_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    tier: Mapped[str] = mapped_column(String(16), nullable=False)
    starts_at: Mapped[float] = mapped_column(Float, nullable=False)
    ends_at: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    cancelled_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    cancelled_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
