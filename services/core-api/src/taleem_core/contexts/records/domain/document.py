"""Issued academic documents (pure): canonical JSON, content hash, signature, verification.

An issued report card or transcript is an **immutable snapshot**:

* ``body_json`` — the body as canonical JSON (sorted keys, no insignificant whitespace, UTF-8,
  no NaN). Exactly these bytes are stored.
* ``content_hash`` — SHA-256 (lower-case hex) of those bytes.
* ``signature`` — Ed25519 over ``signing_payload(document_id, content_hash)`` (a domain-separated
  message, so a signature over a document can never be replayed as a token or an offline-package
  signature), made by the platform ``Signer`` port and addressed by ``signing_kid``.

Verification recomputes everything from the stored bytes: the hash covers the body, the body is
canonical and names the same document, learner, kind, grade, year, period and predecessor as the
row it is stored in, and the signature verifies with the public key of ``signing_kid``. A changed
byte anywhere fails it. A correction (or a fresh issue for the same slot) is a new document that
``supersedes`` the old one; nothing issued is ever edited.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from ....platform import ed25519
from ....platform.ids import uuid7
from .academic import KINDS, RECORD_FORMAT

DOC_PREFIX = "acr_"
SIGNATURE_CONTEXT = b"taleem.academic-record.signature/1"
ALG_EDDSA = "EdDSA"
DEV_KID_PREFIX = "dev-"


class DocumentSigner(Protocol):
    """What issuing needs from the platform signer port (``auth.signer.Signer`` satisfies it)."""

    @property
    def kid(self) -> str: ...

    @property
    def algorithm(self) -> str: ...

    def sign(self, message: bytes) -> bytes: ...


def canonical_json(body: Mapping[str, Any]) -> str:
    return json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def content_hash(canonical: str) -> str:
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def signing_payload(document_id: str, digest: str) -> bytes:
    return b"\n".join((SIGNATURE_CONTEXT, document_id.encode("utf-8"), digest.encode("ascii")))


def new_document_id() -> str:
    return f"{DOC_PREFIX}{uuid7()}"


def is_development_key(kid: str) -> bool:
    return kid.startswith(DEV_KID_PREFIX)


@dataclass(frozen=True)
class AcademicDocument:
    """An issued document. Every field is fixed at issue."""

    document_id: str
    kind: str
    student_ref: str
    grade_key: str  # "" for a transcript
    academic_year: str  # "" for a transcript
    period_key: str  # "" for a transcript
    body_json: str
    content_hash: str
    signature: str  # hex
    signing_kid: str
    signing_alg: str
    supersedes: str | None
    issued_at: float
    requested_by_role: str

    @staticmethod
    def issue(
        body: Mapping[str, Any], signer: DocumentSigner, *, requested_by_role: str
    ) -> AcademicDocument:
        document_id = body.get("document_id")
        if not isinstance(document_id, str) or not document_id.startswith(DOC_PREFIX):
            raise ValueError("an issued document needs its document_id in the body")
        if body.get("format") != RECORD_FORMAT or body.get("kind") not in KINDS:
            raise ValueError("not an academic-record body")
        if signer.algorithm != ALG_EDDSA:
            raise ValueError("academic records are signed with EdDSA only")
        canonical = canonical_json(body)
        digest = content_hash(canonical)
        signature = signer.sign(signing_payload(document_id, digest))
        period = body.get("period")
        return AcademicDocument(
            document_id=document_id,
            kind=str(body["kind"]),
            student_ref=str(body["student_ref"]),
            grade_key=str(body.get("grade_key") or ""),
            academic_year=str(body.get("academic_year") or ""),
            period_key=str(period.get("key") or "") if isinstance(period, Mapping) else "",
            body_json=canonical,
            content_hash=digest,
            signature=signature.hex(),
            signing_kid=signer.kid,
            signing_alg=signer.algorithm,
            supersedes=body.get("supersedes"),
            issued_at=float(body["issued_at"]),
            requested_by_role=requested_by_role,
        )

    @property
    def body(self) -> dict[str, Any]:
        try:
            loaded = json.loads(self.body_json)
        except ValueError:
            return {}
        return loaded if isinstance(loaded, dict) else {}

    @property
    def development_key(self) -> bool:
        return is_development_key(self.signing_kid)

    def integrity_ok(self) -> bool:
        """The hash covers exactly the stored bytes, the bytes are canonical, and the body names
        the same document as the row it is stored in."""
        if not hmac.compare_digest(content_hash(self.body_json), self.content_hash):
            return False
        body = self.body
        if not body or canonical_json(body) != self.body_json:
            return False
        period = body.get("period")
        period_key = str(period.get("key") or "") if isinstance(period, Mapping) else ""
        return (
            body.get("document_id") == self.document_id
            and body.get("kind") == self.kind
            and body.get("student_ref") == self.student_ref
            and str(body.get("grade_key") or "") == self.grade_key
            and str(body.get("academic_year") or "") == self.academic_year
            and period_key == self.period_key
            and body.get("supersedes") == self.supersedes
            and body.get("accredited") is False
        )

    def signature_ok(self, public_keys: Mapping[str, bytes]) -> bool:
        key = public_keys.get(self.signing_kid)
        if key is None or self.signing_alg != ALG_EDDSA:
            return False
        try:
            raw = bytes.fromhex(self.signature)
        except ValueError:
            return False
        if len(raw) != 64:
            return False
        return ed25519.verify(raw, signing_payload(self.document_id, self.content_hash), key)

    def verify(self, public_keys: Mapping[str, bytes]) -> bool:
        return self.integrity_ok() and self.signature_ok(public_keys)

    def matches(self, claimed_hash: str) -> bool:
        """The hash a holder presents is this document's (constant-time)."""
        claimed = (claimed_hash or "").strip().lower()
        return len(claimed) == 64 and hmac.compare_digest(claimed, self.content_hash)


def current_documents(docs: list[AcademicDocument]) -> list[AcademicDocument]:
    """The documents nothing supersedes (one per slot)."""
    replaced = {d.supersedes for d in docs if d.supersedes}
    return [d for d in docs if d.document_id not in replaced]


def slot_of(doc: AcademicDocument) -> tuple[str, str, str, str]:
    return (doc.kind, doc.grade_key, doc.academic_year, doc.period_key)


@dataclass(frozen=True)
class CardSignature:
    """Taleem's signature over a reporting-context report card (REPORT_CARD_CONTRACT): the card
    itself (body + hash) stays where it was issued; this binds its id and hash to a key. Fixed at
    signing. ``grade_key`` / ``academic_year`` / ``period_key`` say which calendar slot it was
    issued for (informational; the signature covers the id and hash only)."""

    card_id: str
    student_ref: str
    content_hash: str
    signature: str  # hex
    signing_kid: str
    signing_alg: str
    signed_at: float
    grade_key: str
    academic_year: str
    period_key: str
    requested_by_role: str

    @staticmethod
    def sign(
        *,
        card_id: str,
        student_ref: str,
        card_hash: str,
        signer: DocumentSigner,
        signed_at: float,
        grade_key: str,
        academic_year: str,
        period_key: str,
        requested_by_role: str,
    ) -> CardSignature:
        if signer.algorithm != ALG_EDDSA:
            raise ValueError("academic records are signed with EdDSA only")
        if len(card_hash) != 64:
            raise ValueError("a report card hash is 64 hex characters")
        return CardSignature(
            card_id=card_id,
            student_ref=student_ref,
            content_hash=card_hash,
            signature=signer.sign(signing_payload(card_id, card_hash)).hex(),
            signing_kid=signer.kid,
            signing_alg=signer.algorithm,
            signed_at=float(signed_at),
            grade_key=grade_key,
            academic_year=academic_year,
            period_key=period_key,
            requested_by_role=requested_by_role,
        )

    @property
    def development_key(self) -> bool:
        return is_development_key(self.signing_kid)

    def verify(self, card_hash: str, public_keys: Mapping[str, bytes]) -> bool:
        """The card's current hash is the one signed, and the signature verifies."""
        if not hmac.compare_digest((card_hash or "").lower(), self.content_hash):
            return False
        key = public_keys.get(self.signing_kid)
        if key is None or self.signing_alg != ALG_EDDSA:
            return False
        try:
            raw = bytes.fromhex(self.signature)
        except ValueError:
            return False
        return len(raw) == 64 and ed25519.verify(
            raw, signing_payload(self.card_id, self.content_hash), key
        )

    def matches(self, claimed_hash: str) -> bool:
        claimed = (claimed_hash or "").strip().lower()
        return len(claimed) == 64 and hmac.compare_digest(claimed, self.content_hash)
