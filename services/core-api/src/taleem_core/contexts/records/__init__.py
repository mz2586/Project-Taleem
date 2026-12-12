"""Records context: a learner's academic records for the whole journey (ACADEMIC_RECORDS_CONTRACT).

Early years (``KG``) through senior secondary (``G1`` … ``G12``): per grade and academic year, per
subject — lessons completed and mastered, unit checks, examination results recorded by an
examinations module (read-only port; none is wired in this build) — grade completion measured
against the curriculum pack's subject roster, report cards per term or year, and a cumulative
transcript.

Issued report cards and transcripts are **immutable snapshots**: canonical JSON, a SHA-256
``content_hash``, and an Ed25519 signature over the id and hash through the platform ``Signer``
port (FD-14). Anyone holding a document can check it at the public verify route, which answers
valid / invalid and nothing about the learner. Every record says it is a **Taleem internal record
— not an accredited qualification**.

Other contexts are reached only through ``application/ports.py``, wired in ``main.py``.
"""
