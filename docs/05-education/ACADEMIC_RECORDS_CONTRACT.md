# Academic records contract

Status: implemented (records context, migration `0031_academic_records`). API:
`packages/contracts/records.openapi.yaml`.

**Every record is a Taleem internal record — not an accredited qualification.** Nothing in this
contract claims recognition by a board, ministry or accreditor. A completed grade is "completed in
Taleem". A promotion is internal.

## 1. What is recorded

- **The journey.** For every grade of the learner's curriculum pack, from early years (`KG`) to the
  last senior-secondary grade, records show the standing per subject:
  - lessons started, practised and mastered;
  - unit checks, with the best score and the pass mark;
  - end-of-grade examination results (submitted sittings only, read from the examinations module);
  - internal promotions.

  Everything is derived from existing facts as of a moment. There is no input for a grade or a score.
- **Grade completion** is measured against the pack roster's required subjects for the grade
  (`requirements_source: pack_roster`).
  - A required subject with nothing published is `content_unavailable`, and the grade cannot be
    completed. This is stricter than the published path's `grade_state`.
  - A grade the roster does not list falls back to the subjects on the published path
    (`published_path`), and says so.
- **Report cards** belong to the reporting context (REPORT_CARD_CONTRACT, `derive/3`, examinations
  included). There is one implementation.
  - Records names a closed period of the pack calendar: the academic year starts in
    `year_start_month`, terms are equal whole-month splits, and `year` covers the whole academic
    year.
  - Records asks reporting for that period's system card (reporting issues it if none exists) and
    signs it.
  - An open period is refused with `422 PERIOD_NOT_CLOSED`.
- **Transcript.** A cumulative snapshot of every grade. It cites each signed report card by id and
  hash.

## 2. Integrity

- A transcript is stored as canonical JSON (sorted keys, compact, UTF-8). `content_hash` is the
  SHA-256 of exactly those bytes.
- The transcript is signed with Ed25519 through the platform signer port. The signed message is
  `"taleem.academic-record.signature/1\n" + id + "\n" + hash`.
- A report-card signature uses the same message with the card id and reporting's card hash.
- Rows are immutable (a PostgreSQL trigger refuses UPDATE). A new transcript supersedes the current
  one, and one original exists per slot.
- Every read re-verifies the record (`verified`), and public keys are published as JWKS
  (`/v1/records/signing-keys`).
- **Public verification** (`POST /v1/records/verify`, rate limited) answers `valid`. When the record
  is valid, it also returns the kind, the issue time, whether it was superseded and the key id. It
  never returns the learner, a name or a figure. An unknown id and a wrong hash give the same
  answer.
  - A report card is valid only when all of these hold:
    - Taleem's signature verifies against the card's current hash;
    - reporting's own hash re-check passes;
    - the claimed hash matches.

## 3. Access (deny by default)

| Actor | Access |
|---|---|
| Learner | Themself only. Behind the consent gate; the kill switch covers `/v1/records/learners`. |
| Guardian | Their own child only, while learning consent is live (`403 CONSENT_REQUIRED` otherwise). |
| Teacher | Read only, and only a learner in one of their own classes whom they may currently see. |
| Another family, another teacher's learner, or the wrong route family | `404` |
| Other roles | `403` |
| Issuing | Learner and guardian only. |

## 4. Keys (release conditions)

- The development key (`dev-` kid, a fixed seed) is used only outside production. A production key
  ring never trusts it, and records signed with it say `development_key: true`.
- In production, a missing records key, or a development seed or kid, disables issuing
  (`503 RECORDS_SIGNING_UNAVAILABLE`). An unsigned record is never produced.
- **Before external use**, the records key must be a KMS/HSM key (FD-14). An environment seed is
  not acceptable. Retired public keys stay in `TALEEM_RECORDS_VERIFICATION_KEYS` so old records
  keep verifying.

## 5. Privacy

`records.report_card_signature` and `records.academic_document` are C2 learning records keyed by the
pseudonymous `student_ref`. They are exported and erased with the learner. After erasure,
verification answers `valid: false`.
