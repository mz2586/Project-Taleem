"""ORM models for the records schema (see alembic 0031_academic_records).

``report_card_signature`` — signatures over reporting-context report cards (below).

``academic_document`` — issued transcripts (C2 learning records). ``body`` is the
canonical JSON text the ``content_hash`` covers, stored as text so the exact bytes survive (a JSONB
column would re-serialise them). ``signature`` is the hex Ed25519 signature over the id and hash.
Immutable once written: on PostgreSQL a trigger refuses every UPDATE. ``supersedes`` names the
document it replaces (one successor per document); only one original document exists per learner
and slot (kind, grade, academic year, period).
"""

from __future__ import annotations

from sqlalchemy import Float, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from .base import RECORDS_SCHEMA, RecordsBase


class AcademicDocumentRow(RecordsBase):
    __tablename__ = "academic_document"
    __table_args__ = (
        Index(
            "uq_academic_document_original",
            "student_ref",
            "kind",
            "grade_key",
            "academic_year",
            "period_key",
            unique=True,
            postgresql_where=text("supersedes IS NULL"),
            sqlite_where=text("supersedes IS NULL"),
        ),
        Index("ix_academic_document_student", "student_ref", "issued_at"),
        {"schema": RECORDS_SCHEMA},
    )

    document_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    student_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    grade_key: Mapped[str] = mapped_column(String(16), nullable=False)
    academic_year: Mapped[str] = mapped_column(String(16), nullable=False)
    period_key: Mapped[str] = mapped_column(String(32), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    signature: Mapped[str] = mapped_column(String(128), nullable=False)
    signing_kid: Mapped[str] = mapped_column(String(64), nullable=False)
    signing_alg: Mapped[str] = mapped_column(String(16), nullable=False)
    supersedes: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey(f"{RECORDS_SCHEMA}.academic_document.document_id"),
        nullable=True,
        unique=True,
    )
    issued_at: Mapped[float] = mapped_column(Float, nullable=False)
    requested_by_role: Mapped[str] = mapped_column(String(16), nullable=False)


class ReportCardSignatureRow(RecordsBase):
    """Taleem's signature over a reporting-context report card (``reporting.report_card``). The
    card stays in reporting; this row binds its id and hash to a records key. Immutable (trigger)
    and one per card. No FK across schemas: erasure removes both, each through its own port."""

    __tablename__ = "report_card_signature"
    __table_args__ = (
        Index("ix_report_card_signature_student", "student_ref", "signed_at"),
        {"schema": RECORDS_SCHEMA},
    )

    card_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    signature: Mapped[str] = mapped_column(String(128), nullable=False)
    signing_kid: Mapped[str] = mapped_column(String(64), nullable=False)
    signing_alg: Mapped[str] = mapped_column(String(16), nullable=False)
    signed_at: Mapped[float] = mapped_column(Float, nullable=False)
    grade_key: Mapped[str] = mapped_column(String(16), nullable=False)
    academic_year: Mapped[str] = mapped_column(String(16), nullable=False)
    period_key: Mapped[str] = mapped_column(String(32), nullable=False)
    requested_by_role: Mapped[str] = mapped_column(String(16), nullable=False)
