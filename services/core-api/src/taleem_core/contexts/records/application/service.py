"""RecordsService — the academic journey, signed report cards, transcripts and verification.

ACADEMIC_RECORDS_CONTRACT.md. Rules:

1. **Derived, never typed.** Every figure comes from the progression engine's facts (learning),
   the end-of-grade examination results and promotions the examinations module recorded
   (read-only), and the curriculum pack's requirements. There is no input for a grade or score.
2. **One report-card implementation.** Report cards are the reporting context's
   (REPORT_CARD_CONTRACT, ``derive/3`` with examinations). Records names the term / year period
   from the pack calendar, asks reporting for that period's system card (issued if none exists)
   and **signs** it; the card's body and hash never leave reporting.
3. **Relationship-scoped.** The PDP answers "may this role reach academic records at all"; this
   service settles *which learner*: a learner only themself; a guardian only their own child, and
   only while the child's learning consent is live; a teacher (read only) only a learner in one of
   their own classes whom they may see now. Another family's child, another teacher's learner or
   an unknown document is a 404, so a probe cannot confirm a record exists.
4. **Immutable, signed snapshots.** A transcript is canonical JSON + SHA-256 + an Ed25519
   signature (platform signer port); a new one supersedes the current one, nothing is edited. A
   report card's signature binds the card id to its hash. Without a signer (production with no
   records key) issuing is refused (503) rather than producing an unsigned record.
5. **Public verification answers only valid / invalid** (plus kind, issue time and whether it was
   superseded when valid) — never the learner, the grades or the name.
6. **Not accredited.** Every record and response carries ``NOT_ACCREDITED``.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Any

from ....platform.concurrency import ConcurrencyConflictError
from ....platform.errors import Problem, conflict, forbidden, not_found
from ..domain.academic import (
    KIND_REPORT_CARD,
    NOT_ACCREDITED,
    GradeFacts,
    GradeRequirements,
    RecordsError,
    requirements_for,
    transcript_body,
)
from ..domain.document import (
    DOC_PREFIX,
    AcademicDocument,
    CardSignature,
    DocumentSigner,
    current_documents,
    new_document_id,
    slot_of,
)
from .ports import (
    ExaminationResults,
    LearnerDirectory,
    LearningFacts,
    PackCatalog,
    PackProfile,
    PublicKeyRing,
    RecordsUnitOfWork,
    ReportCards,
)

ISSUER_ROLES = ("student", "guardian")
CARD_PREFIX = "rpc_"  # reporting's card ids (REPORT_CARD_CONTRACT)
_MAX_ID = 64


def _problem(exc: RecordsError) -> Problem:
    return Problem(exc.status, exc.code, "Academic records", str(exc))


def _not_found() -> Problem:
    return not_found("record not found")


class RecordsService:
    def __init__(
        self,
        uow_factory: Callable[[], RecordsUnitOfWork],
        *,
        learning: LearningFacts,
        examinations: ExaminationResults,
        report_cards: ReportCards,
        packs: PackCatalog,
        learners: LearnerDirectory,
        signer: DocumentSigner | None,
        keyring: PublicKeyRing,
        clock: Callable[[], float],
    ) -> None:
        self._uow = uow_factory
        self._learning = learning
        self._exams = examinations
        self._cards = report_cards
        self._packs = packs
        self._learners = learners
        self._signer = signer
        self._keyring = keyring
        self._now = clock

    # ------------------------------------------------------------------------- access

    def require_reader(self, *, role: str, actor_ref: str, student_ref: str) -> None:
        """Which learner this actor may read (deny by default; see rule 3)."""
        if not student_ref or len(student_ref) > _MAX_ID:
            raise _not_found()
        if role == "student":
            if actor_ref != student_ref:
                raise forbidden("not permitted to access another learner's data")
            return
        if role == "guardian":
            if self._learners.guardian_of(student_ref) != actor_ref:
                raise _not_found()
            if self._learners.learning_refusal(student_ref) is not None:
                raise Problem(
                    403,
                    "CONSENT_REQUIRED",
                    "Academic records",
                    "the child's learning consent is not live; records are paused",
                )
            return
        if role == "teacher":
            if not self._learners.teacher_sees(actor_ref, student_ref):
                raise _not_found()
            return
        raise _not_found()

    def require_issuer(self, *, role: str, actor_ref: str, student_ref: str) -> None:
        if role not in ISSUER_ROLES:
            raise forbidden(f"role '{role}' may not issue academic records")
        self.require_reader(role=role, actor_ref=actor_ref, student_ref=student_ref)

    # ---------------------------------------------------------------------- the journey

    def _journey(
        self, student_ref: str
    ) -> tuple[str, PackProfile, list[tuple[GradeFacts, GradeRequirements]]]:
        current = self._learning.current_grade_key(student_ref)
        (first,) = self._learning.grade_facts(student_ref, [current])
        profile = self._packs.profile(first.pack_id)
        exams: dict[str, list[Any]] = {}
        for grade_key, result in self._exams.results(student_ref):
            exams.setdefault(grade_key, []).append(result)
        others = [g for g in profile.grade_keys if g != current]
        facts = [first, *self._learning.grade_facts(student_ref, others)] if others else [first]
        out: list[tuple[GradeFacts, GradeRequirements]] = []
        for f in facts:
            with_exams = dataclasses.replace(f, examinations=tuple(exams.get(f.grade_key, ())))
            req = requirements_for(
                f.grade_key, profile.roster, with_exams, pass_mark=profile.pass_mark
            )
            out.append((with_exams, req))
        out.sort(key=lambda pair: profile.names.rank(pair[0].grade_key))
        return current, profile, out

    def _profile(self, student_ref: str) -> tuple[str, PackProfile]:
        current = self._learning.current_grade_key(student_ref)
        (first,) = self._learning.grade_facts(student_ref, [current])
        return current, self._packs.profile(first.pack_id)

    def overview(self, student_ref: str) -> dict[str, Any]:
        """The live (unsigned) journey: every grade's standing now, the academic calendar, and
        the documents issued so far. Labelled as derived and not issued."""
        now = self._now()
        current, profile, grades = self._journey(student_ref)
        year = profile.calendar.year_of(now)
        live = transcript_body(
            document_id="",
            student_ref=student_ref,
            learner_display_name="",
            grades=grades,
            current_grade_key=current,
            calendar=profile.calendar,
            issued_at=now,
            supersedes=None,
            report_cards=self._card_refs(student_ref),
            promotions=self._exams.promotions(student_ref),
            names=profile.names,
        )
        return {
            "student_ref": student_ref,
            "current_grade_key": current,
            "curriculum_pack": profile.pack_id,
            "academic_year": year,
            "periods": [
                {
                    "key": p.key,
                    "name": p.name,
                    "start": p.start,
                    "end": p.end,
                    "current": p.contains(now),
                    "closed": p.end <= now,
                }
                for p in profile.calendar.periods(year)
            ],
            "grades": live["grades"],
            "totals": live["totals"],
            "documents": self.documents(student_ref),
            "issued": False,
            "signing_available": self._signer is not None,
            "notice": dict(NOT_ACCREDITED),
            "accredited": False,
            "derived_at": round(now, 3),
        }

    # ---------------------------------------------------------------------------- issue

    def _eligible_signer(self, student_ref: str) -> DocumentSigner:
        if self._signer is None:
            raise Problem(
                503,
                "RECORDS_SIGNING_UNAVAILABLE",
                "Academic records",
                "no records signing key is configured; documents cannot be issued",
            )
        refusal = self._learners.learning_refusal(student_ref)
        if refusal is not None:
            raise Problem(
                403,
                "LEARNER_NOT_ELIGIBLE",
                "Academic records",
                f"records are not issued for this learner now ({refusal})",
            )
        return self._signer

    def issue_report_card(
        self,
        student_ref: str,
        *,
        period_key: str,
        academic_year: str | None = None,
        requested_by_role: str,
    ) -> dict[str, Any]:
        """The reporting context's system card for one term (or the whole academic year) of the
        pack calendar — issued there if none exists (closed periods only, reporting's rule) —
        signed here. Asking again returns the same signed card."""
        signer = self._eligible_signer(student_ref)
        now = self._now()
        current, profile = self._profile(student_ref)
        year = academic_year or profile.calendar.year_of(now)
        try:
            period = profile.calendar.period(year, period_key)
        except RecordsError as exc:
            raise _problem(exc) from exc
        if period.end > now:
            raise Problem(
                422,
                "PERIOD_NOT_CLOSED",
                "Academic records",
                "a report card is issued once its period has ended",
            )
        card = self._cards.system_card(student_ref, period.start, period.end)
        card_id = str(card["card_id"])
        if not card.get("hash_verified"):
            raise Problem(
                409, "CARD_INTEGRITY", "Academic records", "the report card no longer verifies"
            )
        with self._uow() as uow:
            existing = uow.signatures.get(card_id)
            if existing is None:
                existing = CardSignature.sign(
                    card_id=card_id,
                    student_ref=student_ref,
                    card_hash=str(card["content_hash"]),
                    signer=signer,
                    signed_at=now,
                    grade_key=current,
                    academic_year=year,
                    period_key=period.key,
                    requested_by_role=requested_by_role,
                )
                uow.signatures.add(existing)
                try:
                    uow.commit()
                except ConcurrencyConflictError:
                    existing = None
        if existing is None:  # a concurrent request signed it first
            with self._uow() as uow:
                existing = uow.signatures.get(card_id)
            if existing is None:
                raise conflict("report card signing conflict; please retry")
        return {**self._signature_view(existing), "card": card}

    def issue_transcript(self, student_ref: str, *, requested_by_role: str) -> dict[str, Any]:
        signer = self._eligible_signer(student_ref)
        now = self._now()
        current, profile, grades = self._journey(student_ref)
        name = self._learners.display_name(student_ref) or ""
        cards = self._card_refs(student_ref)
        promotions = self._exams.promotions(student_ref)
        document_id = new_document_id()

        def build(supersedes: str | None) -> AcademicDocument:
            body = transcript_body(
                document_id=document_id,
                student_ref=student_ref,
                learner_display_name=name,
                grades=grades,
                current_grade_key=current,
                calendar=profile.calendar,
                issued_at=now,
                supersedes=supersedes,
                report_cards=cards,
                promotions=promotions,
                names=profile.names,
            )
            return AcademicDocument.issue(body, signer, requested_by_role=requested_by_role)

        with self._uow() as uow:
            probe = build(None)
            head = next(
                (
                    d
                    for d in current_documents(uow.documents.for_student(student_ref))
                    if slot_of(d) == slot_of(probe)
                ),
                None,
            )
            doc = probe if head is None else build(head.document_id)
            uow.documents.add(doc)
            try:
                uow.commit()
            except ConcurrencyConflictError as exc:
                raise conflict("a transcript was issued at the same time; please retry") from exc
        return self._view(doc, successor=None, include_body=True)

    # ----------------------------------------------------------------------------- read

    def _card_refs(self, student_ref: str) -> list[dict[str, Any]]:
        """Signed report cards cited by id and hash (the transcript's evidence of each period)."""
        with self._uow() as uow:
            sigs = uow.signatures.for_student(student_ref)
        return [
            {
                "card_id": s.card_id,
                "content_hash": s.content_hash,
                "grade_key": s.grade_key,
                "academic_year": s.academic_year,
                "period_key": s.period_key,
                "signed_at": round(s.signed_at, 3),
            }
            for s in sigs
        ]

    def documents(self, student_ref: str) -> list[dict[str, Any]]:
        """Signed report cards and issued transcripts, newest first (no bodies)."""
        with self._uow() as uow:
            docs = uow.documents.for_student(student_ref)
            sigs = uow.signatures.for_student(student_ref)
        replaced = {d.supersedes: d.document_id for d in docs if d.supersedes}
        views = [
            self._view(d, successor=replaced.get(d.document_id), include_body=False) for d in docs
        ] + [self._signature_view(s) for s in sigs]
        return sorted(views, key=lambda v: (v["issued_at"], v["document_id"]), reverse=True)

    def document(self, *, document_id: str, role: str, actor_ref: str) -> dict[str, Any]:
        """One issued transcript (body, hash, signature, live verification) or one report-card
        signature (the card itself is read through reporting)."""
        if len(document_id) > _MAX_ID:
            raise _not_found()
        view: dict[str, Any] | None = None
        owner = ""
        with self._uow() as uow:
            if document_id.startswith(DOC_PREFIX):
                doc = uow.documents.get(document_id)
                if doc is not None:
                    owner = doc.student_ref
                    view = self._view(
                        doc,
                        successor=uow.documents.successor_of(document_id),
                        include_body=True,
                    )
            elif document_id.startswith(CARD_PREFIX):
                sig = uow.signatures.get(document_id)
                if sig is not None:
                    owner = sig.student_ref
                    view = self._signature_view(sig)
        if view is None:
            raise _not_found()
        try:
            self.require_reader(role=role, actor_ref=actor_ref, student_ref=owner)
        except Problem as exc:
            if exc.code == "CONSENT_REQUIRED":
                raise
            raise _not_found() from exc
        return view

    # --------------------------------------------------------------------------- verify

    def verify(self, *, document_id: str, content_hash: str) -> dict[str, Any]:
        """Public: is this the document Taleem issued under this id? Nothing else is revealed;
        an unknown id and a wrong hash are the same answer."""
        now = self._now()
        valid = False
        extra: dict[str, Any] = {}
        if len(document_id) <= _MAX_ID and document_id.startswith(DOC_PREFIX):
            with self._uow() as uow:
                doc = uow.documents.get(document_id)
                successor = uow.documents.successor_of(document_id) if doc else None
            if doc is not None and doc.matches(content_hash) and doc.verify(self._keyring.keys()):
                valid = True
                extra = {
                    "kind": doc.kind,
                    "issued_at": round(doc.issued_at, 3),
                    "superseded": successor is not None,
                    "signing_kid": doc.signing_kid,
                    "development_key": doc.development_key,
                }
        elif len(document_id) <= _MAX_ID and document_id.startswith(CARD_PREFIX):
            with self._uow() as uow:
                sig = uow.signatures.get(document_id)
            card = self._cards.integrity(document_id) if sig is not None else None
            if (
                sig is not None
                and card is not None
                and card.get("hash_verified") is True
                and card.get("student_ref") == sig.student_ref
                and sig.matches(content_hash)
                and sig.verify(str(card.get("content_hash") or ""), self._keyring.keys())
            ):
                valid = True
                extra = {
                    "kind": KIND_REPORT_CARD,
                    "issued_at": round(sig.signed_at, 3),
                    "superseded": card.get("status") == "superseded",
                    "signing_kid": sig.signing_kid,
                    "development_key": sig.development_key,
                }
        return {
            "valid": valid,
            "checked_at": round(now, 3),
            "notice": dict(NOT_ACCREDITED),
            "accredited": False,
            **extra,
        }

    def signing_keys(self) -> dict[str, list[dict[str, str]]]:
        return self._keyring.jwks()

    # ---------------------------------------------------------------------------- views

    def _signature_view(self, sig: CardSignature) -> dict[str, Any]:
        card = self._cards.integrity(sig.card_id)
        verified = (
            card is not None
            and card.get("hash_verified") is True
            and sig.verify(str(card.get("content_hash") or ""), self._keyring.keys())
        )
        return {
            "document_id": sig.card_id,
            "kind": KIND_REPORT_CARD,
            "grade_key": sig.grade_key,
            "academic_year": sig.academic_year,
            "period_key": sig.period_key,
            "period_start": card.get("period_start") if card else None,
            "period_end": card.get("period_end") if card else None,
            "issued_at": round(sig.signed_at, 3),
            "supersedes": None,
            "superseded_by": None,
            "status": "superseded" if (card or {}).get("status") == "superseded" else "current",
            "content_hash": sig.content_hash,
            "signature": {
                "alg": sig.signing_alg,
                "kid": sig.signing_kid,
                "value": sig.signature,
                "development_key": sig.development_key,
            },
            "verified": verified,
            "verify_href": "/v1/records/verify",
            "card_href": f"/v1/reporting/report-cards/{sig.card_id}",
            "notice": dict(NOT_ACCREDITED),
            "accredited": False,
        }

    def _view(
        self, doc: AcademicDocument, *, successor: str | None, include_body: bool
    ) -> dict[str, Any]:
        out: dict[str, Any] = {
            "document_id": doc.document_id,
            "kind": doc.kind,
            "grade_key": doc.grade_key or None,
            "academic_year": doc.academic_year or None,
            "period_key": doc.period_key or None,
            "issued_at": round(doc.issued_at, 3),
            "supersedes": doc.supersedes,
            "superseded_by": successor,
            "status": "superseded" if successor else "current",
            "content_hash": doc.content_hash,
            "signature": {
                "alg": doc.signing_alg,
                "kid": doc.signing_kid,
                "value": doc.signature,
                "development_key": doc.development_key,
            },
            "verified": doc.verify(self._keyring.keys()),
            "verify_href": "/v1/records/verify",
            "notice": dict(NOT_ACCREDITED),
            "accredited": False,
        }
        if include_body:
            out["body"] = doc.body
            out["body_canonical"] = doc.body_json
        return out
