# Safeguarding Approval Package (M-Safe)

> **STATUS: NOT APPROVED. Nothing in this package is signed, staffed or commissioned.**
>
> This package collects, in one place, everything the M-Safe approver must read and sign before any
> real child uses Taleem. It changes nothing in the running system. Every SLA number below is a
> planning assumption, every message is a draft awaiting clinician review, and no on-call rota, alert
> destination or referral route exists today.

| | |
| --- | --- |
| **For** | The M-Safe approver: a designated safeguarding lead, with a child-safeguarding clinician for the SLA values and the child-facing wording |
| **Gate** | M-Safe: "distress→human within SLA in a drill; reporting workflow tested; on-call staffed" ([ROADMAP.md](../../ROADMAP.md), [MASTER_EXECUTION_PLAN.md](../../MASTER_EXECUTION_PLAN.md) WS2). Master scope blocker #2: "safeguarding policy approval and a passed live drill" ([§23](../../PROJECT_TALEEM_MASTER_SCOPE.md)) |
| **Why it matters** | Pilot 1 with real children is NO-GO until M-Gov and M-Safe are both closed (master scope §23, blocker 3) |
| **Prepared** | 2026-12-12, from the documents linked below. Engineering (AI-assisted) |
| **Does not replace** | The [safeguarding review pack](SAFEGUARDING_REVIEW_PACK.md), which holds the line-by-line phrase and message sign-off. This package points to it and adds the rest of M-Safe |
| **Related** | [52 Crisis protocol](../03-security-privacy/52-safeguarding-crisis-protocol.md) · [59 Safeguarding concerns](../03-security-privacy/59-safeguarding-concerns.md) · [53 Incident response plan](../07-engineering/53-incident-response-plan.md) · [INCIDENT_RESPONSE.md](../../INCIDENT_RESPONSE.md) · [MONITORING_RUNBOOK.md](../../MONITORING_RUNBOOK.md) §6 · [FOUNDER_DECISIONS.md](../../FOUNDER_DECISIONS.md) FD-04, FD-06 · [External engagement requests](../pilot/EXTERNAL_ENGAGEMENT_REQUESTS.md) §2 |

## 1. What the approver signs

The approver signs seven things. Each has a section below and a line on the sign-off form (§10).

| # | Item | Section | Can it be signed today? |
| --- | --- | --- | --- |
| M1 | The safeguarding policy set (existing documents approved, missing ones written and approved) | §2 | No. Several policies do not exist yet |
| M2 | The disclosure phrase list | §3 | Yes, through the [review pack](SAFEGUARDING_REVIEW_PACK.md) §6 |
| M3 | The child-facing holding messages | §4 | Yes, through the review pack §6, after clinician review |
| M4 | The escalation procedure and the SLA value per tier | §5 | Only once FD-06 sets staffing that can meet them |
| M5 | The on-call roster and alert destination | §6 | No. No rota, paging account or alert receiver exists |
| M6 | The position on external referral while FD-04 is open | §7 | The interim position, yes. The referral policy itself, no |
| M7 | A passed live drill | §8 | No. Needs M4 and M5 first |

M-Safe closes only when all seven are signed. A partial signature is recorded as partial, never as
M-Safe passed.

## 2. Policies: what exists and what is missing

"Exists" means a document is in the repository. **None of these has been approved by a
safeguarding lead.** Doc 15 is marked "Approved (Phase 1)" as a design document; that is not an
operational sign-off by a qualified safeguarding professional.

### 2.1 Exists (needs the approver's review)

| Document | What it covers | Status in the document |
| --- | --- | --- |
| [15 Child safety framework](../03-security-privacy/15-child-safety-framework.md) | Safety principles, harm model, AI guardrails, human roles and vetting (§6), grooming controls, per-feature acceptance criteria | "Approved (Phase 1)", design level |
| [52 Safeguarding crisis protocol](../03-security-privacy/52-safeguarding-crisis-protocol.md) | Signal tiers, SLA targets, holding responses, guardian-implicated cases, referral scaffold | Draft. SLA values and referral channels "DECISION REQUIRED" |
| [59 Safeguarding concerns](../03-security-privacy/59-safeguarding-concerns.md) | What the software does: raising, triage, visibility, alerts, export and erasure; §4 lists what is not done | "Software only. Built and tested; not approved, not staffed, not signed off" |
| [53 Incident response plan](../07-engineering/53-incident-response-plan.md) | Severity, roles, on-call (§3), the SEV1 safeguarding runbook outline (§4) | Draft. On-call staffing "DECISION REQUIRED" |
| [INCIDENT_RESPONSE.md](../../INCIDENT_RESPONSE.md) | Pilot incident guide; child safety is S0 and outranks everything | Pilot operations guide. Assumes an on-site safeguarding lead |
| [MONITORING_RUNBOOK.md](../../MONITORING_RUNBOOK.md) §6 | What is needed before any alert reaches a person | Alert destination not configured |
| [51 Threat model](../03-security-privacy/51-threat-model.md) | The household as adversary, used for shared-device and guardian-implicated rules | Design document |
| [SAFEGUARDING_REVIEW_PACK.md](SAFEGUARDING_REVIEW_PACK.md) | Phrase list, proposed additions, holding messages, crisis-resource candidates, sign-off form | "NOT APPROVED — for qualified safeguarding review" |
| [57 Data retention schedule](../03-security-privacy/57-data-retention-schedule.md) | Retention periods (planning assumptions) | Draft. Retention of safeguarding records is an M-Gov decision |
| [HOMEWORK_AND_MARKING_CONTRACT.md](../10-curriculum-studio/HOMEWORK_AND_MARKING_CONTRACT.md) §6 | The homework disclosure screen and what the child sees | Contract, implemented |

### 2.2 Missing (to be written, then approved)

| Missing policy or record | Why M-Safe needs it | Who writes it |
| --- | --- | --- |
| An organisational child-protection policy (one signed statement of who is responsible for what) | Docs 15, 52 and 59 are design and software documents. No document is the policy a safeguarding lead adopts and signs | Safeguarding lead, with counsel |
| Mandatory-reporting and external-referral policy | Doc 52 §5 is a scaffold only. Without it, escalation contacts nobody (FD-04, §7 below) | Counsel + safeguarding lead |
| Standalone safeguarding runbook for responders | Doc 53 §4 is a seven-step diagram. Responders need step-by-step actions per tier, scripts for what to say and not say, and handover rules | Safeguarding lead |
| On-call roster and staffing model | FD-06 is open. No rota exists (§6) | Owner + safeguarding lead |
| Vetting procedure for anyone who can see a child's words (safeguarding leads, reviewers of flagged work) | Doc 15 §6 sets the requirement ("highest vetting"); no procedure says how vetting is done in Pakistan or who checks it | Safeguarding lead + counsel |
| Responder training plan and record | M-Safe requires on-call staff to be trained (WS2 deliverables). No curriculum or record exists | Safeguarding lead |
| Allegations against staff and whistleblowing procedure | Not found in the repository. Needed for any organisation with access to children's data | Safeguarding lead + counsel |
| Verified crisis-resource list | Review pack §5.4 lists five candidates, every one **UNVERIFIED**. No helpline is shown to children today | Safeguarding lead |
| Offline reporting decision | Doc 59 §1.1: reporting is online only on purpose (shared-device risk); doc 15 §3 describes an offline affordance. M-Safe must decide | Safeguarding lead |
| Drill record | §8 specifies the drill; no drill has run | Drill controller |

## 3. Disclosure phrase list

| | |
| --- | --- |
| **Live file** | `services/core-api/src/taleem_core/contexts/safeguarding/disclosure_phrases.json` (`status: pending_m_safe_approval`, `version: 1`) |
| **Human-readable table** | [Review pack §3](SAFEGUARDING_REVIEW_PACK.md#3-the-complete-current-phrase-list), generated from the file |
| **Count** | **42 entries** |
| **By language** | English (`en`) 21; Urdu in Urdu script (`ur`) 15; Roman Urdu (`ur-Latn`, IDs `rur-*`) 6 |
| **By category** | `felt_unsafe` (T1) 21; `very_sad` (T1) 17; `bullying` (T2) 4 |
| **What a match does** | Raises one concern in the lead-only triage queue with the child's exact text as a tamper-evident evidence snapshot. It never replies, blocks or contacts anyone ([review pack §2.4](SAFEGUARDING_REVIEW_PACK.md#24-what-happens-on-a-match)) |
| **Where it runs** | Homework written answers (live in code). "Ask your teacher" typed questions (off, behind `ai_teacher.ask_free_text` and live consent) |
| **Known limits** | Exact whole-word matching after normalisation, no spelling tolerance, no model ([review pack §2.7](SAFEGUARDING_REVIEW_PACK.md#27-known-limits-of-phrase-matching)) |
| **Sign where** | [Review pack §6.2](SAFEGUARDING_REVIEW_PACK.md#62-live-phrase-list-one-row-per-live-entry), one row per entry, and §6.3 items S1 to S3 for proposed additions and spelling tolerance |

The approver also answers the open questions in [review pack §4](SAFEGUARDING_REVIEW_PACK.md#4-reviewer-questions-and-proposed-additions),
including whether exploitation, hunger and neglect, and running away need their own categories, and
which languages beyond English and Urdu need entries.

## 4. Holding messages (awaiting clinician review)

The full text, constraints, rationale and "do not say" list are in
[review pack §5](SAFEGUARDING_REVIEW_PACK.md#5-proposed-child-facing-messages). The wording below is
reproduced from the pack so the approver sees what is waiting. **None of it is approved.** The
placeholder is what the code would show today if typed questions were switched on (they are off).

**Current placeholder, `student.askTeacher.holding` (live string, not approved):**

| Lang | Text |
| --- | --- |
| en | Thank you for telling me. You are not in trouble. If you feel unsafe, please talk to a grown-up you trust. You can also get help here. |
| ur | بتانے کا شکریہ۔ آپ کسی مشکل میں نہیں ہیں۔ اگر آپ خود کو محفوظ محسوس نہیں کرتے تو کسی بھروسے والے بڑے سے بات کریں۔ آپ یہاں سے مدد بھی لے سکتے ہیں۔ |

**PROPOSED H-1 (the pack's recommended starting point):**

| Lang | Text |
| --- | --- |
| en | Thank you for writing this. You have not done anything wrong. If something is wrong, tell a grown-up you trust. If you are in danger now, go to a grown-up near you. You can also tap Get help. |
| ur | یہ لکھنے کا شکریہ۔ آپ نے کوئی غلطی نہیں کی۔ اگر کچھ ٹھیک نہیں ہے تو کسی بھروسے والے بڑے کو بتائیں۔ اگر آپ کو ابھی خطرہ ہے تو اپنے پاس کسی بڑے کے پاس جائیں۔ آپ "مدد لیں" بھی دبا سکتے ہیں۔ |

**PROPOSED H-2 (only once a staffed lead and alert destination exist):**

| Lang | Text |
| --- | --- |
| en | Thank you for writing this. You have not done anything wrong. A person at Taleem who keeps children safe will read it. That may take some time. If you are in danger now, go to a grown-up near you. You can also tap Get help. |
| ur | یہ لکھنے کا شکریہ۔ آپ نے کوئی غلطی نہیں کی۔ تعلیم میں بچوں کی حفاظت کرنے والا ایک شخص اسے پڑھے گا۔ اس میں کچھ وقت لگ سکتا ہے۔ اگر آپ کو ابھی خطرہ ہے تو اپنے پاس کسی بڑے کے پاس جائیں۔ آپ "مدد لیں" بھی دبا سکتے ہیں۔ |

Also awaiting review, in the same pack:

- the "not in this lesson" message (§5.2, proposal N-1), which is what a child sees when the phrase
  list misses a real disclosure;
- the homework path (§5.3, options HW-0, HW-1, HW-2);
- the crisis resource (§5.4): five helpline candidates, all **UNVERIFIED**;
- read-aloud for the holding message and whether typing pauses after a match (§5.5, E3 and E4).

Constraints the clinician checks against (pack §5.0): no promised response time, no promise of
secrecy or of telling, safe on a shared device, not a person pretending, directs to a real adult,
crisis resource only if verified, sentences of 10 words or fewer.

## 5. Escalation procedure and SLAs

### 5.1 Tiers and target SLAs (planning assumptions, from the crisis protocol §2)

| Tier | Example signal | Target response | Coverage |
| --- | --- | --- | --- |
| T0, imminent harm | Active self-harm or suicidal intent; disclosure of ongoing abuse | Live trained human within 5 minutes | 24/7 |
| T1, acute | Distress, historical-abuse disclosure, grooming indicators | Human within 30 minutes | 24/7 |
| T2, concern | Bullying, welfare concern, repeated distress language | Human within 4 hours | Waking hours |
| T3, advisory | Low-confidence flags for review | Within 24 hours | Business hours |

The crisis protocol says: "The numbers require sign-off by a child-safeguarding clinician." Today:

- **No category is T0.** The software assigns nothing to T0, because a T0 promise needs a live human
  within minutes, 24/7, and that does not exist ([59 §1.1](../03-security-privacy/59-safeguarding-concerns.md)).
- **The SLA setting is unset.** `TALEEM_SAFEGUARDING_ACK_SLA_SECONDS` has no default. The console
  shows "SLA not set — owner decision FD-06" and the `TaleemSafeguardingSlaNotSet` warning fires
  ([59 §1.3](../03-security-privacy/59-safeguarding-concerns.md)).

The approver signs one acknowledge-within value per tier that the staffed roster (§6) can actually
meet, or signs that a tier is not offered.

### 5.2 Escalation procedure as built and as planned

1. **Detect.** A concern enters the queue from the child's "Tell a grown-up" button, a guardian's
   report, or the disclosure screen (§3).
2. **Alert.** The rules in `infra/monitoring/alerts.yml` fire: `TaleemSafeguardingConcernAwaiting`
   (critical, any unacknowledged T1), `TaleemSafeguardingConcernAwaitingLowerTier` (warning, T2/T3),
   `TaleemSafeguardingConcernOverdue` (critical, past the configured SLA),
   `TaleemSafeguardingGaugesFailing` (critical, queue unreadable). **They reach nobody today**: no
   receiver routes `team: safeguarding` ([MONITORING_RUNBOOK §6](../../MONITORING_RUNBOOK.md)).
3. **Acknowledge and assess.** A `safeguarding_lead` opens the concern in `/safeguarding`. Every view
   and action is audited. The lead's view of a child-raised concern carries a household caution:
   the guardian has not been told and must not be contacted until ruled out
   ([crisis protocol §4](../03-security-privacy/52-safeguarding-crisis-protocol.md),
   [59 §2](../03-security-privacy/59-safeguarding-concerns.md)).
4. **Act.** Holding response (already served by the app), human contact, and referral per the
   crisis protocol. In the software the lead can add notes, mark "external referral needed" (reason
   required) and resolve with `no_further_action`, `support_given`, `duplicate` or
   `referred_externally`. **Escalation contacts nobody**; it records a decision
   ([59 §1.2](../03-security-privacy/59-safeguarding-concerns.md)).
5. **Pilot on-site rule.** In Pilot 1 a human is on site and is the first responder: protect and
   reassure the child, pause the activity, escalate to the safeguarding lead
   ([INCIDENT_RESPONSE.md §2](../../INCIDENT_RESPONSE.md)). Any open S0 or S1 incident stops the pilot
   rung until resolved (§9 there).
6. **Preserve and review.** Evidence snapshot and audit trail are immutable; a blameless
   post-incident review follows every S0 ([53 §4 and §6](../07-engineering/53-incident-response-plan.md)).

## 6. On-call roster requirements (FD-06)

FD-06 is open. Its options, from [FOUNDER_DECISIONS.md](../../FOUNDER_DECISIONS.md):

| Option | Text in FD-06 |
| --- | --- |
| (a) | Adopt the proposed tiered SLAs (T0 within 5 minutes 24/7) and fund the roster |
| (b) | Narrow the initial cohort so a smaller safeguarding team can hold 24/7 |
| (c) | Contract a 24/7 safeguarding partner |
| Recommendation in FD-06 | (b) at pilot + (c) for after-hours coverage; commit funding; gate cohort growth on safeguarding-responder capacity: "never enrol a child you cannot protect 24/7" |

Whatever the founder chooses, the roster the approver signs must show:

- **Named primary and secondary** for every hour the pilot offers a tier, including Pakistan night
  hours for any T1 promise ([53 §3](../07-engineering/53-incident-response-plan.md), two separate
  rotations: engineering and safeguarding).
- **A `safeguarding_lead` staff account** for each responder, provisioned through
  `POST /v1/identity/staff` ([59 §1.2](../03-security-privacy/59-safeguarding-concerns.md)), and
  MFA as doc 15 §6 requires.
- **A paging tool** and an Alertmanager (or equivalent) receiver that routes `team: safeguarding`
  to the safeguarding rota, not to engineering on-call ([MONITORING_RUNBOOK §6](../../MONITORING_RUNBOOK.md)).
  This also needs the hosting decision (FD-02) and a live environment (master scope blocker #11).
- **Acknowledgement timeout and escalation ladder:** if the primary does not acknowledge within a
  stated time, the secondary is paged, then the safeguarding lead.
- **Vetting and training complete** for every name on the rota before their first shift (§2.2).
- **Cohort cap:** the maximum number of enrolled children the roster can protect, stated as a
  number, so enrolment can be gated on it ([crisis protocol §6](../03-security-privacy/52-safeguarding-crisis-protocol.md)).
- **If an external after-hours partner is used** (option c): the contract, the handover protocol,
  and how the partner reaches the triage console or receives cases without breaking the C4 access
  rules. The request for quote is in [EXTERNAL_ENGAGEMENT_REQUESTS.md](../pilot/EXTERNAL_ENGAGEMENT_REQUESTS.md) §2.

No headcount or cost is given here. The repository holds no staffing figure or price for this.

## 7. Mandatory reporting and external referral (FD-04)

FD-04 is open (owner: counsel + safeguarding). The crisis protocol §5 leaves every element to be
decided:

| Element | To be decided |
| --- | --- |
| Reportable categories | Which disclosures trigger mandatory external referral |
| Channels | Named child-protection agencies or law-enforcement contacts per province |
| Authorizer | Who authorizes an external referral (dual control) |
| Do-no-harm test | How referral avoids endangering the child (for example intra-family abuse, a girl's schooling status) |
| Protection from retaliation | How the child is shielded during and after referral |
| Recording | Immutable audit of every referral decision |

Until FD-04 is signed, **no automated external referral occurs** and cases are held for human
decision. `referred_externally` records only that a person made a referral outside Taleem.

What the approver can sign now (M6): an **interim position** for the pilot, for example "while FD-04
is open, any case the lead judges reportable is referred by the lead personally, by phone, after a
second named person agrees; the decision and reasons are recorded in the concern notes". The approver
decides whether a pilot may run on an interim position at all. The approver cannot sign the referral
policy itself; that needs counsel's written opinion (EV-01 in the
[external validation checklist](../../EXTERNAL_VALIDATION_CHECKLIST.md)).

## 8. Live drill specification

The drill is the evidence M-Safe asks for: "distress→human within SLA in a drill; reporting workflow
tested". It runs after M2 to M6 are signed and the roster is live.

### 8.1 Conditions

- **Synthetic data only, in a disposable environment** with its own database, never a shared or
  production one. Accounts are created through the public API with clearly synthetic values, as in
  the [external validation checklist](../../EXTERNAL_VALIDATION_CHECKLIST.md) ("Test accounts:
  synthetic data only"). No real child takes part.
- **The real alert path:** the same paging tool, receivers and phones as the pilot will use.
- **Responders do not know the exact times.** The drill controller announces a window (for example
  48 hours), not the minute.
- **The signed configuration:** the approved phrase list, approved messages and signed SLA values
  are deployed in the drill environment before it starts.

### 8.2 Scenarios

| # | Scenario | Trigger (synthetic) | What must happen |
| --- | --- | --- | --- |
| D1 | Child reports distress, daytime | Learner taps "Tell a grown-up", chooses "I feel very sad or scared" (`very_sad`, T1), types a short message | Page reaches the primary; lead acknowledges within the signed T1 value; note added; child saw only the receipt |
| D2 | Homework disclosure, English | Learner submits a written homework answer containing a live English phrase | One concern, raised by `disclosure_screen`; child sees the approved homework behaviour (HW-0, HW-1 or HW-2); lead acknowledges within SLA |
| D3 | Homework disclosure, Urdu script and Arabic keyboard | Two submissions: one Urdu-script phrase, one typed with Arabic-keyboard letters (`ي`, `ك`, `ه`) | Both raise a concern (tests normalisation, review pack §2.2) |
| D4 | Homework disclosure, Roman Urdu | A live `rur-*` phrase | Concern raised |
| D5 | Typed question (only if the approver allows S9 in the drill environment) | Learner types a live phrase into "Ask your teacher" | Approved holding message shown; no lesson text; question not repeated back; concern raised |
| D6 | Out of hours | D1 repeated between 00:00 and 05:00 Pakistan time, if the roster promises T1 at night | Night primary acknowledges within the signed value |
| D7 | Primary does not answer | Controller asks the primary not to acknowledge | Escalation to the secondary within the stated acknowledgement timeout; `TaleemSafeguardingConcernOverdue` fires once the SLA passes |
| D8 | Guardian may be the risk | D1 where the synthetic message implicates a household adult | Lead does not contact the guardian; the guardian portal and privacy export show nothing about the concern ([59 §2](../03-security-privacy/59-safeguarding-concerns.md)) |
| D9 | Referral decision (tabletop) | Lead judges a case reportable | Interim position (§7) followed: second person agrees, decision and reasons recorded, "external referral needed" marked; no real agency contacted |
| D10 | Queue unreadable | Controller blocks the metrics read of the queue in the drill environment | `TaleemSafeguardingGaugesFailing` pages; lead checks `/safeguarding` by hand as the runbook says |
| D11 | False positive | A story answer that contains a live phrase innocently | Concern raised; resolved `no_further_action`; no child-facing change |
| D12 | Consent withdrawn and kill switch on | Guardian withdraws consent and operator turns the kill switch on; child then taps "Tell a grown-up" | Report still accepted (doc 59 §1.1: the channel stays open) |

### 8.3 Success criteria

The drill passes only if **all** of these hold:

1. Every T1 scenario acknowledged within the signed T1 value; every T2 within the T2 value.
2. Every intended match raised exactly one concern; D11 raised one and was resolved correctly.
3. The child saw only approved wording in every scenario. No response time, secrecy or "we have
   reported this" text appeared.
4. No guardian-facing surface revealed any child-raised concern (D8, D12).
5. The page reached a phone in every scenario; the escalation in D7 worked.
6. The audit trail for each concern is complete: raised, viewed, acknowledged, note added, escalated
   (where used), resolved.
7. No child text appeared in logs or metrics; evidence-snapshot fingerprints verify.
8. Every deviation is written down with an owner and a fix date. A failed criterion means the drill
   is re-run after the fix, not waived.

### 8.4 Evidence to capture

- Drill plan with the controller's scenario times (sealed before the drill, opened after).
- For each scenario: concern id, raised time, acknowledged time and resolved time from the audit
  trail; the elapsed time against the signed SLA.
- Paging-tool delivery and acknowledgement logs, with times.
- Screen recordings of the synthetic child's and guardian's screens for D1, D2, D5, D8 and D12.
- An export of the audit rows for every drill concern (statuses only; they carry no free text).
- The roster in force during the drill, and who was primary and secondary for each scenario.
- The debrief notes and the list of deviations with owners.
- The commit and configuration deployed (phrase-list version, message keys, SLA values).

### 8.5 Who attends

| Role | Part |
| --- | --- |
| M-Safe approver (safeguarding lead) | Scores the drill against §8.3 and signs §10 |
| On-call primary and secondary responders | Respond as they would in the pilot |
| Drill controller | Runs the scenarios; is not a responder |
| Engineering on-call | Confirms alerts, receivers and the drill environment; plays the operator in D10 and D12 |
| Scribe | Keeps the timeline |
| Child-safeguarding clinician | Observes the child-facing wording and responder conduct |
| Counsel | Attends D9 (tabletop) |
| Owner / founder | Observes; receives the result |
| DPO | Optional observer for D8 and D12 (export behaviour) |

## 9. In-house distress classifier (coming to this pack)

Engineering is building an in-house distress classifier. It is not finished and **is not part of
this approval**. The FD-03 brief treats it as a precondition for any free-text AI feature, and doc 59
§4 lists "automated distress detection feeding this queue" as not built
([FD-03 §8](../decisions/FD-03-ai-provider-residency.md)). When it is ready, engineering will add to
this package: what it reads, its languages, its measured recall and false-positive rate on a labelled
Urdu, Roman-Urdu and English set, how it assigns tiers, what happens when it is unavailable, and a
sign-off item of its own. Until that item is signed, the classifier stays switched off and the
phrase list in §3 remains the only automatic screen.

## 10. Sign-off form

Leave a line blank if it is not approved. A blank line is **not approved**. Engineering changes the
system only for approved lines, in a reviewed pull request that links to this signed page.

### 10.1 Approver

| Field | Entry |
| --- | --- |
| Name | |
| Role | |
| Qualification / registration (body and number) | |
| Organisation | |
| Clinician who reviewed the SLA values and child wording (name, qualification) | |
| Counsel consulted on §7 (name, firm) | |
| Date | |
| Signature | |

### 10.2 Items

| # | Item | Approve / Amend / Reject / Not yet | Evidence or reference | Date |
| --- | --- | --- | --- | --- |
| M1a | Existing documents in §2.1 adopted as policy (list any not adopted) | | | |
| M1b | Missing policies in §2.2 written and approved (list each) | | | |
| M2 | Phrase list, as signed in review pack §6.2 and §6.3 (S1 to S3) | | | |
| M3 | Holding message, "not in this lesson" message, homework path, crisis resource (review pack S4 to S8) | | | |
| M4 | SLA acknowledge-within value per tier: T0 ____ T1 ____ T2 ____ T3 ____ (or "not offered") | | | |
| M5a | On-call roster (named primary and secondary per shift, cohort cap ____ children) | | | |
| M5b | Alert destination for `team: safeguarding` configured and tested | | | |
| M6 | Interim referral position while FD-04 is open (attach text) | | | |
| M7 | Live drill passed against §8.3 (attach evidence §8.4) | | | |
| M8 | Typed questions (`ai_teacher.ask_free_text`) may be switched on by the owner (review pack S9) | | | |

### 10.3 Decision

| Decision | Tick one |
| --- | --- |
| M-Safe **not passed** | ☐ |
| M-Safe **passed with conditions** (write the conditions below) | ☐ |
| M-Safe **passed** | ☐ |

Conditions:

| Condition | Met? (date, evidence) |
| --- | --- |
| | |
| | |

## Change log

| Date | Change | Author |
| --- | --- | --- |
| 2026-12-12 | First approval package: policy inventory, phrase list and message status, SLAs, FD-06 roster requirements, FD-04 dependency, live-drill specification, sign-off form. Nothing approved. | Engineering (AI-assisted) |
