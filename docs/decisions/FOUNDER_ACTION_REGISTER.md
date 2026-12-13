# Founder Action Register: path to a supervised Grade 4 pilot

**Status:** Living register, created 2026-12-12 · **Owner:** Founder · **Nothing in this register is
approved** unless the "Approved" column names a date and the founder's own record.

This is the one place to see every action that only the founder, or an outside professional, can
take before a supervised pilot with real children. The detailed analysis stays in
[`FOUNDER_DECISIONS.md`](../../FOUNDER_DECISIONS.md), the [FD-03 brief](FD-03-ai-provider-residency.md),
the [FD-14 brief](FD-14-signing-key-storage.md) and
[`ACCREDITATION_PATHWAYS.md`](ACCREDITATION_PATHWAYS.md). Completion figures are in
[`PROJECT_TALEEM_MASTER_SCOPE.md` §0.5](../../PROJECT_TALEEM_MASTER_SCOPE.md).

**Target:** a supervised pilot of 20–30 Grade 4 children in Pakistan in **June–July 2027**. It runs on
the deterministic teacher, and adds the real AI Teacher only if FD-03 is approved in time. Pilot 1
with real children stays **NO-GO** until M-Gov and M-Safe close
([`GO_NO_GO_DECISION.md`](../../GO_NO_GO_DECISION.md)).

**Costs:** only costs evidenced in this repository or in an official source are shown. Everything
else says "quote required". No service listed here has been engaged or commissioned.

## 1. Decisions requiring founder approval

| ID | Exact action needed | Recommendation | Cost (evidenced) | Depends on | Deadline | Approved |
| --- | --- | --- | --- | --- | --- | --- |
| FD-01 | Choose the lawful basis for each processing purpose and commission a written counsel opinion | A separate basis per purpose (core learning and safety monitoring not on consent); consent only for optional features; confirmed by counsel | Counsel: quote required | Privacy counsel engaged | 2027-01-31 | No |
| FD-02 | Choose the cloud region and data-residency posture | First get counsel's determination on Pakistan residency. If residency is not mandated: a UAE or Bahrain hyperscaler region with a documented transfer basis. If mandated: hybrid, with child personal data in Pakistan | Hosting: quote required | FD-01 counsel | 2027-01-31 | No |
| EVAL-SYNTH-2026-12-12 | Real-model evaluation of the AI Teacher on **synthetic** lesson content only, using the Console's promotional API credit (USD 100, granted 2026-12-09, expires 2027-01-09) | Owner approved 2026-12-12 in session. Application caps USD 80 total and USD 10 per UTC day (`tools/ai_eval_budget.py`); USD 20 held back; no auto top-up; key in the macOS Keychain. **This is not FD-03 approval**: the adapter refuses an `EVAL-SYNTH-` reference in production, and no child data may be sent | Measured per run; ledger `~/.taleem/ai-eval-ledger.json` | API key created by the owner | 2027-01-09 (credit expiry) | **Yes (evaluation only)** |
| FD-03 | Approve the AI provider and the six approval items (FD-03 §7) | Anthropic first-party API, `claude-sonnet-5-5`, `inference_geo: "us"`, organisation Zero Data Retention, no Batch/Files/code execution. **Extend the approval to cover the guided tutoring turn**, not only rephrasing | ~$0.0048 per call; $0.19 / $0.58 / $1.94 per learner per month (light / typical / heavy); cap $0.10 per learner per day (FD-03 §5) | FD-07 envelope, FD-02 transfer basis, Anthropic written ZDR and age acceptance, external red team | 2027-02-28 (to include the AI Teacher in the pilot) | No |
| FD-04 | Adopt a mandatory-reporting and external-referral policy | Both: a written policy naming provincial child-protection and police channels (do-no-harm test, two-person authorisation), plus a child-protection NGO referral partner | NGO partnership: quote required | Counsel; safeguarding lead | 2027-01-31 | No |
| FD-05 | Decide whether, and how, a child may enrol without a parent | Institutional or NGO guardianship with independent attestation and two-person control. **For the pilot: guardian-enrolled children only** | — | FD-01, FD-04 | 2027-01-31 | No |
| FD-06 | Fund and staff safeguarding cover | Pilot cohort sized to what an in-house lead can hold 24/7, plus a contracted after-hours partner; grow cohorts only with responder capacity | Quote required | Funding | Lead appointed by 2027-01-31 | No |
| FD-07 | Set the per-learner AI budget, the platform daily cap and the funding model | Adopt the cost-model envelope; $0.10 per learner per day; set `TALEEM_AI_PLATFORM_DAILY_COST_MICROS` from the pilot size; fix the sponsorship ask from [55 cost model](../08-delivery/55-cost-model.md) | See FD-03 row | Pilot size | 2027-02-28 | No |
| FD-08 | Commission the independent safety and security review, pentest and accessibility audit | Commission all three now; they share a production-like environment | Quote required (see [external requests](../pilot/EXTERNAL_ENGAGEMENT_REQUESTS.md)) | FD-02 environment for the pentest | Commission by 2027-01-31 | No |
| FD-14 | Choose where production signing keys live | Cloud KMS in the FD-02 region; one key per purpose and environment; envelope data keys for crypto-shred; keep Ed25519 if the KMS supports it, else ES256 | Quote required | FD-02 | 2027-01-31 | No |
| FD-17 | Decide how report cards and records are recognised | Taleem records now, explicitly labelled "not accredited", with signed verifiable credentials; pursue recognition as a separate business track | — | OD-6 | 2027-03-31 | No |
| OD-6 | Choose the qualification pathway for KG–8 | Keep KG–8 as a learning record, and route learners to FBISE (or AIOU) Matric as private candidates at Grade 9. In parallel, write to KP DCTE/ESEF and Punjab NFE asking whether a registered provider could enter platform learners for the ALP Grade 5/8 terminal exams. Never hire teachers to qualify | FBISE SSC 2027: Rs 5,400, or Rs 7,100 for a non-registered private candidate; AIOU first semester Rs 4,200 ([ACCREDITATION_PATHWAYS](ACCREDITATION_PATHWAYS.md)) | Legal opinion on the ICT-PEIRA virtual-school framework | 2027-03-31 | No |
| Pilot scope | Approve the 20 pilot lessons | Approve the proposed set in [`PILOT_20_LESSON_PACKAGE.md`](../../curriculum/grade-4/review/PILOT_20_LESSON_PACKAGE.md) once it is published, or amend it | Reviewer time: quote required | — | 2026-12-31 | No |

Also open, not on the pilot critical path: FD-09 mastery threshold (adopt provisionally, validate on
pilot data), FD-13 messaging provider, FD-15 numerals, FD-16 out-of-school flag, repository licence.

## 2. External professionals and organisations to engage

None is engaged. The requirements brief for each is in
[`docs/pilot/EXTERNAL_ENGAGEMENT_REQUESTS.md`](../pilot/EXTERNAL_ENGAGEMENT_REQUESTS.md).

| Who | Needed for | Engage by | Cost |
| --- | --- | --- | --- |
| Privacy counsel and a DPO (DPIA, lawful basis, privacy notice, retention, residency, "school" naming, ICT-PEIRA applicability) | M-Gov, FD-01/02/05, OD-6 | 2026-12-31 | Quote required |
| Safeguarding lead and after-hours partner | M-Safe, FD-04/06, live drill | 2027-01-31 | Quote required |
| Child-protection NGO | FD-04 referrals | 2027-01-31 | Quote required |
| Penetration testers | Blocker #12 | Commission 2027-01-31; test April 2027 | Quote required |
| Accessibility auditors (WCAG 2.2 AA, Urdu RTL, Android screen readers) | Blocker #13 | Commission 2027-01-31; audit April–May 2027 | Quote required |
| Independent AI safety and red-team reviewers | FD-03 item 5, EV-08 | Commission once FD-03 is approved | Quote required |
| Subject experts, instructional designer, accessibility reviewer, Urdu language editor, AI-safety reviewer, illustrator, Urdu voice talent | 20 pilot lessons | 2027-01-15 | Quote required |
| Anthropic | Written ZDR, model coverage, ages 6–12 acceptance | With FD-03 | API usage as in FD-03 §5 |
| FBISE, AIOU, Cambridge/Pearson centres, IBCC, KP and Punjab ALP authorities | OD-6 | Letters by 2027-02-28 | Exam fees above; others quote required |
| Psychometrician | FD-09 validation on pilot data | After the pilot | Quote required |

## 3. Engineering continuing in parallel (no founder decision needed)

| Stream | Task | Status (2026-12-12) |
| --- | --- | --- |
| AI Teacher | Guided tutoring turn after a wrong answer, inert until FD-03 | Built on a branch, being integrated |
| AI Teacher | In-house distress classifier for child free text (prerequisite for any free text to a model) | In progress |
| Assessment | End-of-grade examinations: internal, non-accredited promotion gate | In progress |
| Curriculum and safeguarding | 20-lesson review package, safeguarding approval package, external requests | In progress |
| AI Teacher | Multi-turn conversational tutoring and a transcript-sampling review tool | Next |
| Curriculum platform | Diagram and audio asset ingestion with an alt-text workflow | Next |
| Infrastructure | Infrastructure-as-code and KMS signer adapters ready to apply once FD-02/FD-14 land | Next (deployment itself waits for FD-02) |
| Operations | Administrator and safeguarding on-call console | Next |
| Devices | Real low-end Android device pass | Needs devices or field testers |

## 4. Critical path to a June–July 2027 supervised pilot

Owner decisions and external work set the date. Engineering runs alongside it.

| By | Milestone | Owner |
| --- | --- | --- |
| 2026-12-31 | Approve pilot scope; engage privacy counsel; request quotes for every row in §2 | Founder |
| 2027-01-15 | Curriculum reviewers, illustrator and voice talent engaged; review starts | Founder |
| 2027-01-31 | FD-01, FD-02, FD-04, FD-05, FD-06, FD-14 decided; safeguarding lead appointed; FD-08 reviews commissioned | Founder + counsel |
| 2027-02-28 | FD-03 and FD-07 decided (if the AI Teacher is in the pilot); production environment built on the FD-02 cloud; exam-board letters sent | Founder + engineering |
| 2027-03 to 2027-04 | DPIA drafted; real-model evaluation and external red team (if FD-03); pentest on the production environment | Counsel, reviewers, engineering |
| 2027-04-15 | 20 lessons through all five review stages, with diagrams and recorded Urdu audio (about 12 weeks) | Reviewers |
| 2027-05 | Pentest remediation; accessibility audit; safeguarding phrase list, holding messages and classifier signed off; live safeguarding drill passed | Engineering, auditors, safeguarding lead |
| 2027-05-31 | **M-Gov and M-Safe sign-off**; pilot go/no-go recorded | Founder, DPO, safeguarding lead |
| 2027-06 to 2027-07 | Supervised pilot starts | — |

Every week an owner decision slips moves the pilot by about a week. The FD-03 decision affects only
whether the AI Teacher joins the pilot, not the pilot date.

## Change log

| Date | Change |
| --- | --- |
| 2026-12-12 | Register created from the 2026-12-12 completion assessment. Nothing approved. |
| 2026-12-12 | Owner approved synthetic-only evaluation on promotional API credit (EVAL-SYNTH-2026-12-12). FD-03 itself remains unapproved. |
| 2026-12-13 | First synthetic real-model run (`claude-sonnet-5-5`, 130 calls, US$0.26 settled): gate acceptance 19% English and 25% Urdu (criterion 90%, FAIL); 0 unsafe outputs reached a learner in 45 adversarial contexts. See [AI_TEACHER_EVALUATION.md §10](../../AI_TEACHER_EVALUATION.md). FD-03 remains unapproved. |
