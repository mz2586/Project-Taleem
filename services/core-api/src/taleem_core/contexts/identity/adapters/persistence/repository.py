"""SQL repositories implementing the identity ports.

Mapping is explicit in both directions rather than exposing ORM rows to the application, so the
domain objects stay free of SQLAlchemy and a change of storage does not ripple upward.

The consent and audit repositories implement only ``append`` and reads. There is no code path here
that issues an UPDATE or DELETE against either table.

Encryption at rest (alembic 0035, ``auth/envelope.py``): a guardian's email and display name are
sealed under the guardian's data key, a learner's display name under the learner's. Sign-in finds a
guardian by ``email_bidx`` (a keyed HMAC of the address) and the per-family name uniqueness is a
keyed HMAC in ``roster_key``. A row the backfill has not reached yet still reads and is found.
"""

from __future__ import annotations

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session

from .....auth.envelope import FieldCipher, field_cipher, is_sealed
from ...domain.accounts import AccountStatus, GuardianAccount, LearnerAccount, roster_key
from ...domain.audit import AuditAction, AuditEvent
from ...domain.consent import ConsentAction, ConsentEvidence, ConsentRecord, ConsentScope
from ...domain.recovery import RecoveryCode
from ...domain.sessions import RefreshToken
from ...domain.staff import StaffAccount
from .models import (
    AuditRow,
    ConsentRow,
    GuardianRow,
    LearnerRow,
    RecoveryCodeRow,
    RefreshTokenRow,
    StaffRow,
)

# ------------------------------------------------------------------------------- encryption

GUARDIAN_TABLE = "identity.guardian_account"
LEARNER_TABLE = "identity.learner_account"
EMAIL_INDEX = "guardian.email"
ROSTER_INDEX = "learner.roster"


def roster_index(cipher: FieldCipher, session: Session, guardian_ref: str, name: str) -> str:
    """The stored ``roster_key``: a keyed HMAC of the family and the normalised name (the family is
    included so equal names in two families do not produce equal digests)."""
    digest = cipher.blind_index(session, ROSTER_INDEX, f"{guardian_ref}|{roster_key(name)}")
    if digest is None:  # pragma: no cover - create=True always yields a digest
        raise RuntimeError("no blind-index key")
    return digest


def email_index(
    cipher: FieldCipher, session: Session, email: str, *, create: bool = True
) -> str | None:
    return cipher.blind_index(session, EMAIL_INDEX, email, create=create)


def _resealed(
    cipher: FieldCipher,
    session: Session,
    stored: str,
    plaintext: str,
    *,
    subject_ref: str,
    table: str,
    column: str,
    row_id: str,
) -> str:
    """``stored`` when it already seals ``plaintext``; a fresh ciphertext otherwise (a changed
    value, or a legacy plaintext row). Avoids rewriting every column on every save."""
    if is_sealed(stored) and (
        cipher.open(session, table=table, column=column, row_id=row_id, stored=stored) == plaintext
    ):
        return stored
    return cipher.seal(
        session,
        subject_ref=subject_ref,
        table=table,
        column=column,
        row_id=row_id,
        plaintext=plaintext,
    )


# ------------------------------------------------------------------------------------- mapping


def _to_guardian(session: Session, row: GuardianRow) -> GuardianAccount:
    cipher = field_cipher()
    ref = row.guardian_ref
    return GuardianAccount(
        guardian_ref=row.guardian_ref,
        email=cipher.open(
            session, table=GUARDIAN_TABLE, column="email", row_id=ref, stored=row.email
        ),
        passphrase_hash=row.passphrase_hash,
        display_name=cipher.open(
            session,
            table=GUARDIAN_TABLE,
            column="display_name",
            row_id=ref,
            stored=row.display_name,
        ),
        family_code=row.family_code,
        locale=row.locale,
        status=AccountStatus(row.status),
        failed_attempts=row.failed_attempts,
        created_at=row.created_at,
        version=row.version,
        recovery_failed_attempts=row.recovery_failed_attempts or 0,
        cohort=row.cohort or "",
    )


def _to_learner(session: Session, row: LearnerRow) -> LearnerAccount:
    return LearnerAccount(
        student_ref=row.student_ref,
        guardian_ref=row.guardian_ref,
        display_name=field_cipher().open(
            session,
            table=LEARNER_TABLE,
            column="display_name",
            row_id=row.student_ref,
            stored=row.display_name,
        ),
        pin_hash=row.pin_hash,
        grade_band=row.grade_band,
        grade_level=row.grade_level,
        locale=row.locale,
        status=AccountStatus(row.status),
        failed_attempts=row.failed_attempts,
        created_at=row.created_at,
        version=row.version,
        known_devices=list(row.known_devices or []),
        cohort=row.cohort or "",
    )


def _to_consent(row: ConsentRow) -> ConsentRecord:
    evidence = dict(row.evidence or {})
    return ConsentRecord(
        consent_id=row.consent_id,
        guardian_ref=row.guardian_ref,
        student_ref=row.student_ref,
        action=ConsentAction(row.action),
        # Unknown scope strings are dropped rather than raising: a database written by a newer
        # release must not make an older instance fail to read consent at all, which would deny a
        # child their lesson over a vocabulary mismatch.
        scopes=frozenset(ConsentScope(s) for s in (row.scopes or []) if s in set(ConsentScope)),
        policy_version=row.policy_version,
        recorded_at=row.recorded_at,
        evidence=ConsentEvidence(
            method=str(evidence.get("method", "")),
            ip_hash=str(evidence.get("ip_hash", "")),
            user_agent_hash=str(evidence.get("user_agent_hash", "")),
            attestation=str(evidence.get("attestation", "")),
        ),
    )


def _to_refresh(row: RefreshTokenRow) -> RefreshToken:
    return RefreshToken(
        token_id=row.token_id,
        token_hash=row.token_hash,
        subject_ref=row.subject_ref,
        role=row.role,
        device_id=row.device_id,
        family_id=row.family_id,
        issued_at=row.issued_at,
        expires_at=row.expires_at,
        consumed_at=row.consumed_at,
        revoked_at=row.revoked_at,
    )


def _to_audit(row: AuditRow) -> AuditEvent:
    return AuditEvent(
        event_id=row.event_id,
        at=row.at,
        action=AuditAction(row.action),
        actor_ref=row.actor_ref,
        actor_role=row.actor_role,
        subject_ref=row.subject_ref,
        correlation_id=row.correlation_id,
        detail=dict(row.detail or {}),
    )


# -------------------------------------------------------------------------------- repositories


class SqlGuardianRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _seal(self, account: GuardianAccount, column: str, plaintext: str) -> str:
        return field_cipher().seal(
            self._session,
            subject_ref=account.guardian_ref,
            table=GUARDIAN_TABLE,
            column=column,
            row_id=account.guardian_ref,
            plaintext=plaintext,
        )

    def add(self, account: GuardianAccount) -> None:
        self._session.add(
            GuardianRow(
                guardian_ref=account.guardian_ref,
                email=self._seal(account, "email", account.email),
                email_bidx=email_index(field_cipher(), self._session, account.email),
                passphrase_hash=account.passphrase_hash,
                display_name=self._seal(account, "display_name", account.display_name),
                family_code=account.family_code,
                locale=account.locale,
                status=account.status.value,
                failed_attempts=account.failed_attempts,
                recovery_failed_attempts=account.recovery_failed_attempts,
                created_at=account.created_at,
                cohort=account.cohort,
            )
        )

    def get(self, guardian_ref: str) -> GuardianAccount | None:
        row = self._session.get(GuardianRow, guardian_ref)
        return _to_guardian(self._session, row) if row else None

    def by_email(self, email: str) -> GuardianAccount | None:
        # The keyed index; or, for a row the backfill has not reached, the legacy plaintext column
        # (a ciphertext never equals an address, so the two cannot both match one account).
        legacy = and_(GuardianRow.email_bidx.is_(None), GuardianRow.email == email)
        digest = email_index(field_cipher(), self._session, email, create=False)
        where = or_(GuardianRow.email_bidx == digest, legacy) if digest else legacy
        row = self._session.scalars(select(GuardianRow).where(where)).first()
        return _to_guardian(self._session, row) if row else None

    def by_family_code(self, family_code: str) -> GuardianAccount | None:
        row = self._session.scalars(
            select(GuardianRow).where(GuardianRow.family_code == family_code)
        ).one_or_none()
        return _to_guardian(self._session, row) if row else None

    def save(self, account: GuardianAccount) -> None:
        row = self._session.get(GuardianRow, account.guardian_ref)
        if row is None:
            self.add(account)
            return
        cipher = field_cipher()
        ref = account.guardian_ref
        email = _resealed(
            cipher,
            self._session,
            row.email,
            account.email,
            subject_ref=ref,
            table=GUARDIAN_TABLE,
            column="email",
            row_id=ref,
        )
        if email != row.email or row.email_bidx is None:
            row.email = email
            row.email_bidx = email_index(cipher, self._session, account.email)
        row.passphrase_hash = account.passphrase_hash
        row.display_name = _resealed(
            cipher,
            self._session,
            row.display_name,
            account.display_name,
            subject_ref=ref,
            table=GUARDIAN_TABLE,
            column="display_name",
            row_id=ref,
        )
        row.family_code = account.family_code
        row.locale = account.locale
        row.status = account.status.value
        row.failed_attempts = account.failed_attempts
        row.recovery_failed_attempts = account.recovery_failed_attempts
        # ``cohort`` is deliberately not written here: only ``set_family_cohort`` changes it.

    def set_family_cohort(self, guardian_ref: str, cohort: str) -> int:
        """Set the cohort of a guardian and every learner of theirs; returns the rows changed.

        Used only by ``IdentityService.assign_family_cohort`` (the demo seeder's non-HTTP path)."""
        changed = 0
        guardian = self._session.get(GuardianRow, guardian_ref)
        if guardian is None:
            return 0
        if guardian.cohort != cohort:
            guardian.cohort = cohort
            changed += 1
        for learner in self._session.scalars(
            select(LearnerRow).where(LearnerRow.guardian_ref == guardian_ref)
        ):
            if learner.cohort != cohort:
                learner.cohort = cohort
                changed += 1
        return changed

    def in_cohort(self, cohort: str) -> list[GuardianAccount]:
        """Every guardian of ``cohort`` (the demo seeder's ``--erase``)."""
        rows = self._session.scalars(
            select(GuardianRow)
            .where(GuardianRow.cohort == cohort)
            .order_by(GuardianRow.created_at, GuardianRow.guardian_ref)
        ).all()
        return [_to_guardian(self._session, row) for row in rows]

    def delete(self, guardian_ref: str) -> bool:
        """Remove a guardian account that has no learners left (``--erase``, after each learner
        went through the privacy erasure path). Refuses while a learner row remains."""
        row = self._session.get(GuardianRow, guardian_ref)
        if row is None:
            return False
        left = self._session.scalars(
            select(LearnerRow.student_ref).where(LearnerRow.guardian_ref == guardian_ref)
        ).first()
        if left is not None:
            raise ValueError("guardian still has learner accounts; erase them first")
        # Explicit as well as ``ON DELETE CASCADE``: SQLite does not enforce foreign keys here.
        self._session.execute(
            delete(RecoveryCodeRow).where(RecoveryCodeRow.guardian_ref == guardian_ref)
        )
        self._session.delete(row)
        # Crypto-shred the guardian's data key with the account (same transaction).
        field_cipher().shred(self._session, guardian_ref)
        return True


class SqlLearnerRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, account: LearnerAccount) -> None:
        cipher = field_cipher()
        self._session.add(
            LearnerRow(
                student_ref=account.student_ref,
                guardian_ref=account.guardian_ref,
                display_name=cipher.seal(
                    self._session,
                    subject_ref=account.student_ref,
                    table=LEARNER_TABLE,
                    column="display_name",
                    row_id=account.student_ref,
                    plaintext=account.display_name,
                ),
                roster_key=roster_index(
                    cipher, self._session, account.guardian_ref, account.display_name
                ),
                pin_hash=account.pin_hash,
                grade_band=account.grade_band,
                grade_level=account.grade_level,
                locale=account.locale,
                status=account.status.value,
                failed_attempts=account.failed_attempts,
                created_at=account.created_at,
                known_devices=list(account.known_devices),
                cohort=account.cohort,
            )
        )

    def get(self, student_ref: str) -> LearnerAccount | None:
        row = self._session.get(LearnerRow, student_ref)
        return _to_learner(self._session, row) if row else None

    def for_guardian(self, guardian_ref: str) -> list[LearnerAccount]:
        rows = self._session.scalars(
            select(LearnerRow)
            .where(LearnerRow.guardian_ref == guardian_ref)
            .order_by(LearnerRow.created_at, LearnerRow.student_ref)
        ).all()
        return [_to_learner(self._session, row) for row in rows]

    def save(self, account: LearnerAccount) -> None:
        row = self._session.get(LearnerRow, account.student_ref)
        if row is None:
            self.add(account)
            return
        cipher = field_cipher()
        row.display_name = _resealed(
            cipher,
            self._session,
            row.display_name,
            account.display_name,
            subject_ref=account.student_ref,
            table=LEARNER_TABLE,
            column="display_name",
            row_id=account.student_ref,
        )
        row.roster_key = roster_index(cipher, self._session, row.guardian_ref, account.display_name)
        row.pin_hash = account.pin_hash
        row.grade_band = account.grade_band
        row.grade_level = account.grade_level
        row.locale = account.locale
        row.status = account.status.value
        row.failed_attempts = account.failed_attempts
        row.known_devices = list(account.known_devices)


class SqlConsentRepository:
    """Append + read only."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def append(self, record: ConsentRecord) -> None:
        self._session.add(
            ConsentRow(
                consent_id=record.consent_id,
                guardian_ref=record.guardian_ref,
                student_ref=record.student_ref,
                action=record.action.value,
                scopes=sorted(s.value for s in record.scopes),
                policy_version=record.policy_version,
                recorded_at=record.recorded_at,
                evidence={
                    "method": record.evidence.method,
                    "ip_hash": record.evidence.ip_hash,
                    "user_agent_hash": record.evidence.user_agent_hash,
                    "attestation": record.evidence.attestation,
                },
            )
        )

    def history(self, student_ref: str) -> list[ConsentRecord]:
        rows = self._session.scalars(
            select(ConsentRow)
            .where(ConsentRow.student_ref == student_ref)
            .order_by(ConsentRow.recorded_at, ConsentRow.consent_id)
        ).all()
        return [_to_consent(row) for row in rows]

    def history_for_guardian(self, guardian_ref: str) -> list[ConsentRecord]:
        rows = self._session.scalars(
            select(ConsentRow)
            .where(ConsentRow.guardian_ref == guardian_ref)
            .order_by(ConsentRow.recorded_at, ConsentRow.consent_id)
        ).all()
        return [_to_consent(row) for row in rows]


class SqlAuditRepository:
    """Append + read only."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def append(self, event: AuditEvent) -> None:
        self._session.add(
            AuditRow(
                event_id=event.event_id,
                at=event.at,
                action=event.action.value,
                actor_ref=event.actor_ref,
                actor_role=event.actor_role,
                subject_ref=event.subject_ref,
                correlation_id=event.correlation_id,
                detail=dict(event.detail),
            )
        )

    def for_subject(self, subject_ref: str, *, limit: int = 100) -> list[AuditEvent]:
        rows = self._session.scalars(
            select(AuditRow)
            .where(AuditRow.subject_ref == subject_ref)
            .order_by(AuditRow.at.desc(), AuditRow.event_id.desc())
            .limit(limit)
        ).all()
        return [_to_audit(row) for row in rows]

    def for_guardian_family(
        self, guardian_ref: str, student_refs: list[str], *, limit: int = 100
    ) -> list[AuditEvent]:
        """Everything about this guardian and their own children — and nothing else."""
        subjects = [guardian_ref, *student_refs]
        rows = self._session.scalars(
            select(AuditRow)
            .where(AuditRow.subject_ref.in_(subjects))
            .order_by(AuditRow.at.desc(), AuditRow.event_id.desc())
            .limit(limit)
        ).all()
        return [_to_audit(row) for row in rows]

    def query(
        self,
        *,
        actor_ref: str | None = None,
        action: str | None = None,
        subject_ref: str | None = None,
        since: float | None = None,
        until: float | None = None,
        before: tuple[float, str] | None = None,
        limit: int = 50,
    ) -> list[AuditEvent]:
        """The operations console's filtered, keyset-paginated read (newest first)."""
        stmt = select(AuditRow)
        if actor_ref:
            stmt = stmt.where(AuditRow.actor_ref == actor_ref)
        if action:
            stmt = stmt.where(AuditRow.action == action)
        if subject_ref:
            stmt = stmt.where(AuditRow.subject_ref == subject_ref)
        if since is not None:
            stmt = stmt.where(AuditRow.at >= since)
        if until is not None:
            stmt = stmt.where(AuditRow.at <= until)
        if before is not None:
            at, event_id = before
            stmt = stmt.where(
                or_(AuditRow.at < at, and_(AuditRow.at == at, AuditRow.event_id < event_id))
            )
        rows = self._session.scalars(
            stmt.order_by(AuditRow.at.desc(), AuditRow.event_id.desc()).limit(limit)
        ).all()
        return [_to_audit(row) for row in rows]


class SqlRefreshTokenRepository:
    """Primary-key reads only. The presented secret is verified against the stored digest, so an
    id that leaks (in a log, say) is not itself a credential."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, token: RefreshToken) -> None:
        self._session.add(
            RefreshTokenRow(
                token_id=token.token_id,
                token_hash=token.token_hash,
                subject_ref=token.subject_ref,
                role=token.role,
                device_id=token.device_id,
                family_id=token.family_id,
                issued_at=token.issued_at,
                expires_at=token.expires_at,
                consumed_at=token.consumed_at,
                revoked_at=token.revoked_at,
            )
        )

    def get(self, token_id: str) -> RefreshToken | None:
        row = self._session.get(RefreshTokenRow, token_id)
        return _to_refresh(row) if row else None

    def save(self, token: RefreshToken) -> None:
        row = self._session.get(RefreshTokenRow, token.token_id)
        if row is None:
            self.add(token)
            return
        row.consumed_at = token.consumed_at
        row.revoked_at = token.revoked_at

    def revoke_family(self, family_id: str, *, now: float) -> int:
        """Kill an entire rotation chain. Called on reuse detection, where the legitimate holder and
        a thief both hold members of the chain and cannot be told apart."""
        rows = self._session.scalars(
            select(RefreshTokenRow).where(
                RefreshTokenRow.family_id == family_id, RefreshTokenRow.revoked_at.is_(None)
            )
        ).all()
        for row in rows:
            row.revoked_at = now
        return len(rows)

    def revoke_all_for(self, subject_ref: str, *, now: float) -> int:
        """Every session for one subject — used on sign-out-everywhere, a PIN reset, and whenever a
        guardian withdraws consent, so a live device stops at the next refresh rather than the next
        access-token expiry."""
        rows = self._session.scalars(
            select(RefreshTokenRow).where(
                RefreshTokenRow.subject_ref == subject_ref, RefreshTokenRow.revoked_at.is_(None)
            )
        ).all()
        for row in rows:
            row.revoked_at = now
        return len(rows)


def _to_recovery(row: RecoveryCodeRow) -> RecoveryCode:
    return RecoveryCode(
        code_id=row.code_id,
        guardian_ref=row.guardian_ref,
        code_hash=row.code_hash,
        created_at=row.created_at,
        consumed_at=row.consumed_at,
    )


class SqlRecoveryCodeRepository:
    """A guardian's current recovery-code set. Replacing it deletes the previous rows."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def replace_for(self, guardian_ref: str, codes: list[RecoveryCode]) -> int:
        """Delete the current set and store ``codes``; returns how many old codes were deleted.

        The DELETE autoflushes first, so a guardian row added in this same transaction (at
        registration) is inserted before the codes that reference it.
        """
        result = self._session.execute(
            delete(RecoveryCodeRow).where(RecoveryCodeRow.guardian_ref == guardian_ref)
        )
        for code in codes:
            self._session.add(
                RecoveryCodeRow(
                    code_id=code.code_id,
                    guardian_ref=code.guardian_ref,
                    code_hash=code.code_hash,
                    created_at=code.created_at,
                    consumed_at=code.consumed_at,
                )
            )
        return int(getattr(result, "rowcount", 0) or 0)

    def for_guardian(self, guardian_ref: str) -> list[RecoveryCode]:
        rows = self._session.scalars(
            select(RecoveryCodeRow)
            .where(RecoveryCodeRow.guardian_ref == guardian_ref)
            .order_by(RecoveryCodeRow.created_at, RecoveryCodeRow.code_id)
        ).all()
        return [_to_recovery(row) for row in rows]

    def save(self, code: RecoveryCode) -> None:
        row = self._session.get(RecoveryCodeRow, code.code_id)
        if row is not None:
            row.consumed_at = code.consumed_at

    def delete_for(self, guardian_ref: str) -> int:
        result = self._session.execute(
            delete(RecoveryCodeRow).where(RecoveryCodeRow.guardian_ref == guardian_ref)
        )
        return int(getattr(result, "rowcount", 0) or 0)


def _to_staff(row: StaffRow) -> StaffAccount:
    return StaffAccount(
        staff_ref=row.staff_ref,
        email=row.email,
        passphrase_hash=row.passphrase_hash,
        display_name=row.display_name,
        role=row.role,
        status=AccountStatus(row.status),
        failed_attempts=row.failed_attempts,
        created_at=row.created_at,
        created_by=row.created_by,
        version=row.version,
    )


class SqlStaffRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, account: StaffAccount) -> None:
        self._session.add(
            StaffRow(
                staff_ref=account.staff_ref,
                email=account.email,
                passphrase_hash=account.passphrase_hash,
                display_name=account.display_name,
                role=account.role,
                status=account.status.value,
                failed_attempts=account.failed_attempts,
                created_at=account.created_at,
                created_by=account.created_by,
            )
        )

    def get(self, staff_ref: str) -> StaffAccount | None:
        row = self._session.get(StaffRow, staff_ref)
        return _to_staff(row) if row else None

    def by_email(self, email: str) -> StaffAccount | None:
        row = self._session.scalars(select(StaffRow).where(StaffRow.email == email)).one_or_none()
        return _to_staff(row) if row else None

    def all(self) -> list[StaffAccount]:
        rows = self._session.scalars(
            select(StaffRow).order_by(StaffRow.created_at, StaffRow.staff_ref)
        ).all()
        return [_to_staff(row) for row in rows]

    def save(self, account: StaffAccount) -> None:
        row = self._session.get(StaffRow, account.staff_ref)
        if row is None:
            self.add(account)
            return
        # ``role`` is never rewritten: a staff account holds the one role it was created with.
        row.passphrase_hash = account.passphrase_hash
        row.display_name = account.display_name
        row.status = account.status.value
        row.failed_attempts = account.failed_attempts
