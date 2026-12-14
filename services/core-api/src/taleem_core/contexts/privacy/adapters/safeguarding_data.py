"""Safeguarding store: concerns about (or raised by) a learner, their triage notes, the immutable
evidence snapshots (``concern_evidence``, alembic 0018), and their audit.

**Export** is requested by the guardian, so it follows the safeguarding visibility rule rather than
"everything about the learner": it contains the concerns *that guardian raised* about the learner
(their own words and a coarse status). Concerns the learner or a teacher raised are **withheld** —
the concern may be about the guardian — and so are triage notes, the audit trail and **every
evidence snapshot** (the flagged homework text exists only behind system or teacher concerns, so
exporting it would reveal that a child's words were flagged). The withheld
notice is the same text whether or not any such record exists, so the export never reveals that a
child spoke up (doc 52 §4, "guardian data-export is safeguarding-checked"). Whether a child may
obtain their own safeguarding records some other way is an M-Gov question.

**Erasure** follows the retained set's explicit ``safeguarding_concerns`` entry (PENDING M-Gov):

- ``retain_pseudonymised`` (default): every row is kept, and every occurrence of the learner's ref —
  ``subject_ref``, ``raised_by_ref``, an audit ``actor_ref``, or the ref as a word inside free text
  or a note — is replaced by the one-way tombstone ref. Nothing names the learner afterwards.
  Evidence snapshots are **retained with their concern**, consistent with the concern's own free
  text: the row carries no learner ref (it is keyed by the concern, which is re-keyed). Should the
  flagged text itself contain the ref as a word, that word is replaced and ``text_sha256`` is
  recomputed for the stored text — the one UPDATE the immutability trigger admits, inside this
  erasure's transaction (``SET LOCAL taleem.privacy_erasure = 'on'``).
- ``erase``: the concerns, their evidence snapshots, their notes, and their audit rows are deleted
  (evidence first and explicitly: it has no cascade, and its trigger admits the DELETE only inside
  this erasure's transaction).

**Encryption at rest** (alembic 0035): free text, note bodies and evidence text are sealed under
the data key of the concern's subject. The identity store crypto-shreds the learner's key at the end
of the erasure, so a *retained* record must not stay under it — that would destroy the record of a
disclosure. ``retain_pseudonymised`` therefore re-seals every re-keyed concern's text, notes and
evidence under the **tombstone ref's** data key before the shred: a safeguarding lead still reads
them, while every earlier copy (a backup) under the learner's key becomes undecryptable. Because the
text is sealed, finding the ref "as a word inside free text" is a decrypt-and-scan of the table,
not a SQL ``LIKE``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from ....auth.envelope import DataKeyMissingError, FieldCipher, field_cipher
from ...safeguarding.adapters.persistence.models import (
    ConcernAuditRow,
    ConcernEvidenceRow,
    ConcernNoteRow,
    ConcernRow,
)
from ...safeguarding.adapters.persistence.repository import (
    CONCERN_TABLE,
    EVIDENCE_TABLE,
    NOTE_TABLE,
)
from ...safeguarding.domain.model import text_digest
from ..domain.policy import RetainedSet
from ._rows import affected, mentions

WITHHELD_NOTICE = (
    "Safeguarding records raised by the learner, by a teacher or by the homework screen, and every "
    "triage note, evidence snapshot and audit entry, are withheld from a guardian's export "
    "(safeguarding exemption; PENDING M-Gov)."
)
# The flag the 0018 immutability trigger (and the 0009 evidence trigger) admits, set only inside
# an erasure transaction.
ERASURE_GUC = "taleem.privacy_erasure"

_GUARDIAN_STATUS = {
    "open": "received",
    "acknowledged": "in_review",
    "escalated": "in_review",
    "resolved": "closed",
}


def _replace(text: str | None, ref: str, replacement: str) -> str | None:
    if text is None:
        return None
    return re.sub(rf"(?<![A-Za-z0-9_\-]){re.escape(ref)}(?![A-Za-z0-9_\-])", replacement, text)


def _readable(
    cipher: FieldCipher, s: Session, table: str, column: str, row_id: str, stored: str | None
) -> str | None:
    """The plaintext of a stored value, or None when it is NULL or its key was crypto-shredded
    (such a value cannot name anyone any more)."""
    try:
        return cipher.open_optional(s, table=table, column=column, row_id=row_id, stored=stored)
    except DataKeyMissingError:
        return None


def flagged_submission_ids(session_factory: sessionmaker[Session]) -> Callable[[], set[str]]:
    """Ids of homework submissions any safeguarding concern references (for export withholding)."""

    def read() -> set[str]:
        with session_factory() as s:
            return {
                ref
                for ref in s.scalars(
                    select(ConcernRow.context_submission_id).where(
                        ConcernRow.context_submission_id.is_not(None)
                    )
                ).all()
                if ref
            }

    return read


class SafeguardingLearnerData:
    name = "safeguarding"

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def covers(self) -> tuple[str, ...]:
        return (
            "safeguarding.concern",
            "safeguarding.concern_note",
            "safeguarding.concern_evidence",
            "safeguarding.concern_audit",
        )

    # ---------------------------------------------------------------------------------- export

    def export(self, student_ref: str) -> dict[str, Any]:
        with self._sf() as s:
            rows = s.scalars(
                select(ConcernRow)
                .where(ConcernRow.subject_ref == student_ref)
                .where(ConcernRow.raised_by_role == "guardian")
                .order_by(ConcernRow.created_at, ConcernRow.concern_id)
            ).all()
            cipher = field_cipher()
            # Only the guardian's own words, opened for that guardian (the privacy service has
            # already checked the requester is this learner's guardian).
            return {
                "concerns_raised_by_guardian": [
                    {
                        "concern_id": r.concern_id,
                        "category": r.category,
                        "text": cipher.open_optional(
                            s,
                            table=CONCERN_TABLE,
                            column="free_text",
                            row_id=r.concern_id,
                            stored=r.free_text,
                        ),
                        "raised_at": r.created_at,
                        "status": _GUARDIAN_STATUS.get(r.status, "received"),
                    }
                    for r in rows
                ],
                "withheld": [WITHHELD_NOTICE],
            }

    # ---------------------------------------------------------------------------------- erasure

    def _concern_ids(self, s: Session, ref: str) -> list[str]:
        return list(
            s.scalars(
                select(ConcernRow.concern_id).where(
                    or_(ConcernRow.subject_ref == ref, ConcernRow.raised_by_ref == ref)
                )
            )
        )

    @staticmethod
    def _admit_erasure(s: Session) -> None:
        if s.get_bind().dialect.name == "postgresql":
            s.execute(text(f"SET LOCAL {ERASURE_GUC} = 'on'"))

    def erase(self, student_ref: str, retained: RetainedSet) -> dict[str, int]:
        if retained.retain_safeguarding:
            return self._pseudonymise(student_ref, retained.tombstone_ref(student_ref))
        with self._sf() as s, s.begin():
            self._admit_erasure(s)
            ids = self._concern_ids(s, student_ref)
            evidence = s.execute(
                delete(ConcernEvidenceRow).where(ConcernEvidenceRow.concern_id.in_(ids))
            )
            audit = s.execute(
                delete(ConcernAuditRow).where(
                    or_(
                        ConcernAuditRow.concern_id.in_(ids),
                        ConcernAuditRow.actor_ref == student_ref,
                    )
                )
            )
            notes = s.execute(delete(ConcernNoteRow).where(ConcernNoteRow.concern_id.in_(ids)))
            concerns = s.execute(delete(ConcernRow).where(ConcernRow.concern_id.in_(ids)))
        return {
            "concern": affected(concerns),
            "concern_note": affected(notes),
            "concern_evidence": affected(evidence),
            "concern_audit": affected(audit),
        }

    def _pseudonymise(self, ref: str, tomb: str) -> dict[str, int]:
        cipher = field_cipher()
        with self._sf() as s, s.begin():
            self._admit_erasure(s)
            # Read every plaintext first, while the learner's data key still exists. The text is
            # sealed, so this is a scan of the table rather than a SQL prefilter.
            concerns = s.scalars(select(ConcernRow).order_by(ConcernRow.concern_id)).all()
            notes = s.scalars(select(ConcernNoteRow).order_by(ConcernNoteRow.note_id)).all()
            snaps = s.scalars(
                select(ConcernEvidenceRow).order_by(ConcernEvidenceRow.concern_id)
            ).all()
            free_texts = {
                c.concern_id: _readable(
                    cipher, s, CONCERN_TABLE, "free_text", c.concern_id, c.free_text
                )
                for c in concerns
            }
            bodies = {
                n.note_id: _readable(cipher, s, NOTE_TABLE, "body", n.note_id, n.body)
                for n in notes
            }
            evidence_texts = {
                e.concern_id: _readable(cipher, s, EVIDENCE_TABLE, "text", e.concern_id, e.text)
                for e in snaps
            }
            # Re-key the refs; every concern about the learner moves to the tombstone's data key.
            subject_of: dict[str, str] = {}
            rekeyed: set[str] = set()
            subject = raiser = texts = 0
            for concern in concerns:
                if concern.subject_ref == ref:
                    concern.subject_ref = tomb
                    rekeyed.add(concern.concern_id)
                    subject += 1
                if concern.raised_by_ref == ref:
                    concern.raised_by_ref = tomb
                    raiser += 1
                subject_of[concern.concern_id] = concern.subject_ref
                plain = free_texts[concern.concern_id]
                mentioned = plain is not None and mentions(plain, ref)
                if mentioned:
                    plain = _replace(plain, ref, tomb)
                    texts += 1
                if mentioned or (concern.concern_id in rekeyed and plain is not None):
                    concern.free_text = cipher.seal_optional(
                        s,
                        subject_ref=concern.subject_ref,
                        table=CONCERN_TABLE,
                        column="free_text",
                        row_id=concern.concern_id,
                        plaintext=plain,
                    )
            note_hits = 0
            for note in notes:
                body = bodies[note.note_id]
                if body is None:
                    continue
                mentioned = mentions(body, ref)
                if mentioned:
                    body = _replace(body, ref, tomb) or ""
                    note_hits += 1
                if mentioned or note.concern_id in rekeyed:
                    note.body = cipher.seal(
                        s,
                        subject_ref=subject_of[note.concern_id],
                        table=NOTE_TABLE,
                        column="body",
                        row_id=note.note_id,
                        plaintext=body,
                    )
            evidence_hits = 0
            for snap in snaps:
                words = evidence_texts[snap.concern_id]
                if words is None:
                    continue
                mentioned = mentions(words, ref)
                if mentioned:
                    words = _replace(words, ref, tomb) or ""
                    snap.text_sha256 = text_digest(words)
                    evidence_hits += 1
                if mentioned or snap.concern_id in rekeyed:
                    # The one UPDATE the 0018 trigger admits, inside this erasure's transaction.
                    snap.text = cipher.seal(
                        s,
                        subject_ref=subject_of[snap.concern_id],
                        table=EVIDENCE_TABLE,
                        column="text",
                        row_id=snap.concern_id,
                        plaintext=words,
                    )
            actor = s.execute(
                update(ConcernAuditRow)
                .where(ConcernAuditRow.actor_ref == ref)
                .values(actor_ref=tomb)
                .execution_options(synchronize_session=False)
            )
        return {
            "concern": subject + raiser + texts,
            "concern_note": note_hits,
            "concern_evidence": evidence_hits,
            "concern_audit": affected(actor),
        }

    def remaining(self, student_ref: str) -> dict[str, int]:
        cipher = field_cipher()
        with self._sf() as s:
            concerns = s.scalar(
                select(func.count())
                .select_from(ConcernRow)
                .where(
                    or_(
                        ConcernRow.subject_ref == student_ref,
                        ConcernRow.raised_by_ref == student_ref,
                    )
                )
            )
            text_hits = sum(
                1
                for concern_id, stored in s.execute(
                    select(ConcernRow.concern_id, ConcernRow.free_text)
                ).all()
                if mentions(
                    _readable(cipher, s, CONCERN_TABLE, "free_text", concern_id, stored),
                    student_ref,
                )
            )
            note_hits = sum(
                1
                for note_id, stored in s.execute(
                    select(ConcernNoteRow.note_id, ConcernNoteRow.body)
                ).all()
                if mentions(_readable(cipher, s, NOTE_TABLE, "body", note_id, stored), student_ref)
            )
            evidence_hits = sum(
                1
                for concern_id, stored in s.execute(
                    select(ConcernEvidenceRow.concern_id, ConcernEvidenceRow.text)
                ).all()
                if mentions(
                    _readable(cipher, s, EVIDENCE_TABLE, "text", concern_id, stored), student_ref
                )
            )
            audit = s.scalar(
                select(func.count())
                .select_from(ConcernAuditRow)
                .where(ConcernAuditRow.actor_ref == student_ref)
            )
            return {
                "concern": int(concerns or 0) + text_hits,
                "concern_note": note_hits,
                "concern_evidence": evidence_hits,
                "concern_audit": int(audit or 0),
            }

    def count_older_than(self, data_class: str, cutoff: float) -> int | None:
        return None  # no retention class is defined for safeguarding records yet (M-Gov)

    def blockers(self) -> list[str]:
        return []
