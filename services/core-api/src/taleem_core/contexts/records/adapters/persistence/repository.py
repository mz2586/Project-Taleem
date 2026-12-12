"""SQL repository for issued academic documents (append-only: no update path exists)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...domain.document import AcademicDocument, CardSignature
from .models import AcademicDocumentRow, ReportCardSignatureRow


def to_document(row: AcademicDocumentRow) -> AcademicDocument:
    return AcademicDocument(
        document_id=row.document_id,
        kind=row.kind,
        student_ref=row.student_ref,
        grade_key=row.grade_key,
        academic_year=row.academic_year,
        period_key=row.period_key,
        body_json=row.body,
        content_hash=row.content_hash,
        signature=row.signature,
        signing_kid=row.signing_kid,
        signing_alg=row.signing_alg,
        supersedes=row.supersedes,
        issued_at=row.issued_at,
        requested_by_role=row.requested_by_role,
    )


class SqlDocumentRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def add(self, doc: AcademicDocument) -> None:
        self._s.add(
            AcademicDocumentRow(
                document_id=doc.document_id,
                kind=doc.kind,
                student_ref=doc.student_ref,
                grade_key=doc.grade_key,
                academic_year=doc.academic_year,
                period_key=doc.period_key,
                body=doc.body_json,
                content_hash=doc.content_hash,
                signature=doc.signature,
                signing_kid=doc.signing_kid,
                signing_alg=doc.signing_alg,
                supersedes=doc.supersedes,
                issued_at=doc.issued_at,
                requested_by_role=doc.requested_by_role,
            )
        )

    def get(self, document_id: str) -> AcademicDocument | None:
        row = self._s.get(AcademicDocumentRow, document_id)
        return to_document(row) if row is not None else None

    def for_student(self, student_ref: str) -> list[AcademicDocument]:
        rows = self._s.scalars(
            select(AcademicDocumentRow)
            .where(AcademicDocumentRow.student_ref == student_ref)
            .order_by(AcademicDocumentRow.issued_at, AcademicDocumentRow.document_id)
        )
        return [to_document(r) for r in rows]

    def successor_of(self, document_id: str) -> str | None:
        return self._s.scalar(
            select(AcademicDocumentRow.document_id).where(
                AcademicDocumentRow.supersedes == document_id
            )
        )


_SIG_FIELDS = (
    "card_id",
    "student_ref",
    "content_hash",
    "signature",
    "signing_kid",
    "signing_alg",
    "signed_at",
    "grade_key",
    "academic_year",
    "period_key",
    "requested_by_role",
)


def to_signature(row: ReportCardSignatureRow) -> CardSignature:
    return CardSignature(**{f: getattr(row, f) for f in _SIG_FIELDS})


class SqlCardSignatureRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def add(self, sig: CardSignature) -> None:
        self._s.add(ReportCardSignatureRow(**{f: getattr(sig, f) for f in _SIG_FIELDS}))

    def get(self, card_id: str) -> CardSignature | None:
        row = self._s.get(ReportCardSignatureRow, card_id)
        return to_signature(row) if row is not None else None

    def for_student(self, student_ref: str) -> list[CardSignature]:
        rows = self._s.scalars(
            select(ReportCardSignatureRow)
            .where(ReportCardSignatureRow.student_ref == student_ref)
            .order_by(ReportCardSignatureRow.signed_at, ReportCardSignatureRow.card_id)
        )
        return [to_signature(r) for r in rows]
