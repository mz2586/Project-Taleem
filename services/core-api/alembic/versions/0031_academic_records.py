"""records schema: Taleem signatures over report cards, and signed immutable transcripts

Revision ID: 0031_academic_records
Revises: 0030_placement
Create Date: 2026-12-12

ACADEMIC_RECORDS_CONTRACT.md. Chained after ``0030_placement`` (main head at integration).

- ``records.report_card_signature`` — Taleem's Ed25519 signature over a reporting-context report
  card's id and SHA-256 hash (the card stays in ``reporting.report_card``; records is not a second
  report-card implementation). One per card, immutable (trigger). No FK across schemas.

- ``records.academic_document`` — C2 learning records. Pseudonymous ``student_ref`` only. ``body``
  (issued transcripts) is the canonical JSON text, ``content_hash`` the SHA-256 (lower-case hex) of exactly that text
  (``text``, not ``jsonb``, so the hashed bytes are stored unchanged), and ``signature`` the hex
  Ed25519 signature over the document id and hash (``signing_kid`` names the key). A document is
  **immutable**: a trigger refuses every UPDATE. A fresh issue for the same slot (kind, grade,
  academic year, period) is a new row whose ``supersedes`` names the old one (one successor per
  document, never itself); only one *original* document exists per learner and slot (partial
  unique index). A transcript has ``grade_key = academic_year = period_key = ''`` (never NULL, so
  the index holds). Exported and erased with the learner by the privacy context.

Reversible, but ``downgrade`` **refuses** while any document exists: an issued record is something
a guardian was given and may have shown to someone, and a schema rollback must never silently
destroy it. Export (and, if appropriate, erase through the privacy flow) first.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0031_academic_records"
down_revision: str | None = "0030_placement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = ("transcript",)
REQUESTER_ROLES = ("student", "guardian", "system")
DOC_PREFIX = "acr_"


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


UPGRADE_STATEMENTS: tuple[str, ...] = (
    "CREATE SCHEMA IF NOT EXISTS records",
    f"""
    CREATE TABLE records.academic_document (
        document_id       varchar(64) PRIMARY KEY,
        kind              varchar(16) NOT NULL,
        student_ref       varchar(64) NOT NULL,
        grade_key         varchar(16) NOT NULL,
        academic_year     varchar(16) NOT NULL,
        period_key        varchar(32) NOT NULL,
        body              text NOT NULL,
        content_hash      varchar(64) NOT NULL,
        signature         varchar(128) NOT NULL,
        signing_kid       varchar(64) NOT NULL,
        signing_alg       varchar(16) NOT NULL,
        supersedes        varchar(64) UNIQUE REFERENCES records.academic_document (document_id),
        issued_at         double precision NOT NULL,
        requested_by_role varchar(16) NOT NULL,
        CONSTRAINT ck_academic_document_ref CHECK (left(document_id, 4) = '{DOC_PREFIX}'),
        CONSTRAINT ck_academic_document_kind CHECK (kind IN ({_in(KINDS)})),
        CONSTRAINT ck_academic_document_slot
            CHECK (grade_key = '' AND academic_year = '' AND period_key = ''),
        CONSTRAINT ck_academic_document_hash CHECK (content_hash ~ '^[0-9a-f]{{64}}$'),
        CONSTRAINT ck_academic_document_signature CHECK (signature ~ '^[0-9a-f]{{128}}$'),
        CONSTRAINT ck_academic_document_alg CHECK (signing_alg = 'EdDSA'),
        CONSTRAINT ck_academic_document_body CHECK (char_length(body) > 0),
        CONSTRAINT ck_academic_document_not_self
            CHECK (supersedes IS NULL OR supersedes <> document_id),
        CONSTRAINT ck_academic_document_role
            CHECK (requested_by_role IN ({_in(REQUESTER_ROLES)}))
    )
    """,
    "CREATE UNIQUE INDEX uq_academic_document_original "
    "ON records.academic_document (student_ref, kind, grade_key, academic_year, period_key) "
    "WHERE supersedes IS NULL",
    "CREATE INDEX ix_academic_document_student "
    "ON records.academic_document (student_ref, issued_at)",
    """
    CREATE FUNCTION records.academic_document_immutable() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION '% is immutable: issue a superseding record', TG_TABLE_NAME;
    END
    $$
    """,
    "CREATE TRIGGER trg_academic_document_immutable BEFORE UPDATE ON records.academic_document "
    "FOR EACH ROW EXECUTE FUNCTION records.academic_document_immutable()",
    f"""
    CREATE TABLE records.report_card_signature (
        card_id           varchar(64) PRIMARY KEY,
        student_ref       varchar(64) NOT NULL,
        content_hash      varchar(64) NOT NULL,
        signature         varchar(128) NOT NULL,
        signing_kid       varchar(64) NOT NULL,
        signing_alg       varchar(16) NOT NULL,
        signed_at         double precision NOT NULL,
        grade_key         varchar(16) NOT NULL,
        academic_year     varchar(16) NOT NULL,
        period_key        varchar(32) NOT NULL,
        requested_by_role varchar(16) NOT NULL,
        CONSTRAINT ck_report_card_signature_ref CHECK (left(card_id, 4) = 'rpc_'),
        CONSTRAINT ck_report_card_signature_hash CHECK (content_hash ~ '^[0-9a-f]{{64}}$'),
        CONSTRAINT ck_report_card_signature_sig CHECK (signature ~ '^[0-9a-f]{{128}}$'),
        CONSTRAINT ck_report_card_signature_alg CHECK (signing_alg = 'EdDSA'),
        CONSTRAINT ck_report_card_signature_role
            CHECK (requested_by_role IN ({_in(REQUESTER_ROLES)}))
    )
    """,
    "CREATE INDEX ix_report_card_signature_student "
    "ON records.report_card_signature (student_ref, signed_at)",
    "CREATE TRIGGER trg_report_card_signature_immutable "
    "BEFORE UPDATE ON records.report_card_signature "
    "FOR EACH ROW EXECUTE FUNCTION records.academic_document_immutable()",
    "COMMENT ON TABLE records.report_card_signature IS "
    "'Taleem signatures over reporting.report_card ids + hashes (C2 learning records); immutable. "
    "Pseudonymous refs only; exported and erased with the learner.'",
    "COMMENT ON TABLE records.academic_document IS "
    "'Issued academic documents (C2 learning records): immutable canonical-JSON body + sha256 "
    "hash + Ed25519 signature; re-issues supersede, never edit. Taleem internal records, not "
    "accredited qualifications. Pseudonymous refs only; exported and erased with the learner.'",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    # Issued records are never silently destroyed by a schema rollback.
    bind = op.get_bind()
    docs = bind.exec_driver_sql("SELECT count(*) FROM records.academic_document").scalar()
    docs = (docs or 0) + (
        bind.exec_driver_sql("SELECT count(*) FROM records.report_card_signature").scalar() or 0
    )
    if docs:
        raise RuntimeError(
            f"refusing to downgrade 0031_academic_records: {docs} issued academic document(s) "
            "exist and would be destroyed; export them (and erase through the privacy flow if "
            "appropriate) first"
        )
    op.execute("DROP TABLE IF EXISTS records.report_card_signature")
    op.execute("DROP TABLE IF EXISTS records.academic_document")
    op.execute("DROP FUNCTION IF EXISTS records.academic_document_immutable()")
    op.execute("DROP SCHEMA IF EXISTS records")
