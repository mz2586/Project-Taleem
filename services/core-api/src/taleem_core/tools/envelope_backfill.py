"""Encrypt existing plaintext rows under per-subject data keys (alembic 0035), or reverse it.

Run by migration ``0035_envelope_keys`` inside its transaction, and runnable on its own for a
database migrated before a KEK was configured::

    PYTHONPATH=src python -m taleem_core.tools.envelope_backfill [--batch-size N] [--reverse]

- **Idempotent.** A value already in the ``ev1`` envelope format is skipped, as is an empty one;
  a blind index already in place is left alone. Running it twice changes nothing the second time.
- **Resumable.** Rows are visited in primary-key order in batches; standalone, each batch commits,
  so an interrupted run loses at most one batch and the next run continues (already-sealed rows
  are skipped). The application reads a part-backfilled database correctly (``auth/envelope.py``
  passes an unsealed value through, and guardian sign-in also matches an un-indexed row).
- **Reversible** (``--reverse``, and the migration's ``downgrade``): every sealed value is opened
  back to plaintext and the blind indexes are reverted. Development only: it refuses (raises) on a
  value whose data key was crypto-shredded, rather than dropping it.

Prints counts only: never a value, a key or a ref.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Column, Table, select, text, update
from sqlalchemy.orm import Session

from ..auth.envelope import FieldCipher, is_blind_index, is_sealed
from ..contexts.identity.adapters.persistence.models import GuardianRow, LearnerRow
from ..contexts.identity.adapters.persistence.repository import (
    GUARDIAN_TABLE,
    LEARNER_TABLE,
    email_index,
    roster_index,
)
from ..contexts.identity.domain.accounts import roster_key
from ..contexts.safeguarding.adapters.persistence.models import (
    ConcernEvidenceRow,
    ConcernNoteRow,
    ConcernRow,
)
from ..contexts.safeguarding.adapters.persistence.repository import (
    CONCERN_TABLE,
    EVIDENCE_TABLE,
    NOTE_TABLE,
)
from ..contexts.school.adapters.persistence.models import SubmissionRow
from ..contexts.school.adapters.persistence.repository import SUBMISSION_TABLE

ERASURE_GUC = "taleem.privacy_erasure"  # the flag the 0018 evidence trigger admits


@dataclass(frozen=True)
class FieldSet:
    """The sealed columns of one table, how to find each row's subject, and its row id."""

    name: str  # the associated-data table name (``schema.table``)
    table: Table
    pk: Column[Any]
    subject: Column[Any]
    columns: tuple[str, ...]
    join: tuple[Table, Any] | None = None
    extra: tuple[str, ...] = field(default=())


def field_sets() -> tuple[FieldSet, ...]:
    g: Table = GuardianRow.__table__  # type: ignore[assignment]
    learner: Table = LearnerRow.__table__  # type: ignore[assignment]
    sub: Table = SubmissionRow.__table__  # type: ignore[assignment]
    concern: Table = ConcernRow.__table__  # type: ignore[assignment]
    note: Table = ConcernNoteRow.__table__  # type: ignore[assignment]
    evidence: Table = ConcernEvidenceRow.__table__  # type: ignore[assignment]
    on_concern = concern.c.concern_id
    return (
        FieldSet(
            GUARDIAN_TABLE,
            g,
            pk=g.c.guardian_ref,
            subject=g.c.guardian_ref,
            columns=("email", "display_name"),
            extra=("email_bidx",),
        ),
        FieldSet(
            LEARNER_TABLE,
            learner,
            pk=learner.c.student_ref,
            subject=learner.c.student_ref,
            columns=("display_name",),
            extra=("roster_key", "guardian_ref"),
        ),
        FieldSet(
            SUBMISSION_TABLE,
            sub,
            pk=sub.c.submission_id,
            subject=sub.c.student_ref,
            columns=("text", "feedback"),
        ),
        FieldSet(
            CONCERN_TABLE,
            concern,
            pk=concern.c.concern_id,
            subject=concern.c.subject_ref,
            columns=("free_text",),
        ),
        FieldSet(
            NOTE_TABLE,
            note,
            pk=note.c.note_id,
            subject=concern.c.subject_ref,
            columns=("body",),
            join=(concern, note.c.concern_id == on_concern),
        ),
        FieldSet(
            EVIDENCE_TABLE,
            evidence,
            pk=evidence.c.concern_id,
            subject=concern.c.subject_ref,
            columns=("text",),
            join=(concern, evidence.c.concern_id == on_concern),
        ),
    )


def _admit_evidence_update(session: Session, fs: FieldSet) -> None:
    """The 0018 trigger refuses every UPDATE of an evidence snapshot outside a transaction that set
    the erasure flag. Re-sealing does not change the snapshot's words (``text_sha256`` still
    matches the plaintext), and this tool is an operator action like the erasure."""
    if fs.table.name == "concern_evidence" and session.get_bind().dialect.name == "postgresql":
        session.execute(text(f"SET LOCAL {ERASURE_GUC} = 'on'"))


def _batches(
    session: Session, fs: FieldSet, batch_size: int
) -> Any:  # an iterator of row batches, in primary-key order
    last: Any = None
    columns = [fs.pk, fs.subject, *(fs.table.c[c] for c in fs.columns + fs.extra)]
    while True:
        stmt = select(*columns)
        if fs.join is not None:
            stmt = stmt.select_from(fs.table.join(fs.join[0], fs.join[1]))
        if last is not None:
            stmt = stmt.where(fs.pk > last)
        rows = session.execute(stmt.order_by(fs.pk).limit(batch_size)).all()
        if not rows:
            return
        yield rows
        last = rows[-1][0]


def _seal_row(cipher: FieldCipher, session: Session, fs: FieldSet, row: Any) -> dict[str, Any]:
    row_id, subject = row[0], row[1]
    stored = dict(zip(fs.columns + fs.extra, row[2:], strict=True))
    values: dict[str, Any] = {}
    plain: dict[str, str] = {}
    for column in fs.columns:
        value = stored[column]
        if value is None or value == "":
            continue
        if is_sealed(value):
            plain[column] = cipher.open(
                session, table=fs.name, column=column, row_id=row_id, stored=value
            )
            continue
        plain[column] = value
        values[column] = cipher.seal(
            session, subject_ref=subject, table=fs.name, column=column, row_id=row_id,
            plaintext=value,
        )  # fmt: skip
    if fs.name == GUARDIAN_TABLE and stored["email_bidx"] is None and "email" in plain:
        values["email_bidx"] = email_index(cipher, session, plain["email"])
    if fs.name == LEARNER_TABLE and not is_blind_index(stored["roster_key"]):
        name = plain.get("display_name", "")
        values["roster_key"] = roster_index(cipher, session, stored["guardian_ref"], name)
    return values


def _open_row(cipher: FieldCipher, session: Session, fs: FieldSet, row: Any) -> dict[str, Any]:
    row_id = row[0]
    stored = dict(zip(fs.columns + fs.extra, row[2:], strict=True))
    values: dict[str, Any] = {}
    for column in fs.columns:
        value = stored[column]
        if is_sealed(value):
            values[column] = cipher.open(
                session, table=fs.name, column=column, row_id=row_id, stored=value
            )
    if fs.name == GUARDIAN_TABLE and stored["email_bidx"] is not None:
        values["email_bidx"] = None
    if fs.name == LEARNER_TABLE and is_blind_index(stored["roster_key"]):
        name = values.get("display_name", stored["display_name"])
        values["roster_key"] = roster_key(name)
    return values


def _run(
    session: Session,
    cipher: FieldCipher,
    *,
    reverse: bool,
    batch_size: int,
    commit: bool,
    max_batches: int | None,
) -> dict[str, int]:
    counts: dict[str, int] = {}
    done = 0
    for fs in field_sets():
        counts[fs.name] = 0
        for rows in _batches(session, fs, batch_size):
            if max_batches is not None and done >= max_batches:
                return counts
            _admit_evidence_update(session, fs)
            for row in rows:
                values = (_open_row if reverse else _seal_row)(cipher, session, fs, row)
                if values:
                    session.execute(update(fs.table).where(fs.pk == row[0]).values(**values))
                    counts[fs.name] += 1
            done += 1
            if commit:
                session.commit()
            else:
                session.flush()
    return counts


def backfill(
    session: Session,
    cipher: FieldCipher,
    *,
    batch_size: int = 500,
    commit: bool = False,
    max_batches: int | None = None,
) -> dict[str, int]:
    """Seal every plaintext sensitive value and fill the blind indexes. Returns rows changed per
    table. ``commit=True`` commits each batch (standalone); False leaves the caller's transaction
    open (the migration). ``max_batches`` stops early (tests of resumption)."""
    return _run(
        session,
        cipher,
        reverse=False,
        batch_size=batch_size,
        commit=commit,
        max_batches=max_batches,
    )


def reverse(
    session: Session, cipher: FieldCipher, *, batch_size: int = 500, commit: bool = False
) -> dict[str, int]:
    """Open every sealed value back to plaintext and revert the blind indexes (development)."""
    return _run(
        session, cipher, reverse=True, batch_size=batch_size, commit=commit, max_batches=None
    )


def count_sealed(session: Session) -> int:
    """How many stored values are in the envelope format (the downgrade's precondition check)."""
    total = 0
    for fs in field_sets():
        for column in fs.columns:
            col = fs.table.c[column]
            total += sum(
                1
                for (value,) in session.execute(select(col).where(col.like("ev1:%"))).all()
                if is_sealed(value)
            )
    return total


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--reverse", action="store_true", help="decrypt back (development only)")
    args = parser.parse_args(argv)

    from ..auth.envelope import KekConfigurationError, kek_provider_from_settings
    from ..contexts.identity.adapters.persistence.base import (
        create_identity_engine,
        create_identity_session_factory,
    )
    from ..contexts.identity.adapters.persistence.data_keys import SqlDataKeyStore
    from ..contexts.safeguarding.adapters.persistence.base import safeguarding_engine_sharing
    from ..contexts.school.adapters.persistence.base import school_engine_sharing
    from ..platform.config import load_settings

    settings = load_settings()
    if not settings.database_url.strip():
        print("envelope_backfill: TALEEM_DATABASE_URL is unset", file=sys.stderr)
        return 2
    if args.reverse and settings.is_production:
        print("envelope_backfill: --reverse is refused in production", file=sys.stderr)
        return 2
    try:
        cipher = FieldCipher(kek_provider_from_settings(settings), SqlDataKeyStore())
    except KekConfigurationError as exc:
        print(f"envelope_backfill: {exc}", file=sys.stderr)
        return 2
    engine = school_engine_sharing(
        safeguarding_engine_sharing(create_identity_engine(settings.database_url))
    )
    with create_identity_session_factory(engine)() as session:
        run = reverse if args.reverse else backfill
        counts = run(session, cipher, batch_size=args.batch_size, commit=True)
    print({"reversed" if args.reverse else "sealed": counts})
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
