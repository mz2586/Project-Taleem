"""ORM models for the identity schema (see alembic 0004_identity).

Four tables, and the shape of each one encodes a rule:

- ``guardian_account`` — the only table in the platform holding an adult contact address. The
  address and the display name are stored encrypted under the guardian's data key (alembic 0035,
  ``auth/envelope.py``); sign-in finds the account by ``email_bidx``, a keyed HMAC of the address.
- ``learner_account`` — a child. Note what is *absent*: no email, no phone, no date of birth, no
  address. A display name (encrypted under the learner's data key), a grade, a locale, a PIN hash,
  and the guardian who is responsible. ``roster_key`` is a keyed HMAC of the family and the
  normalised name, so the database enforces one name per family without holding the name.
- ``data_key`` — per-subject data keys, wrapped by the key-encryption key (alembic 0035).
- ``consent_record`` — append-only evidence. No ``updated_at``, no status column to flip: a change
  of mind is a new row.
- ``audit_event`` — append-only. Same reasoning; an audit row that can be updated is not an audit.

Optimistic-lock version columns sit on the two mutable tables so a concurrent guardian edit and a
sign-in counter update cannot silently overwrite each other (the app maps the loser to a 409).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import BigInteger, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import IDENTITY_SCHEMA, IdentityBase, JsonType


class GuardianRow(IdentityBase):
    __tablename__ = "guardian_account"
    __table_args__ = (
        Index("ix_guardian_family_code", "family_code", unique=True),
        Index("uq_guardian_email_bidx", "email_bidx", unique=True),
        {"schema": IDENTITY_SCHEMA},
    )

    guardian_ref: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Ciphertext (alembic 0035): the address, sealed under the guardian's data key.
    email: Mapped[str] = mapped_column(Text, nullable=False)
    # Keyed HMAC of the address: the sign-in lookup. Unique so a second registration for the same
    # address is refused by the database, not only by the service — two concurrent registrations
    # would otherwise both pass the read check. NULL only on a row the backfill has not reached.
    email_bidx: Mapped[str | None] = mapped_column(String(64), nullable=True)
    passphrase_hash: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)  # ciphertext (alembic 0035)
    family_code: Mapped[str] = mapped_column(String(16), nullable=False)
    locale: Mapped[str] = mapped_column(String(8), nullable=False, default="ur")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # Wrong recovery-code attempts, separate from ``failed_attempts`` (alembic 0021).
    recovery_failed_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # "" (real) / "demo" (alembic 0016, DEMO_COHORT_CONTRACT §2).
    cohort: Mapped[str] = mapped_column(String(16), nullable=False, default="", server_default="")

    __mapper_args__ = {"version_id_col": version}


class LearnerRow(IdentityBase):
    __tablename__ = "learner_account"
    __table_args__ = (
        Index("ix_learner_guardian", "guardian_ref"),
        # A learner's display name is their sign-in handle *within a family*, so it must be unique
        # there and nowhere else — two unrelated children may of course share a name.
        Index("ix_learner_family_roster", "guardian_ref", "roster_key", unique=True),
        {"schema": IDENTITY_SCHEMA},
    )

    student_ref: Mapped[str] = mapped_column(String(64), primary_key=True)
    guardian_ref: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{IDENTITY_SCHEMA}.guardian_account.guardian_ref", ondelete="CASCADE"),
        nullable=False,
    )
    display_name: Mapped[str] = mapped_column(Text, nullable=False)  # ciphertext (alembic 0035)
    roster_key: Mapped[str] = mapped_column(String(64), nullable=False)  # keyed HMAC (0035)
    pin_hash: Mapped[str] = mapped_column(Text, nullable=False)
    grade_band: Mapped[str] = mapped_column(String(16), nullable=False, default="middle")
    grade_level: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    locale: Mapped[str] = mapped_column(String(8), nullable=False, default="ur")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    known_devices: Mapped[list[Any]] = mapped_column(JsonType, nullable=False, default=list)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # The guardian's cohort (alembic 0016).
    cohort: Mapped[str] = mapped_column(String(16), nullable=False, default="", server_default="")

    __mapper_args__ = {"version_id_col": version}


class ConsentRow(IdentityBase):
    """Append-only. Nothing in the application updates or deletes a row here."""

    __tablename__ = "consent_record"
    __table_args__ = (
        Index("ix_consent_student_time", "student_ref", "recorded_at"),
        Index("ix_consent_guardian", "guardian_ref"),
        {"schema": IDENTITY_SCHEMA},
    )

    consent_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    guardian_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    student_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    scopes: Mapped[list[Any]] = mapped_column(JsonType, nullable=False, default=list)
    policy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    recorded_at: Mapped[float] = mapped_column(Float, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)


class DataKeyRow(IdentityBase):
    """One subject's data key, wrapped by the key-encryption key (alembic 0035).

    ``subject_ref`` is a learner's ``student_ref``, a guardian's ``guardian_ref``, an erased
    learner's tombstone ref (retained safeguarding records), or the reserved ``~blind-index``.
    Deleting a subject's row is the crypto-shred: every ciphertext under that key becomes
    undecryptable. The raw key is never stored.
    """

    __tablename__ = "data_key"
    __table_args__ = (
        Index("uq_data_key_subject", "subject_ref", unique=True),
        {"schema": IDENTITY_SCHEMA},
    )

    key_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    subject_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    kek_id: Mapped[str] = mapped_column(String(64), nullable=False)
    wrapped_key: Mapped[str] = mapped_column(Text, nullable=False)  # base64 of the KEK's output
    created_at: Mapped[float] = mapped_column(Float, nullable=False)


class RefreshTokenRow(IdentityBase):
    """A rotating, device-bound refresh token. Rows are retained after use so that presenting a
    consumed token is *detectable* — deleting them would turn theft into a silent success."""

    __tablename__ = "refresh_token"
    __table_args__ = (
        Index("ix_refresh_family", "family_id"),
        Index("ix_refresh_subject", "subject_ref"),
        {"schema": IDENTITY_SCHEMA},
    )

    token_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    family_id: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_at: Mapped[float] = mapped_column(Float, nullable=False)
    expires_at: Mapped[float] = mapped_column(Float, nullable=False)
    consumed_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    revoked_at: Mapped[float | None] = mapped_column(Float, nullable=True)


class RecoveryCodeRow(IdentityBase):
    """One guardian recovery code (alembic 0021): a PBKDF2 digest, never the code.

    Rows of a superseded set are deleted, not flagged, so an old sheet cannot match anything. A row
    goes with its guardian (``ON DELETE CASCADE``, and explicitly in ``SqlGuardianRepository``).
    """

    __tablename__ = "guardian_recovery_code"
    __table_args__ = (
        Index("ix_recovery_code_guardian", "guardian_ref"),
        {"schema": IDENTITY_SCHEMA},
    )

    code_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    guardian_ref: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{IDENTITY_SCHEMA}.guardian_account.guardian_ref", ondelete="CASCADE"),
        nullable=False,
    )
    code_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    consumed_at: Mapped[float | None] = mapped_column(Float, nullable=True)


class RateLimitBucketRow(IdentityBase):
    """One fixed window of the shared sliding-window rate limiter (alembic 0006).

    ``key_hash`` is a SHA-256 digest of the client identifier, never the identifier itself, and a
    row is purged once ``expires_at`` passes (two windows after it opened), so this table holds
    neither PII nor history.
    """

    __tablename__ = "rate_limit_bucket"
    __table_args__ = (
        Index("ix_rate_limit_expires", "expires_at"),
        {"schema": IDENTITY_SCHEMA},
    )

    scope: Mapped[str] = mapped_column(String(32), primary_key=True)
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_start: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    hits: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[float] = mapped_column(Float, nullable=False)


class StaffRow(IdentityBase):
    """A Curriculum Studio staff account (alembic 0010). Its own table: never a guardian, teacher,
    or learner row, and the CHECK constraint in the migration limits ``role`` to the Studio roles.
    """

    __tablename__ = "staff_account"
    __table_args__ = ({"schema": IDENTITY_SCHEMA},)

    staff_ref: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    passphrase_hash: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(String(60), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": version}


class AuditRow(IdentityBase):
    """Append-only. Nothing in the application updates or deletes a row here."""

    __tablename__ = "audit_event"
    __table_args__ = (
        Index("ix_audit_subject_time", "subject_ref", "at"),
        Index("ix_audit_actor_time", "actor_ref", "at"),
        {"schema": IDENTITY_SCHEMA},
    )

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    at: Mapped[float] = mapped_column(Float, nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    subject_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    detail: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
