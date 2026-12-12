"""Ports the records context depends on. Adapters implement them; nothing here imports another
context. Learning (the progression engine's facts), identity (ownership, consent, names), school
(a teacher's classes), the curriculum pack catalogue and any examinations module are reached only
through these protocols, wired in the composition root (``main.py``)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Protocol

from ..domain.academic import Calendar, ExamResultFact, GradeFacts, GradeNames
from ..domain.document import AcademicDocument, CardSignature

# ------------------------------------------------------------------------------- persistence


class DocumentRepository(Protocol):
    """Issued documents. Append-only: there is no update; erasure is the privacy context's."""

    def add(self, doc: AcademicDocument) -> None: ...
    def get(self, document_id: str) -> AcademicDocument | None: ...
    def for_student(self, student_ref: str) -> list[AcademicDocument]: ...
    def successor_of(self, document_id: str) -> str | None: ...


class CardSignatureRepository(Protocol):
    """Signatures over reporting-context report cards. Append-only, one per card."""

    def add(self, sig: CardSignature) -> None: ...
    def get(self, card_id: str) -> CardSignature | None: ...
    def for_student(self, student_ref: str) -> list[CardSignature]: ...


class RecordsUnitOfWork(Protocol):
    @property
    def documents(self) -> DocumentRepository: ...
    @property
    def signatures(self) -> CardSignatureRepository: ...

    def commit(self) -> None: ...
    def __enter__(self) -> RecordsUnitOfWork: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...


# ------------------------------------------------------------------------- other contexts


class LearningFacts(Protocol):
    """The progression engine's facts (learning context), read-only."""

    def current_grade_key(self, student_ref: str) -> str: ...

    def grade_facts(self, student_ref: str, grade_keys: Sequence[str]) -> list[GradeFacts]: ...


class ExaminationResults(Protocol):
    """End-of-grade examination results and promotions, as the examinations module (learning
    context, EXAMINATION_CONTRACT) recorded them. Read-only: nothing here writes or re-scores."""

    def results(self, student_ref: str) -> list[tuple[str, ExamResultFact]]:
        """``(grade_key, result)`` pairs for the learner's submitted sittings."""

    def promotions(self, student_ref: str) -> dict[str, dict[str, Any]]:
        """``{grade_key: {"promoted_at", "overall_percent"}}`` (internal promotions)."""


class ReportCards(Protocol):
    """The reporting context's report cards (REPORT_CARD_CONTRACT) — the one report-card
    implementation. Records names the period, asks reporting to issue (system issuer), and signs."""

    def system_card(self, student_ref: str, period_start: int, period_end: int) -> dict[str, Any]:
        """The current system card of that exact period, issuing it if none exists yet
        (``card_id``, ``content_hash``, ``hash_verified``, ...). Reporting's own Problems
        (open period, learner not eligible) pass through."""

    def integrity(self, card_id: str) -> dict[str, Any] | None:
        """``{"card_id", "student_ref", "content_hash", "hash_verified", "status",
        "period_start", "period_end"}`` for a stored card, or None. No access check: callers
        check the relationship (or reveal only valid / invalid)."""


@dataclass(frozen=True)
class PackProfile:
    """What the records context needs from a curriculum pack."""

    pack_id: str
    grade_keys: tuple[str, ...]
    roster: Mapping[str, tuple[str, ...]]
    calendar: Calendar
    pass_mark: int = 70
    grade_labels: Mapping[str, Mapping[str, str]] = field(default_factory=dict)

    @property
    def names(self) -> GradeNames:
        """The pack's grade scheme: its grade order and labels."""
        return GradeNames(self.grade_keys, self.grade_labels)


class PackCatalog(Protocol):
    def profile(self, pack_id: str) -> PackProfile: ...


class LearnerDirectory(Protocol):
    """Identity (and, for teachers, school), read live — never cached."""

    def guardian_of(self, student_ref: str) -> str | None: ...

    def display_name(self, student_ref: str) -> str | None: ...

    def learning_refusal(self, student_ref: str) -> str | None:
        """None while the learner has an active account and live learning consent; otherwise
        ``inactive`` or ``consent_withdrawn``."""

    def teacher_sees(self, teacher_ref: str, student_ref: str) -> bool:
        """In one of the teacher's own classes and visible now (consent + progress sharing)."""


class PublicKeyRing(Protocol):
    """Public verification keys by ``kid`` (the current signer's plus retired ones)."""

    def keys(self) -> Mapping[str, bytes]: ...

    def jwks(self) -> dict[str, list[dict[str, str]]]: ...


class NoExaminations:
    """No examinations module wired: no results (never invented)."""

    def results(self, student_ref: str) -> list[tuple[str, ExamResultFact]]:
        return []

    def promotions(self, student_ref: str) -> dict[str, dict[str, Any]]:
        return {}
