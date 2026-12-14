# Threat Model Refresh — December 2026 (whole-school scope)

| | |
| --- | --- |
| **Document ID** | 51a (refresh of [51 Threat Model](51-threat-model.md), 2026-07-19) |
| **Owner** | Security lead (role unfilled; founder until appointed) |
| **Status** | Engineering draft for review by the independent assessor (Part B) — not approved |
| **Last updated** | 2026-12-14 |
| **Related** | [13 Security](13-security-model.md) · [14 Privacy](14-privacy-model.md) · [15 Child Safety](15-child-safety-framework.md) · [Secrets and signing keys](SECRETS_AND_SIGNING_KEYS.md) · [FD-14](../decisions/FD-14-signing-key-storage.md) · [FD-03](../decisions/FD-03-ai-provider-residency.md) · [Offline security review](../../OFFLINE_SECURITY_REVIEW.md) · [Incident response](../../INCIDENT_RESPONSE.md) |

## Why a refresh

Document 51 modelled a Grade 4 vertical slice. The product is now defined as a whole AI-led school
([GLOBAL_PRODUCT_SCOPE](../GLOBAL_PRODUCT_SCOPE.md)): every grade from early years upward, guardian
consent as a live control, an AI provider boundary, offline lesson packages, school and teacher
accounts, Curriculum Studio staff accounts, and report cards that families may show to others. This
refresh re-derives the threats for that scope and maps each to the control that exists in code,
with its evidence, or to the owner of the gap. Document 51 (household as adversary, per-boundary
STRIDE) remains valid and is not repeated.

Nothing here assumes a hosting provider: FD-02 (hosting and residency) and FD-14 (key storage) are
undecided.

## 1. Assets

| Asset | Class | Where |
| --- | --- | --- |
| Learner evidence, mastery, report cards | child personal data | PostgreSQL schemas `learning`, `reporting` |
| Guardian accounts, consent records, family codes, child PINs (hashed) | identity / credential | schema `identity` |
| Safeguarding concerns, disclosures, flagged work snapshots | special category, child safety | schema `safeguarding` |
| Token signing key | key material | `env` seed today; KMS once FD-14 decides |
| Offline-package signing key | key material | seed injected as a secret |
| AI provider API key and spend | secret / financial | secret store; ledger `learning.ai_usage_ledger` |
| Published curriculum and lesson packages | integrity-critical content | schema `curriculum`, signed packages on devices |
| Audit trails | integrity / accountability | `identity.audit_event`, `school.enrolment_audit` |

## 2. Adversaries

| Adversary | Capability | New since doc 51 |
| --- | --- | --- |
| Household member (guardian, sibling) | shares the device, knows the family code, may coerce the child | Learner PIN sign-in on shared devices across all ages |
| Peer learner | in the same class; can see teacher-visible names | School classes and teacher views |
| External attacker | internet access to the API and web app | Larger public surface (school, staff, recovery routes) |
| Credential stuffer | leaked email/passphrase lists | Guardian and staff passphrase sign-in |
| Malicious or compromised insider | operator, Studio staff, safeguarding lead, cloud admin | Studio roles; lead access to flagged work |
| Compromised or lost device | holds offline packages and queued evidence | Packages for more grades; longer offline periods |
| AI provider (as a data processor) | receives whatever the adapter sends | FD-03 adapter exists (inert) |
| Third party presented with a record | sees a report card a family shares | Report cards and the FD-17 records question |
| Supply-chain attacker | a malicious dependency or build step | KMS SDK extras; more npm dependencies |

## 3. Threats, controls and gaps

Status: **controlled** (control in code with a test), **partial** (control exists, a gap remains),
**open** (no control yet), **owner** (needs a decision or an external party).

### 3.1 T-AUTH — authentication and tokens

| ID | Threat | Control and evidence | Status |
| --- | --- | --- | --- |
| AUTH-1 | Token forgery with a stolen signing key | Signer port; production KMS adapters (AWS KMS, Cloud KMS) where the key never leaves the KMS; each signature verified locally before use (`auth/kms_providers.py`, `test_kms_providers.py`) | partial: adapters ready, production key store is **owner** (FD-14/FD-02) |
| AUTH-2 | Algorithm confusion (`none`, HS256 with a public key, ES256 vs EdDSA kid swap) | Production verifier is asymmetric-only; a kid verifies only tokens of its own algorithm (`jwt_verifier.py`, `test_auth_asymmetric.py`, `test_kms_providers.py::test_algorithm_confusion…`) | controlled |
| AUTH-3 | Long-lived or replayed tokens | `exp` mandatory; learner tokens 10 minutes; refresh tokens rotate; iss/aud bound in production | controlled |
| AUTH-4 | Key rotation breaks sign-in, or a compromised key stays trusted | kid-addressed JWKS with current and previous keys; overlap and emergency procedures ([runbook §10](../../MONITORING_RUNBOOK.md)) | controlled (procedure untested on a real KMS) |
| AUTH-5 | Online guessing of PINs, passphrases, recovery codes, refresh tokens | Per-client rate limits on every public credential route, shared across instances on PostgreSQL; per-account lockout; a test fails if a new credential route lacks a limit (`test_security_hardening.py`) | controlled |
| AUTH-6 | Rate limits evaded through a spoofed client-address header | Header honoured only when `TALEEM_CLIENT_IP_HEADER` names one the edge overwrites (`test_rate_limit_client_key.py`) | partial: correct edge setting depends on FD-02 |
| AUTH-7 | Mass sign-in failure goes unnoticed | Alerts `TaleemAuthFailureSpike`, `TaleemAuthRateLimitedSpike`, `TaleemTokenSigningFailing` | partial: no alert destination (M-Safe) |

### 3.2 T-AGE — learners of every age

| ID | Threat | Control and evidence | Status |
| --- | --- | --- | --- |
| AGE-1 | Early-years children cannot manage a secret, so anyone in the household signs in as them | Family code + display name + PIN, guardian-managed; nothing a young child types identifies them; sessions short | partial: accepted household risk (doc 51 §1); assurance level stays low for all child actions |
| AGE-2 | Older learners want independence; a guardian reads what the child would not share | Disclosures and their audit trail withheld from the guardian export behind a constant notice | controlled for disclosures; age-banded privacy for older learners is **owner** (M-Gov) |
| AGE-3 | Content or AI output unsuitable for the child's age | Curriculum child-safety rule and review gates; AI output only rephrases authored content (FD-03) | partial: age bands beyond Grade 4 not yet reviewed |
| AGE-4 | Over-collection of child data across a full school career | No child email, phone, date of birth or address in any schema; pseudonymous refs | controlled; retention periods unset (**owner**, M-Gov) |
| AGE-5 | A child enrols without a guardian | Pilot is guardian-enrolled only | **owner** (FD-05) |

### 3.3 T-CONSENT — guardian consent

| ID | Threat | Control and evidence | Status |
| --- | --- | --- | --- |
| CON-1 | A non-guardian creates an account and consents for a child | Verifiable-consent step at guardian registration; consent evidence stored with digested IP | partial: identity proofing strength is **owner** (FD-01/FD-05) |
| CON-2 | Withdrawal ignored until a token expires | Live per-request consent gate on every learner route and every sync batch | controlled |
| CON-3 | Consent scope creep (voice, AI, progress sharing) | Consent scopes; voice input requires `VOICE_AUDIO` and an M-Gov decision; teacher views require `progress_sharing` | controlled for built features |
| CON-4 | Policy-version bump silently invalidates or keeps old consents | Policy version enforced; `TaleemConsentRefusalSpike` alert | controlled; privacy-notice text for the version is **owner** |

### 3.4 T-AI — the AI provider boundary

| ID | Threat | Control and evidence | Status |
| --- | --- | --- | --- |
| AI-1 | Child personal data sent to the provider | Adapter allow-list: names, refs, family codes, contact details, free text are refused before any call (FD-03 §4) | controlled in code; inert until FD-03 |
| AI-2 | Provider retains or trains on prompts | Requires organisation Zero Data Retention in writing and a fixed inference region | **owner** (FD-03 approval items) |
| AI-3 | Prompt injection through authored content or child input | Only published, reviewed lesson text is sent; child free text never reaches a model until an in-house distress classifier exists | controlled by design; classifier open |
| AI-4 | Harmful or wrong output shown to a child | Output safety gate; fallback to the authored explanation | partial: external red team is **owner** (FD-08) |
| AI-5 | Cost exhaustion (abuse or a loop) | Per-learner quota, platform daily cap, `TaleemAiSpendNearDailyCap` / `…CapReached` alerts | controlled; values are **owner** (FD-07) |
| AI-6 | Provider API key leak | Dedicated variable, secret-file injection, rotation procedure ([runbook §9](../../MONITORING_RUNBOOK.md)) | controlled |

### 3.5 T-OFFLINE — offline packages and sync

| ID | Threat | Control and evidence | Status |
| --- | --- | --- | --- |
| OFF-1 | Tampered or forged lesson package | Ed25519-signed manifest, verified on the device against keys from `GET /v1/offline/signing-keys` | controlled |
| OFF-2 | Downgrade to an older signed package | Version + signature checked ([offline security review](../../OFFLINE_SECURITY_REVIEW.md)) | controlled |
| OFF-3 | Offline signing key theft | Seed injected as a secret file; production refuses the dev seed | partial: not KMS-held (devices verify Ed25519 only; needs the offline module) |
| OFF-4 | Forged or replayed evidence on sync | Server re-derives the learner from the token; idempotent by evidence and client event ids; per-learner consent gate on every batch | controlled |
| OFF-5 | Lost or shared device exposes another child's cached data | Locally stored progress is tagged with the learner ref; access tokens are short-lived | partial: isolation between learners on one device and encryption at rest are for the assessor to test (B4) |

### 3.6 T-RECORD — academic record verification

| ID | Threat | Control and evidence | Status |
| --- | --- | --- | --- |
| REC-1 | A report card is altered after issue (insider or database tamper) | Issued cards are immutable, canonical JSON with a content hash re-verified on read (`reporting/application/service.py`) | partial: the hash is stored next to the card; an insider with write access can recompute it |
| REC-2 | A family or third party forges a card | None that a third party can check: cards are not signed and there is no verification endpoint | **open**; FD-17 recommends signed verifiable credentials |
| REC-3 | Verification leaks child data to the verifier | To design with REC-2: a verifier should learn only what the holder presents | **open** |
| REC-4 | A card is presented as accredited | FD-17 recommends an explicit "not accredited" label | **owner** (FD-17, OD-6) |

Signing records would reuse the signer port (a separate KMS key per purpose, per the FD-14 brief).

### 3.7 T-SAFE — safeguarding

| ID | Threat | Control and evidence | Status |
| --- | --- | --- | --- |
| SAF-1 | A disclosure is missed or acknowledged late | Queue gauges and alerts per tier; overdue alerts once an SLA is set | partial: SLA values (FD-06) and an alert destination (M-Safe) are **owner** |
| SAF-2 | Over-broad access to flagged child work | Lead-only, audited access to an immutable snapshot | controlled |
| SAF-3 | The disclosure screen misses phrasing | Phrase list with fixed gaps (Urdu, Arabic keyboard) | **owner**: qualified review of the phrase list |

### 3.8 T-PLATFORM — configuration, errors, supply chain

| ID | Threat | Control and evidence | Status |
| --- | --- | --- | --- |
| PLT-1 | Production boots with a default secret | Production refuses dev seeds, placeholder DB passwords, `sslmode=disable`, placeholder AI keys, wildcard or `http://` CORS origins (`test_secrets_config.py`) | controlled |
| PLT-2 | Secrets exposed through the process environment | `NAME_FILE` secret files; secrets excluded from `Settings` repr | controlled; per-host wiring is **owner** (FD-02) |
| PLT-3 | Stack traces or input echoed to clients | Unhandled errors return a generic problem with a trace id; validation errors never echo the rejected value; no API docs in production (`test_security_hardening.py`) | controlled |
| PLT-4 | Missing browser hardening on some response | Header set on every route and status class, preflights included (`test_security_hardening.py`) | controlled |
| PLT-5 | Cross-origin abuse of a credentialed API | Exact-origin allow-list, restricted methods and headers, never `*` | controlled |
| PLT-6 | Vulnerable dependency | `make audit` / CI `Dependency audit` (pip-audit, npm audit); container image scanning absent | partial |
| PLT-7 | Infrastructure drift or an unsafe production configuration | Terraform `security` module refuses an `env` signer in production at plan time; provider modules wait for FD-02 | partial |
| PLT-8 | Denial of service | Request bounds, rate limits on public routes, kill switch | partial: edge DDoS protection depends on FD-02 |

### 3.9 T-DATA — learner data at rest

| ID | Threat | Control and evidence | Status |
| --- | --- | --- | --- |
| DATA-1 | A database dump, replica or backup exposes children's words, names or guardian addresses | Envelope encryption (AES-256-GCM, PyCA `cryptography`) of safeguarding free text, triage notes and evidence snapshots, homework text and feedback, learner and guardian display names and guardian email, under per-subject data keys wrapped by a KEK (`auth/envelope.py`, alembic 0035, `test_envelope_encryption.py`, `test_envelope_migration.py`) | partial: the KEK is a local key until FD-14 picks a KMS; a reader holding both the database and the KEK reads everything |
| DATA-2 | A ciphertext is moved onto another child's row or column | Associated data binds table, column and row; a wrapped data key is bound to its key id and subject | controlled |
| DATA-3 | Erased learner data survives in backups | Crypto-shred: erasure deletes the learner's wrapped data key in the identity transaction; retained safeguarding records are re-sealed under the tombstone's key first | partial: effective for backups only if `identity.data_key` is backed up separately with a shorter retention, or the KEK is rotated and retired ([secrets §6](SECRETS_AND_SIGNING_KEYS.md)); **owner** |
| DATA-4 | Lookup columns leak the values they index | Guardian sign-in email and the per-family learner name are keyed HMAC blind indexes, not plaintext | partial: equality is still visible to a database reader (same address, same digest) |
| DATA-5 | Production encrypts under a published key | Production refuses the development KEK, a `dev-` KEK id, a KEK equal to a signing seed, and a `kms` backend with no provider (`_assert_production_safe`, `build_kek_provider`) | controlled |

## 4. Release conditions — what is closed and what is not

| Condition | Engineering | Remaining owner / external action |
| --- | --- | --- |
| KMS/HSM-held signing keys (FD-14, Blocker #16) | AWS KMS and Cloud KMS adapters, ES256 + EdDSA, JWKS rotation, fail-closed boot, Terraform contract | Choose provider and region (FD-02, FD-14); create keys; grant the workload identity; move offline signing |
| Secret management | `NAME_FILE` injection, production refusal of defaults, per-provider recipe | Choose the secret store with the host; provision secrets |
| Encryption at rest and crypto-shred (doc 57 §3) | Envelope encryption of the sensitive learner fields, blind indexes, crypto-shred on erasure, backfill and reversible migration | Choose the KMS for the KEK (FD-14); provision `TALEEM_DATA_KEK` until then; separate backup retention for `identity.data_key` |
| Security headers, CORS, error disclosure | Tested on every route and status class | none |
| Rate limiting on auth | Tested on every credential route; shared store on PostgreSQL | Configure the edge client-address header on the chosen host |
| Dependency audit | `make audit`, `make security`, CI workflow | Container image scanning once an image registry exists |
| Monitoring for auth failures, 5xx, AI spend, safeguarding SLA | Rules and promtool tests | Deploy Prometheus/Alertmanager; staffed destination (M-Safe); SLA values (FD-06) |
| External penetration test (Blocker #12) | Brief below | Commission and fund (FD-08) |
| Academic record verification | Hash-covered immutable cards | Decide FD-17; then build signed credentials |

## Part B — Independent security assessment brief (requirements only)

This brief states what the assessment must cover. It names no supplier and no price; the
engagement is an owner decision (FD-08) and every cost is "quote required".

### B1. Objectives

1. Find exploitable weaknesses in the Taleem web application, API and offline client before any real
   child uses the platform.
2. Test the controls this threat model claims as "controlled", and the boundaries marked "partial".
3. Give the founder an independent view of residual risk to support the M-Gov and M-Safe decisions.

### B2. Scope

In scope:

- Core API (`services/core-api`): every route in the OpenAPI contracts under `packages/contracts`,
  including identity, consent, sign-in and recovery, school and teacher, Curriculum Studio, sync,
  offline packages, reporting, safeguarding and operations.
- Web application (`apps/web`), including its offline storage, service worker and package
  verification.
- Authentication and token handling: JWKS, key rotation, refresh rotation, rate limits, lockout.
- The production-like environment built on the FD-02 host: network exposure, the KMS key policy and
  workload identity, secret storage, TLS, edge configuration.
- Authorization across roles (learner, guardian, teacher, Studio roles, safeguarding lead,
  operator), with emphasis on cross-child and cross-family access (IDOR).
- Business-logic abuse: consent bypass, guardian impersonation, enrolment without a guardian,
  report-card tampering and forgery.
- Source-assisted review of `auth/`, `platform/config.py` and the identity context.

Out of scope unless the owner adds it: AI model red-teaming (a separate review under FD-03),
denial-of-service load beyond a small proof, physical and social-engineering tests of staff,
third-party provider infrastructure.

### B3. Prerequisites the owner provides

- A production-like environment on the FD-02 host with production configuration
  (`TALEEM_ENV=production`, KMS signer backend, secret files), populated with **synthetic data
  only**. No real child, guardian or staff data may exist in it.
- Test accounts for every role, and a way to reset them.
- Read access to the repository and the OpenAPI contracts.
- A named technical contact and an emergency stop contact; the kill switch procedure.

### B4. Methodology requirements

- Test against OWASP ASVS 4.0.3 at Level 2, with Level 3 for authentication, session management,
  cryptography and access control, and report the requirement each finding maps to.
- Use the OWASP Web Security Testing Guide and OWASP API Security Top 10 (2023) as minimum coverage.
- For the offline client, cover tampered and downgraded packages, cache isolation between learners
  on a shared device, and sync replay.
- Review the KMS key policy and IAM bindings for least privilege (sign and read-public-key only).
- Rate every finding with CVSS v4.0 and an exploitability narrative specific to children's data.

### B5. Rules of engagement

- Synthetic data only; stop and report immediately if any real personal data is found.
- No destructive testing of the database beyond the test environment; no attempt to reach other
  tenants of the host.
- Report a critical finding within 24 hours of discovery, outside the final report.

### B6. Deliverables

1. An executive summary for a non-technical founder.
2. A findings report with reproduction steps, evidence, CVSS v4.0, ASVS mapping and remediation
   advice.
3. A retest after remediation, with each finding's final status.
4. An attestation letter stating scope, dates and the retest result.

### B7. Assessor requirements

- Demonstrable experience testing web applications and APIs that handle children's or other
  special-category data.
- Testers with recognised offensive-security certification (for example OSCP, OSWE, CREST or
  equivalent), named in the proposal.
- Independence: no involvement in building Taleem.
- Ability to sign a data-processing agreement and to keep all test data and findings confidential.

### B8. Timing

From the founder action register (2026-12-12): commission by 2027-01-31, test in April 2027 on the
production environment, remediate in May 2027, before the M-Gov and M-Safe sign-off. The test
cannot start until FD-02 and FD-14 are decided and the environment exists.

## Change log

| Date | Change |
| --- | --- |
| 2026-12-12 | Created: whole-school refresh of doc 51; KMS signer, secrets, hardening tests and auth alerts mapped; assessment brief (requirements only). |
| 2026-12-14 | Added §3.9 T-DATA (envelope encryption at rest, crypto-shred, blind indexes, production KEK refusal) and its release condition. |
