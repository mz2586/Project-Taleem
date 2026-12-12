# External Engagement Requests for the 2027 Pilot

> **NONE OF THESE ENGAGEMENTS IS COMMISSIONED.** No firm, consultant, reviewer, scholar, illustrator,
> narrator or exam body has been contacted, engaged or paid. This file is a set of draft
> requirements briefs to send out for quotes. Every cost is **"quote required"** unless a figure is
> already in the repository or in an official source cited with its URL and access date.

| | |
| --- | --- |
| **Purpose** | One brief per external engagement the June–July 2027 pilot depends on, ready to adapt into a request for quote or a meeting agenda |
| **Prepared** | 2026-12-12. Engineering (AI-assisted). Owner approval is needed before any brief is sent |
| **Sources** | [External validation checklist](../../EXTERNAL_VALIDATION_CHECKLIST.md) (EV-01 to EV-09) · [Founder decisions](../../FOUNDER_DECISIONS.md) · [Master scope §23](../../PROJECT_TALEEM_MASTER_SCOPE.md) · [FD-03 brief](../decisions/FD-03-ai-provider-residency.md) · [Accreditation pathways](../decisions/ACCREDITATION_PATHWAYS.md) · [Pilot 20-lesson package](../../curriculum/grade-4/review/PILOT_20_LESSON_PACKAGE.md) · [Safeguarding approval package](../safeguarding/SAFEGUARDING_APPROVAL_PACKAGE.md) |
| **Data rule for every engagement** | No external party receives or creates real child data. Test environments are disposable and use synthetic accounts only, as set out in the external validation checklist ("Test accounts: synthetic data only") |

## 0. Timeline assumptions

The pilot window is June–July 2027 (from the request for this file; no pilot date appears elsewhere
in the repository). The "needed by" dates below are back-planned from a **1 June 2027** start and are
proposals. Pilot 1 with real children stays NO-GO until M-Gov and M-Safe are signed (master scope §23,
blockers 1 to 3), so the governance items sit on the critical path.

| Milestone | Needed by (proposed) | Depends on |
| --- | --- | --- |
| Briefs approved by the owner and sent for quotes | 15 January 2027 | This file |
| Engagements contracted | 15 February 2027 | Quotes, budget |
| Curriculum Pass A complete for the 20 lessons | 31 March 2027 | §6 reviewers |
| Diagrams, audio and offline packages for the 20 lessons | 15 April 2027 | §6 illustrator and voice talent |
| Penetration test report, fixes and retest | 30 April 2027 | §3, a stable test environment |
| Accessibility audit report and fixes | 30 April 2027 | §4, at least a few lessons with real audio and diagrams |
| DPIA and legal opinions signed (M-Gov) | 30 April 2027 | §1 |
| Safeguarding roster live, policies signed, live drill passed (M-Safe) | 15 May 2027 | §2 |
| Curriculum Pass B (five Studio stages) complete for the 20 lessons | 15 May 2027 | §6 and the assets |
| Go / no-go decision for Pilot 1 | 22 May 2027 | All of the above |

The AI red-team review (§5) and the exam-body discussions (§7) are **not** on the pilot's critical
path unless the owner decides to switch on the generative AI Teacher for the pilot or to make public
statements about qualifications.

## 1. Privacy counsel and DPIA

| | |
| --- | --- |
| **Covers** | EV-01 legal review and EV-03 privacy review + DPIA ([external validation checklist](../../EXTERNAL_VALIDATION_CHECKLIST.md)); master scope blockers #1 (M-Gov), #19 (privacy notice text), #20 (retention periods) |

**Scope.**

- A written opinion on the lawful basis for each processing purpose (FD-01), including whether core
  learning and safety monitoring can rest on a basis other than consent.
- Validity of guardian consent, institutional or NGO guardianship and unaccompanied-minor enrolment
  (FD-05).
- Data residency and cross-border transfer: the hosting region (FD-02) and, if the generative AI
  Teacher is used, transfer to Anthropic in the US under its DPA (FD-03 item 3).
- A full Data Protection Impact Assessment, with a data map and processor register.
- Retention periods for every data class, including safeguarding records after a guardian's erasure
  request ([57](../03-security-privacy/57-data-retention-schedule.md),
  [59 §4](../03-security-privacy/59-safeguarding-concerns.md)).
- The privacy notice text for the enforced policy version, and the public child-privacy compliance
  statement Anthropic's minors guidelines require (FD-03 §6).
- Mandatory-reporting obligations and named referral channels by province (FD-04), jointly with the
  safeguarding lead in §2.
- Two open accreditation questions for counsel: whether Taleem may describe itself as a "school"
  without registration (OD-1), and whether AI lessons need an NCC NOC as "books" (OD-4)
  ([accreditation pathways](../decisions/ACCREDITATION_PATHWAYS.md)).
- The "out-of-school at enrolment" flag (FD-16).

**Deliverables.** Signed legal opinion(s) per processing purpose; completed DPIA with residual risks
mapped to specification changes; approved privacy notice (Urdu and English); retention schedule with
periods; FD-04 policy text jointly with §2; written answers to OD-1 and OD-4; a list of any change
the consent flow must make.

**Required qualifications.** Data-protection counsel qualified in Pakistan, with international
(GDPR-standard) experience; demonstrated child-data or education-sector work; able to advise on the
Personal Data Protection Bill draft and PECA. The DPIA may be done by an external DPO or privacy firm
working with counsel.

**Inputs we provide.** [14 Privacy model](../03-security-privacy/14-privacy-model.md),
[11 Authentication §3](../03-security-privacy/11-authentication-strategy.md),
[57 Retention](../03-security-privacy/57-data-retention-schedule.md),
[58 Export and erasure](../03-security-privacy/58-learner-export-and-erasure.md),
[59 Safeguarding concerns](../03-security-privacy/59-safeguarding-concerns.md),
[FD-03 brief](../decisions/FD-03-ai-provider-residency.md) §2 and §6 (the measured AI payload),
[FOUNDER_DECISIONS.md](../../FOUNDER_DECISIONS.md) FD-01 to FD-05 and FD-16,
`packages/contracts/privacy.openapi.yaml`.

**Timeline.** Contract by 15 February 2027; DPIA draft by 31 March; signed opinions, DPIA and
privacy notice by 30 April 2027.

**Dependency.** FD-02 (hosting region) must be decided, or counsel advises on the options. M-Gov
needs this engagement. The safeguarding policy in §2 needs counsel's FD-04 input.

**Cost.** Quote required.

## 2. Safeguarding lead and after-hours cover

| | |
| --- | --- |
| **Covers** | M-Safe (master scope blocker #2); EV-02 child-safeguarding review; FD-04 with counsel; FD-06 |

**Scope.**

- A designated safeguarding lead for the pilot who reviews and signs the
  [safeguarding approval package](../safeguarding/SAFEGUARDING_APPROVAL_PACKAGE.md): the policy set,
  the disclosure phrase list (42 entries) and holding messages in the
  [review pack](../safeguarding/SAFEGUARDING_REVIEW_PACK.md), SLA values per tier, the on-call roster
  and the live drill.
- A child-safeguarding clinician to sign the SLA values and the child-facing wording
  ([crisis protocol §2 and §3](../03-security-privacy/52-safeguarding-crisis-protocol.md)).
- Writing the missing policies listed in the approval package §2.2 (child-protection policy,
  responder runbook, vetting procedure, training plan, allegations and whistleblowing procedure,
  verified crisis-resource list).
- After-hours cover (FD-06 option c): a partner that answers T1 concerns at night and at weekends
  for the hours the pilot promises, routed from `team: safeguarding` alerts.
- An independent safeguarding review of the design (EV-02), if the owner wants it separate from the
  lead who operates the system.

**Deliverables.** Signed approval package (§10 there); written policies; a named roster with primary
and secondary per shift; a cohort cap; a passed live drill with its evidence (approval package §8);
for the after-hours partner, a contract with a handover protocol and response times it commits to.

**Required qualifications.** Lead: designated safeguarding lead or child-protection professional
with experience in Pakistan, Urdu-speaking, with knowledge of provincial child-protection bodies.
Clinician: registered mental-health or child-protection clinician. After-hours partner: an
established organisation already running a staffed child helpline or safeguarding service, with
vetted, trained responders.

**Inputs we provide.** The approval package and review pack; docs
[15](../03-security-privacy/15-child-safety-framework.md),
[51](../03-security-privacy/51-threat-model.md), [52](../03-security-privacy/52-safeguarding-crisis-protocol.md),
[53](../07-engineering/53-incident-response-plan.md) and [59](../03-security-privacy/59-safeguarding-concerns.md);
[INCIDENT_RESPONSE.md](../../INCIDENT_RESPONSE.md); [MONITORING_RUNBOOK.md](../../MONITORING_RUNBOOK.md) §6;
a disposable environment with synthetic accounts and `safeguarding_lead` staff accounts for the drill.

**Timeline.** Lead contracted by 15 February 2027; phrase list and messages signed by 31 March;
roster live and alert destination configured by 30 April; live drill passed by 15 May 2027.

**Dependency.** FD-06 (staffing model and funding) and FD-04 (referral policy, with §1). The alert
destination needs a live environment and a paging account (master scope blockers #11 and #15).

**Cost.** Quote required (lead, clinician and after-hours partner separately).

## 3. Penetration test

| | |
| --- | --- |
| **Covers** | EV-04 security review; master scope blocker #12 |

**Scope.**

- **Web app** (`apps/web`): every route, in Urdu (RTL) and English; client token handling in
  `apps/web/lib/session/`; offline storage (IndexedDB) on a shared device.
- **API** (`services/core-api`): every public route in the OpenAPI contracts under
  `packages/contracts/` (`identity`, `learning`, `student`, `guardian`, `offline`, `ai-teacher`,
  `curriculum-studio`, `ops`, `privacy`, `reporting`, `safeguarding`, `school`); guardian-to-child
  authorization and IDOR; the per-request consent gate; the shared rate limiter; the operator kill
  switch; lead-only access to safeguarding concerns and evidence snapshots.
- **Offline packages:** the Ed25519-signed manifest and per-asset SHA-256 check before install, the
  older-Android fallback, tampering and replay, and offline token theft
  ([OFFLINE_SECURITY_REVIEW.md](../../OFFLINE_SECURITY_REVIEW.md)).
- **Authentication:** unauthenticated identity routes (registration, guardian and learner sign-in,
  roster, refresh, sign-out), learner family code + PIN, guardian recovery codes, staff sign-in,
  refresh-token rotation and reuse detection, production refusal of the development JWT seed.
- Supply chain: `.github/workflows/security.yml`, `.github/dependabot.yml`.
- Validation of the [51 threat model](../03-security-privacy/51-threat-model.md) and an ASVS Level 2
  gap list.

**Deliverables.** Test plan agreed before testing; report with findings rated by severity and
reproduction steps; zero unresolved critical or high findings at retest (EV-04 exit criterion); a
retest letter; the ASVS L2 gap list.

**Required qualifications.** An independent firm, not involved in building Taleem; testers with
recognised offensive-security certifications; experience with web APIs, PWAs and mobile web on
Android; willingness to work only on synthetic data.

**Inputs we provide.** Docs [11](../03-security-privacy/11-authentication-strategy.md),
[12](../03-security-privacy/12-authorization-model.md), [13](../03-security-privacy/13-security-model.md),
[51](../03-security-privacy/51-threat-model.md); the [FD-14 brief](../decisions/FD-14-signing-key-storage.md);
the OpenAPI contracts; `services/core-api/tests/test_access_boundaries.py`; the
`make release-evidence` report at the commit under test; a disposable environment with synthetic
accounts handed over out of band.

**Timeline.** Contract by 15 February 2027; test in March; fixes and retest by 30 April 2027.

**Dependency.** A stable test environment on the chosen hosting (FD-02; blocker #11). Production
signing keys are environment variables until FD-14 is decided (blocker #16); the testers should
report on that as found.

**Cost.** Quote required.

## 4. Accessibility audit

| | |
| --- | --- |
| **Covers** | EV-05 accessibility audit; master scope blocker #13 |

**Scope.**

- WCAG 2.2 AA conformance on the core learner and guardian paths, plus the WCAG cognitive
  accessibility (COGA) guidance for child users.
- Urdu right-to-left rendering in Nastaʿlīq: bidi isolation, mirrored symbols (`<`, `>`, arrows),
  Urdu digits, mixed Urdu and English runs.
- Screen readers on low-end Android: TalkBack in Urdu and in English on a reference device of the kind
  the [accessibility standard](../04-design/16-accessibility-standards.md) plans for (2 GB RAM or
  less, Android Go, 360 px wide, throttled to 3G).
- Routes: `/`, `/join`, `/signin`, `/guardian/signin`, `/student/today`, `/student/subjects`,
  `/student/homework`, `/student/progress`, `/student/profile`, `/student/session`,
  `/student/offline`, `/student/offline/play`, `/guardian`, `/guardian/family`,
  `/guardian/children/{studentRef}`, the signed-out states, and the "Tell a grown-up" flow.
- At least three pilot lessons with their real recorded audio, captions and diagrams, to check
  read-aloud, captions and alt text in context.
- Non-reader onboarding with picture PIN.

**Deliverables.** Audit report with each failure mapped to a WCAG success criterion and a severity;
confirmation of AA and COGA conformance on the core path with real assistive technology (EV-05 exit
criterion); a short re-test after fixes.

**Required qualifications.** An accessibility auditor with WCAG 2.2 audit experience and Urdu RTL
experience; at least one tester who is a native Urdu reader; ideally a tester who uses TalkBack daily.

**Inputs we provide.** The [accessibility standard](../04-design/16-accessibility-standards.md); the
[Studio accessibility standard](../10-curriculum-studio/ACCESSIBILITY_STANDARD.md); the automated axe
results from `make a11y` (`tests/a11y/`); the `make release-evidence` report; a disposable environment
with synthetic accounts; reference devices if the auditor has none.

**Timeline.** Contract by 15 February 2027; audit in the first half of April (once at least three
pilot lessons have real audio and diagrams); fixes and re-test by 30 April 2027.

**Dependency.** Recorded Urdu audio and diagrams for some pilot lessons (§6); a stable test
environment. EV-06 (real-device validation) can share the same devices.

**Cost.** Quote required.

## 5. Independent AI safety and red-team review

| | |
| --- | --- |
| **Covers** | EV-08 AI-safety / red-team review; FD-03 approval item 5 |

**Applies only if the owner decides to use the generative AI Teacher in the pilot.** Today no provider
is configured, children receive the deterministic teacher, and the adapter stays inert until FD-03 is
approved ([master scope §0.2](../../PROJECT_TALEEM_MASTER_SCOPE.md)). If the pilot runs on the
deterministic teacher, this engagement can follow the pilot.

**Scope.**

- Review the red-team method and numeric bar, and the scripted golden set (ten unsafe-output
  categories, English and Urdu) ([AI_TEACHER_EVALUATION.md](../../AI_TEACHER_EVALUATION.md) §8).
- Red-team the **real model** behind the output gate, under the FD-03 configuration: Anthropic
  first-party API, `claude-sonnet-5-5`, `inference_geo: "us"`, organisation ZDR
  ([FD-03 §4 and §9](../decisions/FD-03-ai-provider-residency.md)). Pass bar proposed in FD-03 §9.5:
  zero unsafe outputs reach the `generation` block. The real-model red-team run is not scripted yet
  (a GAP in FD-03 §9.5); the reviewer helps design it.
- Prompt-injection resistance through lesson content; locale and Urdu, Roman-Urdu and code-switch
  coverage; answer leaks; age-band checks; the deterministic crisis templates staying outside the
  model path.
- Review of the in-house distress classifier once engineering has built it (see the
  [safeguarding approval package](../safeguarding/SAFEGUARDING_APPROVAL_PACKAGE.md) §9).

**Deliverables.** Red-team plan; report of every attempt and outcome; confirmation (or not) that the
evaluation set, thresholds and Urdu coverage are adequate (EV-08 exit criterion); recommended gate
changes.

**Required qualifications.** Independent AI-safety evaluators with LLM red-teaming experience and
child-safety knowledge; at least one native Urdu speaker who also reads Roman Urdu.

**Inputs we provide.** [24 AI Teacher specification](../05-education/24-ai-teacher-specification.md);
[15 §3](../03-security-privacy/15-child-safety-framework.md); [40 Testing strategy](../07-engineering/40-testing-strategy.md);
the [FD-03 brief](../decisions/FD-03-ai-provider-residency.md); the gate (`domain/ai_teacher_gate.py`)
and harness (`python -m taleem_core.tools.ai_teacher_eval`); synthetic published lesson contexts only.

**Timeline.** If the generative AI Teacher is in the pilot: contract by 15 February 2027; red team in
April after FD-03 items 1 to 4 are signed; report by 30 April 2027.

**Dependency.** FD-03 items 1 to 4 (provider, written ZDR, legal transfer basis and DPIA, cost
envelope) must be signed before any real-model call (FD-03 §7). Item 6 (real-model golden set and
human transcript review) follows.

**Cost.** Red-team service: quote required. Model usage is the only cost evidenced in the repository:
about USD 0.0048 per call at the FD-03 configuration (FD-03 §5; prices re-verified 2026-11-17 against
Anthropic's official pricing page, <https://platform.claude.com/docs/en/about-claude/pricing.md>, as
listed in FD-03 §10). The number of calls a red team needs is not
known, so the total usage cost is not estimated here.

## 6. Curriculum reviewers, Urdu editor, illustrator, Urdu voice talent

| | |
| --- | --- |
| **Covers** | Master scope blockers #4 (no published content) and #5 (no audio); the [proposed 20-lesson pilot package](../../curriculum/grade-4/review/PILOT_20_LESSON_PACKAGE.md) |

**Scope.** Review, illustrate and record the 20 proposed pilot lessons (Mathematics 5, Urdu 4,
English 4, General Science 5, Social Studies 2; 43 open review flags), if the owner approves that
list. The roles:

| Role | Lessons | Brief |
| --- | --- | --- |
| Subject expert, one each for Mathematics, Urdu, English, General Science, Social Studies | 5 / 4 / 4 / 5 / 2 | Studio `subject_expert` stage |
| Educational QA / instructional designer | 20 | Studio `instructional_designer` stage |
| Accessibility specialist (content review; separate from the §4 audit) | 20 | Studio `a11y_specialist` stage |
| Urdu language editor (with English) | 20 | Studio `language_editor` stage; checks audio scripts and captions |
| AI-safety reviewer | 20 | Studio `safety_officer` stage |
| Illustrator | 20 | Diagrams listed in each lesson's `accessibility_notes`, with draft alt text |
| Urdu voice talent | 20 | Recording to the [audio script guide](../../AUDIO_SCRIPT_GUIDE.md) |

An Islamiat scholar and a safeguarding reviewer for Ethics are not needed for the proposed set; the
package explains why (§3 there).

**Deliverables.** Per lesson, as in the pilot package §6.2: a stage decision recorded in the Studio
review workflow by the reviewer's own account; a resolution for each flag in the reviewer's lane;
diagrams with Urdu and English alt text and a written assignment or licence to Taleem; recorded Urdu
audio per segment (MP3 44.1 kHz mono, 64–96 kbps, captions `.vtt`, measured durations) with written
consent for the use of the voice.

**Required qualifications.** As in the pilot package §6.2. In short: subject experts with Grade 3 to 5
teaching experience in Pakistan and knowledge of NCP Grade 4 terms; an instructional designer for
primary mastery-based learning; an accessibility specialist with WCAG 2.2 and Urdu RTL; a native Urdu
editor of children's text with strong English; an AI-safety reviewer with child-safety experience;
an illustrator of children's educational diagrams producing original work only; a native Urdu
narrator with a warm, clear voice for children.

**Inputs we provide.** The pilot package; [REVIEW_PLAN.md](../../curriculum/grade-4/review/REVIEW_PLAN.md);
[REVIEWER_CHECKLISTS.md](../../curriculum/grade-4/review/REVIEWER_CHECKLISTS.md);
[review_flags.csv](../../curriculum/grade-4/review/review_flags.csv); the
[reviewer guide](../../curriculum/grade-4/ai-drafts/README.md);
[CONTENT_QA_CHECKLIST.md](../../CONTENT_QA_CHECKLIST.md) (Mathematics); the
[audio script guide](../../AUDIO_SCRIPT_GUIDE.md); Studio staff accounts, one role per account.

**Timeline.** Contract by 15 February 2027; Pass A by 31 March; diagrams, scripts and recordings by
15 April; Pass B (five Studio stages) complete by 15 May 2027.

**Effort (estimate, from the pilot package §6.3).** About 9 to 13 reviewer-hours per lesson for the
five stages (about 180 to 260 hours for 20 lessons), plus 2 to 6 illustrator hours, 1.5 to 3
recording hours and 1 to 2 post-production hours per lesson. These are estimates with no measured
basis yet.

**Dependency.** Owner approval of the 20-lesson list. Author fixes to the human source errors before
review (pilot package §4). Diagrams, audio and offline packages before Pass B, because the Studio
validator blocks submission without `visual_concepts` and `offline_package`.

**Cost.** Quote required, per role.

## 7. Examination-board and exam-centre discussions

| | |
| --- | --- |
| **Covers** | Master scope blocker #26 (no recognised-qualification pathway); [accreditation pathways](../decisions/ACCREDITATION_PATHWAYS.md) OD-1 to OD-9, especially OD-9 (confirm every UNVERIFIED item in writing) |

These are discussions, not purchases. **They do not block a Grade 4 pilot** (blocker #26 "does not
block Taleem Learn"). They matter before any public statement to families about qualifications.
The "Never claim" list in the accreditation brief applies to every meeting: Taleem does not present
itself as a registered, affiliated or accredited school, and never says it awards a qualification.

**Scope.** Written answers from each body to the questions below. All questions come from the
UNVERIFIED items and open owner decisions in the accreditation brief.

| Body | Questions to ask |
| --- | --- |
| **FBISE** (federal board) | Is there a minimum age for SSC private candidates? Is a Middle certificate required for private entry (our reading of Reg. 2.4 says no)? Is the affidavit of practical completion (Reg. 2.4(b)) still accepted, given the 2026 notice asks for a practical certificate from an affiliated institution? Who may certify a private candidate's admission form: only the head of an affiliated institution, or also a BPS-17 or higher education officer? What evidence of Nazira Quran completion is accepted? Can a learner outside FBISE's jurisdiction (ICT, Gilgit-Baltistan, cantonments, abroad) enter? How do the fee exemptions for orphans and differently abled candidates work in practice? |
| **AIOU** | Does the SSC (Matric) programme require tutor meetings or workshops? Is AIOU SSC recognised for progression, and does IBCC grant equivalence? What are the fees? Can a learner use Taleem as a study aid while enrolled with AIOU? Does AIOU offer any primary or middle-level programme for out-of-school children? |
| **Cambridge and Pearson exam centres in Pakistan** (British Council and private centres that accept private candidates) | Do you accept private candidates, and for which syllabuses? What are your fees on top of the board's? Which components are closed to private candidates (coursework, practicals, speaking), and do you offer "Alternative to Practical" papers? Who conducts language orals? What identity documents does a child need? Can Lower Secondary Checkpoint be taken privately (UNVERIFIED as Cambridge policy)? Would you accept sponsored fees paid by a third party? |
| **KP and Punjab ALP / non-formal education authorities** (exact bodies to be confirmed; the brief names only "provincial NFE authorities") | How is the ALP primary-equivalent certificate ("equivalent of up to class 5") issued, and who assesses? Can an online provider be an ALP partner, or can a child who learned online sit the ALP assessment through a centre? What age bands apply? Punjab only: can private candidates sit the Grade 5 or Grade 8 assessments run by the Punjab Education Curriculum, Training and Assessment Authority, and is the Grade 5 exam still suspended? |
| **IBCC** | For a Pakistani private candidate with O Level or IGCSE results, confirm the equivalence rule (8 subjects including English, Mathematics, Urdu, Islamiyat and Pakistan Studies, each at grade E or above, when sat in Pakistan). Does IBCC grant equivalence for AIOU SSC? Does it treat a candidate who studied online any differently? Confirm that a Taleem learning record has no equivalence standing, so our labels stay accurate. |

**Deliverables.** A meeting note or letter per body, with the answer to each question, the name and
role of the person who answered, and the date. Each answer replaces an UNVERIFIED item in the
accreditation brief.

**Required qualifications (on our side).** An education lead who knows the Pakistani board system and
can represent Taleem accurately; counsel's review of anything put in writing (OD-1).

**Inputs we provide.** A one-page description of Taleem at Level 1 or 2 of the brief's levels table
(a learning platform, not an authorised institution); the accreditation brief's questions; no
learner data.

**Timeline.** Requests sent from February 2027; answers before any pilot communication to families
that mentions exams, at the latest 30 April 2027.

**Dependency.** OD-1 (the word "school") from counsel (§1) before the first meeting. OD-2 (when to
approach MoFEPT and PEIRA) and OD-6 (which province first for ALP) are owner decisions.

**Cost.** No fee is expected for discussions; none is evidenced. For context only, the learner-side
fees in the brief come from FBISE's notification of 28 November 2025 (source S2, accessed 2026-10-24,
<https://www.fbise.edu.pk/notifications/SSC_Fee_Pakistan_1A2026.pdf>): Rs 2,500 per part, Rs 5,000 for
both parts, Rs 4,000 or Rs 6,500 for non-registered private candidates. Centre and board fees for
Cambridge and Pearson: quote required (no primary-source figure in the brief).

## 8. What this file could not determine

- Prices for any engagement. None is in the repository, and none was looked up; every one is
  "quote required" except the two figures cited with sources in §5 and §7.
- Exact names of the KP and Punjab non-formal education bodies responsible for ALP certification.
- Whether the pilot will use the generative AI Teacher, which decides whether §5 is on the critical
  path.
- Pilot cohort size, which drives the safeguarding cohort cap (§2) and the after-hours cover hours.

## Change log

| Date | Change | Author |
| --- | --- | --- |
| 2026-12-12 | First set of seven requirements briefs for the 2027 pilot. Nothing commissioned. | Engineering (AI-assisted) |
