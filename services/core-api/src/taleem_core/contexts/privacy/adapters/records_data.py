"""Records store: a learner's issued academic documents (report cards and transcripts).

Two records tables name a learner, and only by the pseudonymous ``student_ref``:

- ``records.report_card_signature`` — Taleem's signatures over the learner's reporting-context
  report cards (id, hash, key id, signature; the card itself is ``reporting.report_card``).
  Exported and erased with the learner.
- ``records.academic_document`` — issued, signed transcripts (C2 learning records,
  ACADEMIC_RECORDS_CONTRACT §6). Exported to the guardian with the stored body, its
  ``content_hash``, its signature and whether the hash still matches, and erased with the learner
  (the whole supersede chain belongs to one learner, so one statement removes it). After erasure
  the public verify route answers ``valid: false`` for those documents. For retention they are
  ``learning_records``, dated by ``issued_at`` (purge stays disabled until M-Gov sets the period).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from ...records.adapters.persistence.models import AcademicDocumentRow, ReportCardSignatureRow
from ..domain.policy import RetainedSet
from ._rows import affected, row_dict


def _doc(row: AcademicDocumentRow) -> dict[str, Any]:
    out = row_dict(row, exclude=("body",))
    try:
        out["body"] = json.loads(row.body)
    except ValueError:
        out["body"] = row.body
    out["hash_verified"] = hashlib.sha256(row.body.encode()).hexdigest() == row.content_hash
    return out


class RecordsLearnerData:
    name = "records"

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def covers(self) -> tuple[str, ...]:
        return ("records.academic_document", "records.report_card_signature")

    def export(self, student_ref: str) -> dict[str, Any]:
        with self._sf() as s:
            rows = s.scalars(
                select(AcademicDocumentRow)
                .where(AcademicDocumentRow.student_ref == student_ref)
                .order_by(AcademicDocumentRow.issued_at, AcademicDocumentRow.document_id)
            ).all()
            sigs = s.scalars(
                select(ReportCardSignatureRow)
                .where(ReportCardSignatureRow.student_ref == student_ref)
                .order_by(ReportCardSignatureRow.signed_at, ReportCardSignatureRow.card_id)
            ).all()
            return {
                "academic_documents": [_doc(r) for r in rows],
                "report_card_signatures": [row_dict(r) for r in sigs],
                "withheld": [],
            }

    def erase(self, student_ref: str, retained: RetainedSet) -> dict[str, int]:
        with self._sf() as s, s.begin():
            docs = s.execute(
                delete(AcademicDocumentRow).where(AcademicDocumentRow.student_ref == student_ref)
            )
            sigs = s.execute(
                delete(ReportCardSignatureRow).where(
                    ReportCardSignatureRow.student_ref == student_ref
                )
            )
        return {"academic_document": affected(docs), "report_card_signature": affected(sigs)}

    def remaining(self, student_ref: str) -> dict[str, int]:
        with self._sf() as s:
            n = s.scalar(
                select(func.count())
                .select_from(AcademicDocumentRow)
                .where(AcademicDocumentRow.student_ref == student_ref)
            )
            m = s.scalar(
                select(func.count())
                .select_from(ReportCardSignatureRow)
                .where(ReportCardSignatureRow.student_ref == student_ref)
            )
            return {"academic_document": int(n or 0), "report_card_signature": int(m or 0)}

    def count_older_than(self, data_class: str, cutoff: float) -> int | None:
        """Issued documents are learner records (``learning_records``); dry-run counting only."""
        if data_class != "learning_records":
            return None
        with self._sf() as s:
            return int(
                s.scalar(
                    select(func.count())
                    .select_from(AcademicDocumentRow)
                    .where(AcademicDocumentRow.issued_at < cutoff)
                )
                or 0
            )

    def blockers(self) -> list[str]:
        return []
