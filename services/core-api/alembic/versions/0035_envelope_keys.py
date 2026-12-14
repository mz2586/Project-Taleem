"""envelope encryption: per-subject data keys, sealed learner fields, blind indexes, backfill

Revision ID: 0035_envelope_keys
Revises: 0034_notifications
Create Date: 2026-12-14

Master scope package 8; doc 57 §3; ``auth/envelope.py``; SECRETS_AND_SIGNING_KEYS.md §6.

- ``identity.data_key`` — one AES-256 data key per subject (learner, guardian, an erased learner's
  tombstone ref, or the reserved ``~blind-index``), stored only wrapped by the key-encryption key.
  Deleting a subject's row is the crypto-shred.
- Sealed columns (``ev1:<key id>:<nonce>:<ciphertext>``, AES-256-GCM, associated data binding the
  table, column and row): ``identity.guardian_account.email`` / ``display_name``,
  ``identity.learner_account.display_name``, ``school.submission.text`` / ``feedback``,
  ``safeguarding.concern.free_text``, ``safeguarding.concern_note.body``,
  ``safeguarding.concern_evidence.text``. Columns that were ``varchar(n)`` become ``text``; the
  plaintext length CHECKs on the sealed columns are replaced by form-aware ones
  (``ck_*_sealed_or_bounded``): a well-formed envelope no longer than the longest allowed plaintext
  can seal to, or plaintext within the original bound. The domain still bounds every value before
  it is sealed.
- Blind indexes: ``guardian_account.email_bidx`` (keyed HMAC of the sign-in address; the UNIQUE
  constraint moves from ``email`` to it) and ``learner_account.roster_key`` (now a keyed HMAC of the
  family and the normalised name, ``varchar(64)``; the per-family UNIQUE index is unchanged).

**Backfill.** ``upgrade`` seals every existing plaintext value in this transaction
(``taleem_core.tools.envelope_backfill``; idempotent, skips sealed values). It needs the KEK from
the environment (``TALEEM_DATA_KEK[_FILE]``; the development KEK outside production). If no KEK
can be built (production without one, or ``TALEEM_DATA_KEK_BACKEND=kms``, whose provider is
injected into the application only), the schema change still applies, nothing is sealed, a notice
is printed, and the standalone tool finishes the job later; the application reads a part-backfilled
database correctly. Evidence snapshots are re-sealed inside the 0018 trigger's erasure flag
(``SET LOCAL``, this transaction only); their words and ``text_sha256`` do not change.

**Reversible (development).** ``downgrade`` opens every sealed value back to plaintext, reverts the
blind indexes, restores the column types, CHECKs and the email UNIQUE constraint, and drops
``identity.data_key``. It **refuses** when sealed values exist and no KEK is available, or when a
value's data key was crypto-shredded: a schema rollback must never turn data into garbage.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0035_envelope_keys"
down_revision: str | None = "0034_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# ``ev1:<32 hex key id>:<16 b64url nonce>:<b64url ct+tag>`` (``auth/envelope.py`` ``Sealed``).
_ENVELOPE_RE = "^ev1:[0-9a-f]{32}:[A-Za-z0-9_-]{16}:[A-Za-z0-9_-]+$"
_ENVELOPE_OVERHEAD = len("ev1:") + 32 + 1 + 16 + 1


def _sealed_length(max_chars: int) -> int:
    """The longest envelope a plaintext of ``max_chars`` characters can seal to (UTF-8 is at most
    4 bytes a character; AES-GCM adds a 16-byte tag; unpadded base64url)."""
    raw = 4 * max_chars + 16
    return _ENVELOPE_OVERHEAD + (4 * raw + 2) // 3


def _sealed_or_bounded(column: str, low: int, high: int) -> str:
    """A CHECK predicate: a well-formed envelope within the sealed bound, or plaintext (legacy rows
    before the backfill) within the original plaintext bound."""
    return (
        f"(({column} ~ '{_ENVELOPE_RE}' AND char_length({column}) <= {_sealed_length(high)}) "
        f"OR ({column} !~ '^ev1:' AND char_length({column}) BETWEEN {low} AND {high}))"
    )


UPGRADE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE identity.data_key (
        key_id      varchar(32) PRIMARY KEY,
        subject_ref varchar(64) NOT NULL,
        kek_id      varchar(64) NOT NULL,
        wrapped_key text NOT NULL,
        created_at  double precision NOT NULL,
        CONSTRAINT ck_data_key_id CHECK (key_id ~ '^[0-9a-f]{32}$'),
        CONSTRAINT ck_data_key_wrapped CHECK (char_length(wrapped_key) > 0)
    )
    """,
    "CREATE UNIQUE INDEX uq_data_key_subject ON identity.data_key (subject_ref)",
    "COMMENT ON TABLE identity.data_key IS "
    "'Per-subject AES-256 data keys, stored only wrapped by the key-encryption key (KEK). "
    "Deleting a subject row crypto-shreds every ciphertext under that key. Back up on its own, "
    "shorter retention than the data (SECRETS_AND_SIGNING_KEYS.md section 6).'",
    # guardian_account: sealed email + display name; the UNIQUE constraint moves to the index.
    "ALTER TABLE identity.guardian_account ALTER COLUMN email TYPE text",
    "ALTER TABLE identity.guardian_account ALTER COLUMN display_name TYPE text",
    "ALTER TABLE identity.guardian_account DROP CONSTRAINT guardian_account_email_key",
    "ALTER TABLE identity.guardian_account ADD COLUMN email_bidx varchar(64)",
    "CREATE UNIQUE INDEX uq_guardian_email_bidx ON identity.guardian_account (email_bidx)",
    # learner_account: sealed display name; roster_key becomes a keyed HMAC (64 hex).
    "ALTER TABLE identity.learner_account ALTER COLUMN display_name TYPE text",
    "ALTER TABLE identity.learner_account ALTER COLUMN roster_key TYPE varchar(64)",
    # The plaintext-length CHECKs become form-aware: a value is either a well-formed envelope no
    # longer than the largest plaintext allowed would seal to, or plaintext within the old bound.
    "ALTER TABLE school.submission DROP CONSTRAINT ck_submission_text_bounded",
    "ALTER TABLE school.submission DROP CONSTRAINT ck_submission_feedback_bounded",
    "ALTER TABLE school.submission ADD CONSTRAINT ck_submission_text_sealed_or_bounded "
    f"CHECK ({_sealed_or_bounded('text', 1, 2000)})",
    "ALTER TABLE school.submission ADD CONSTRAINT ck_submission_feedback_sealed_or_bounded "
    f"CHECK ({_sealed_or_bounded('feedback', 0, 1000)})",
    "ALTER TABLE safeguarding.concern DROP CONSTRAINT ck_concern_text_bounded",
    "ALTER TABLE safeguarding.concern ADD CONSTRAINT ck_concern_text_sealed_or_bounded "
    f"CHECK (free_text IS NULL OR {_sealed_or_bounded('free_text', 0, 500)})",
    "ALTER TABLE safeguarding.concern_note DROP CONSTRAINT ck_concern_note_bounded",
    "ALTER TABLE safeguarding.concern_note ADD CONSTRAINT ck_concern_note_sealed_or_bounded "
    f"CHECK ({_sealed_or_bounded('body', 1, 2000)})",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE safeguarding.concern_note "
    "DROP CONSTRAINT IF EXISTS ck_concern_note_sealed_or_bounded",
    "ALTER TABLE safeguarding.concern DROP CONSTRAINT IF EXISTS ck_concern_text_sealed_or_bounded",
    "ALTER TABLE school.submission "
    "DROP CONSTRAINT IF EXISTS ck_submission_feedback_sealed_or_bounded",
    "ALTER TABLE school.submission DROP CONSTRAINT IF EXISTS ck_submission_text_sealed_or_bounded",
    "ALTER TABLE safeguarding.concern_note ADD CONSTRAINT ck_concern_note_bounded "
    "CHECK (char_length(body) BETWEEN 1 AND 2000)",
    "ALTER TABLE safeguarding.concern ADD CONSTRAINT ck_concern_text_bounded "
    "CHECK (free_text IS NULL OR char_length(free_text) <= 500)",
    "ALTER TABLE school.submission ADD CONSTRAINT ck_submission_feedback_bounded "
    "CHECK (char_length(feedback) <= 1000)",
    "ALTER TABLE school.submission ADD CONSTRAINT ck_submission_text_bounded "
    "CHECK (char_length(text) BETWEEN 1 AND 2000)",
    "ALTER TABLE identity.learner_account ALTER COLUMN roster_key TYPE varchar(60)",
    "ALTER TABLE identity.learner_account ALTER COLUMN display_name TYPE varchar(60)",
    "DROP INDEX IF EXISTS identity.uq_guardian_email_bidx",
    "ALTER TABLE identity.guardian_account DROP COLUMN IF EXISTS email_bidx",
    "ALTER TABLE identity.guardian_account "
    "ADD CONSTRAINT guardian_account_email_key UNIQUE (email)",
    "ALTER TABLE identity.guardian_account ALTER COLUMN display_name TYPE varchar(60)",
    "ALTER TABLE identity.guardian_account ALTER COLUMN email TYPE varchar(254)",
    "DROP TABLE IF EXISTS identity.data_key",
)


def _cipher():  # type: ignore[no-untyped-def]
    """The field cipher from the environment's KEK, or None (with the reason) when there is none."""
    from taleem_core.auth.envelope import (
        FieldCipher,
        KekConfigurationError,
        kek_provider_from_settings,
    )
    from taleem_core.contexts.identity.adapters.persistence.data_keys import SqlDataKeyStore
    from taleem_core.platform.config import Settings

    try:
        return FieldCipher(kek_provider_from_settings(Settings()), SqlDataKeyStore()), ""
    except KekConfigurationError as exc:
        return None, str(exc)


def upgrade() -> None:
    from sqlalchemy.orm import Session

    from taleem_core.tools.envelope_backfill import backfill

    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)
    cipher, reason = _cipher()
    if cipher is None:
        print(
            f"[0035_envelope_keys] backfill skipped: {reason}. Configure the KEK and run "
            "`python -m taleem_core.tools.envelope_backfill`."
        )
        return
    session = Session(bind=op.get_bind())
    try:
        counts = backfill(session, cipher, commit=False)
        session.flush()
    finally:
        session.close()
    print(f"[0035_envelope_keys] sealed rows per table: {counts}")


def downgrade() -> None:
    from sqlalchemy.orm import Session

    from taleem_core.tools.envelope_backfill import count_sealed, reverse

    session = Session(bind=op.get_bind())
    try:
        sealed = count_sealed(session)
        if sealed:
            cipher, reason = _cipher()
            if cipher is None:
                raise RuntimeError(
                    f"0035 downgrade refused: {sealed} sealed values and no KEK ({reason})"
                )
            reverse(session, cipher, commit=False)  # raises on a crypto-shredded value
            session.flush()
    finally:
        session.close()
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
