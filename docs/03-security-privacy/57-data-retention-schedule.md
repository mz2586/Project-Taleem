# 57 · Data Retention & Deletion Schedule

| | |
|---|---|
| **Document ID** | 57 (Phase 1.5 remediation) |
| **Owner** | Data Protection Officer |
| **Status** | Draft — periods are planning assumptions, need legal sign-off |
| **Last updated** | 2026-07-19 |
| **Closes** | AR-H-20, AR-H-21 (and AR-C-24 in part) |
| **Related** | [14 Privacy](./14-privacy-model.md) · [39 Logging](../07-engineering/39-logging.md) · [56 BC/DR](../02-architecture/56-bcdr-plan.md) · [31 Analytics](../06-portals/31-analytics-platform.md) |

## Purpose

[14 §6](./14-privacy-model.md) described retention only qualitatively ("short", "a defined period"). This
provides concrete per-class periods, the legal basis, the enforcement mechanism, and the erasure design
across backups and processors.

## Scope

In scope: retention periods by data class, automated enforcement, crypto-shred erasure. Out of scope:
consent lifecycle ([14 §3](./14-privacy-model.md)).

---

## 1. Retention schedule (planning assumptions — legal sign-off required)

| Data class | Example | Retention (default) | Legal basis | Enforcement |
|---|---|---|---|---|
| **C4 Safeguarding** | Cases, disclosures | Per legal obligation (may be long); access-restricted throughout | Legal obligation | Partition + access control |
| **C3 Child PII** | Name, guardian phone | While enrolled + defined tail, then erase/anonymise | Consent/obligation | Crypto-shred on erasure |
| **C2 Learning records** | Attempts, grades, report cards | While enrolled + tail (credential value); then anonymise | Legitimate learning purpose | Partition drop + anonymise |
| **AI transcripts** | Tutoring turns | **Short** — e.g. 30 days for safety review, then auto-expire; distress-flagged turns follow C4 | Safety purpose | Time-partition drop |
| **Security/audit logs** | Auth, privileged actions | Per security policy, PII-minimised | Security obligation | WORM + lifecycle |
| **Analytics events** | Pseudonymous telemetry | Bounded; pseudonymous only | Legitimate interest | Warehouse TTL |
| **C1 Operational** | Device IDs, rate counters | Short (Redis TTL) | Operational | Native TTL |
| **In-app notifications** | "Homework assigned", "report card ready" (kind + refs, no text) | Not set — purge disabled until legal sign-off; erased with the learner | Legitimate learning purpose | Retention class `notifications` (dry-run) + learner erasure ([NOTIFICATIONS_CONTRACT](../06-portals/NOTIFICATIONS_CONTRACT.md)) |

Numbers are planning assumptions; the DPO + Counsel confirm each period and legal basis (DECISION
REQUIRED).

## 2. Automated enforcement

- **Retention-aligned partitioning** ([09 §7](../02-architecture/09-database-design.md)) makes expiry a
  partition **drop**, not a mass delete.
- Object-storage **lifecycle policies** expire media/renditions.
- A scheduled **retention job** verifies expiry and alerts on drift.

## 3. Erasure across everything (crypto-shredding)

Right-to-erasure must reach primary stores, caches, search, warehouse, **backups**, and device caches.
Mechanism:

- Each erasable subject's PII is encrypted under a **per-subject data key** in KMS.
- **Erasure = destroy the key** → data (including in immutable backups) is unrecoverable without editing
  snapshots.
- An **erasure-orchestration saga** fans out to every store holding `student_ref` (all shards, search,
  warehouse, object storage) with per-target confirmation and a reconciliation sweep for orphans; device
  caches invalidate on next sync ([33 Offline](../02-architecture/33-offline-architecture.md)).
- LLM-provider copies are prevented by **zero-retention inference** ([24](../05-education/24-ai-teacher-specification.md), DECISION REQUIRED),
  not erased after the fact.

## 4. Implementation status (2026-12)

- **Retention configuration.** `TALEEM_RETENTION_PERIODS` takes either a flat
  `{class: seconds}` object or `{"default": {...}, "markets": {"<pack id>": {...}}}`
  (`privacy/domain/policy.py`). Every default is **unset**: no period has been invented. All
  values are pending counsel sign-off (FD-05) and M-Gov approval. Rows do not record a market, so
  the purge applies the longest period over the default and every market. If any of them is
  unset, that class is not purged.
- **Purge job.** `privacy/application/retention_job.py` (`PrivacyService.retention_purge`) is not
  scheduled. It is a dry run unless `TALEEM_RETENTION_PURGE_ENABLED=true` and the caller asks for
  a real run. It is idempotent. A class is blocked unless every store holding it can purge it
  (`learning_records` stays blocked: it needs the anonymise design above). It never removes an
  erasure tombstone, a live refresh token, an unpublished outbox event or an AI-usage reservation.
- **Crypto-shredding (§3).** Built for the most sensitive fields; the KMS is still open (FD-14).
  `auth/envelope.py` (PyCA `cryptography`, AES-256-GCM; nothing hand-rolled) seals, under a
  per-subject data key, safeguarding concern free text, triage notes and evidence snapshots,
  homework text and teacher feedback, the learner's display name, and the guardian's email and
  display name. Data keys are stored only wrapped by a key-encryption key (KEK) in
  `identity.data_key`. A guardian's erasure deletes the learner's data key in the identity
  transaction, so every copy of that learner's ciphertext, including one in a backup, can no
  longer be decrypted. Safeguarding records kept under the retained set are first re-sealed under
  the tombstone ref's own key, so the record of a disclosure stays readable to a safeguarding lead.
  Sign-in email and the per-family learner name are keyed HMAC blind indexes. Migration
  `0035_envelope_keys` adds the key table and backfills existing rows (idempotent, resumable;
  `python -m taleem_core.tools.envelope_backfill`). Tests: `test_envelope_encryption.py`,
  `test_envelope_migration.py`.
  Remaining: (a) the KEK is a locally held key (`TALEEM_DATA_KEK`, secret file) until FD-14 picks a
  KMS; production refuses the development KEK. (b) Backups are shredded only if the key table is
  backed up separately on a shorter retention than the data, or the KEK is rotated and retired
  after the backup window ([secrets §6](SECRETS_AND_SIGNING_KEYS.md)). (c) Not yet sealed: learning
  evidence and sitting answers (`learning` schema), report-card and academic-record snapshots
  (which copy the display name), notification parameters (refs and codes only), and the consent
  evidence (digests and method only; kept after erasure by policy, so it must not depend on the
  learner's key).
- **Privacy notices.** Versioned text in `apps/web/lib/privacy/notices/<policy_version>.json`,
  shown at `/privacy/<version>/{guardian,learner}`. Every notice is a **draft pending privacy
  counsel**. The consent form links to the version it asks about and sends it with the grant. The
  server refuses a stale version (409 `POLICY_VERSION_CHANGED`).

## Open questions

- Confirmed numeric periods + legal basis per class (DECISION REQUIRED, legal).
- Safeguarding retention vs. erasure-right tension (legal).
- Backup retention window after which residual crypto-shredded ciphertext ages out, and the
  (shorter) retention of the separately backed-up key table.

## Change log

| Date | Change | Author |
|---|---|---|
| 2026-07-19 | Initial retention & deletion schedule (Phase 1.5): per-class periods, automated partition-drop enforcement, crypto-shred erasure across backups/processors/devices. | DPO |
| 2026-12-14 | §4 implementation status: per-market retention configuration (all unset), unscheduled dry-run-by-default purge job, draft privacy notices linked to consent; crypto-shred blocked on a reviewed AEAD library. | Engineering |
| 2026-12-14 | Added the in-app notifications class (period not set, purge disabled; erased with the learner). | Engineering |
| 2026-12-14 | §4: crypto-shred built (envelope encryption of safeguarding text, homework text, names and guardian email; blind indexes; backfill migration 0035). KMS for the KEK still FD-14. | Engineering |
