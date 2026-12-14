# Project Taleem — Master Product Scope & Roadmap

**Status:** Living document — the single authoritative scope-status and execution reference ·
**Last updated:** 2026-12-12 · **Repository HEAD at last update:** `69eb089`

**Binding product definition:** [`docs/GLOBAL_PRODUCT_SCOPE.md`](docs/GLOBAL_PRODUCT_SCOPE.md)
(revised 2026-10-24 to the definitive mission in §0). That document says *what* the product must
be: a global, **AI-led, online-only school with no hired teaching workforce**, free for children
who cannot afford school, launching in Pakistan. It also defines Releases R1–R4 and the R1
acceptance condition. This document says *how much of it exists*, with evidence, and what is
built next.

This is the **single high-level reference** for what Project Taleem is, what it will be when it is
finished, and exactly how much of it exists today. It does not replace the detailed blueprint — the
94 documents under [`docs/`](docs/) and the architecture records at the repository root remain
authoritative for their subjects, and this document links to them rather than restating them.

**Reading rule.** Every status claim below is tied to evidence in this repository: a source file, a
test, a migration, a contract, or a CI run. Where evidence does not exist, the status says so.
Nothing here is marked complete because it was planned, designed, or reported complete elsewhere.

---

## 0. Definitive mission (authoritative since 2026-10-24)

**The AI is the teacher. The platform is the school. Education should be free for children who
cannot afford it.**

Taleem is an AI-led, online-only school. It does not hire teachers to deliver lessons, and it is
not a teacher-led virtual school or an LMS for existing schools. Humans are required only where
quality, safety and legitimacy demand it: curriculum review and subject-expert approval,
safeguarding oversight, legal compliance, independent evaluation, and accreditation. **No learner
journey may depend on a teacher existing.** Classes, assignments and teacher marking stay as
optional tools for a guardian, mentor or partner, and each one gets an AI-led or system path.
**Success** means a child can learn through AI instruction, do meaningful activities, receive
feedback, demonstrate mastery, keep progress offline, and follow a structured path without paying
for a teacher or private school. No accreditation or qualification is claimed before authorization.
Full text: [`docs/GLOBAL_PRODUCT_SCOPE.md`](docs/GLOBAL_PRODUCT_SCOPE.md).

### 0.1 The eleven required capabilities: evidence-backed status (at `86efa54`)

Statuses: `complete-and-verified` (source + tests + CI evidence) · `implemented-but-unverified` ·
`in-progress` · `not-started` · `blocked-by-external-decision`. Unreviewed content is never
counted as working curriculum.

| # | Capability | Status | Evidence | What remains |
| --- | --- | --- | --- | --- |
| 1 | Structured education (grades, subjects, curricula, objectives) | in-progress | Curriculum packs + persisted hierarchy (`packs.py`, `pk-ncp.json`, `7d3a28a`); 139 Grade 4 objectives, each with a complete **AI first draft, unreviewed** (`0369136`, `3c3b35f`) | human review (external) + publication (0 published); grades other than 4: not-started |
| 2 | AI Teacher (explain, answer, examples, hints, misconceptions, adapt) | implemented-but-unverified (deterministic); generative: blocked-by-external-decision | Curriculum-grounded deterministic teacher: paced explanation, worked examples, graduated hints, misconception detection and remediation, "explain another way", "why this next" (`domain/ai_teacher.py`, `4c8df7b`); generative tier wired behind gate, quota and safety gate, stub-evaluated (`3bcb6dc`); real Anthropic adapter built and tested against a mock transport, refuses to construct without provider + key + inference_geo + ZDR attestation + FD-03 approval ref, data-minimisation guard blocks child free text and identifiers (`9a6af92`); **ask the teacher** (2026-11-17): tap questions (example, common mistake, recap) and typed questions answered by quoting the published lesson verbatim, never item prompts, hints or answer keys, with an honest "not in this lesson" (`domain/lesson_qa.py`, `POST …/sessions/{id}:ask`, `test_ai_teacher_ask.py` 19 tests, web panel + `askTeacher.test.ts` 9 tests). Typed questions pass the homework disclosure screen first and are off unless `ai_teacher.ask_free_text` is on, with live `ai_teaching` consent | FD-03 for a real model (recommendation in §0.2); typed questions in production need M-Safe approval of the phrase list and the holding message (crisis protocol §3) |
| 3 | Diagnostics, exercises, homework, automated marking, examinations, reports, records | complete-and-verified (software) | Diagnostic placement (`5524063`); five auto-marked interaction kinds (`b9664f8`); **teacher-free homework**: practice from every studied lesson, exact-key auto-marking with retry, open answers saved for compare-your-answer and never shown as marked (`6f763e4`); **unit checks** (resumable sittings, rule-based scoring, per-objective breakdown, remediation, retakes) and the **academic record** (`ec67b01`); system-issued report cards with evidence-pinned versions (`65e7181`); CI incl. PostgreSQL + browser journey green (`ce5c906`) | AI rubric marking of open answers: blocked-by-external-decision (FD-03 + in-region distress classifier); proctored, promotion-bearing examinations: not-started (accreditation path) |
| 4 | Learning intelligence (mastery, revision, next steps) | complete-and-verified | BKT mastery, forgetting model, decision graph, spaced review, explainable recommendations with confidence (`contexts/learning/domain/*`, `test_learning_domain.py`, `test_explainable_recommendations.py`); Today offers **Review now**, a retention check that opens the due idea most at risk of being forgotten (`firstDueReview`, `journey.test.ts`, 2026-11-17) | Psychometric validity work (doc 58) not-started |
| 5 | Complete student journey (enrolment → completion) | in-progress | Enrolment, consent, sign-in, placement, lessons, activities, homework, unit checks, Subjects → Units → Lessons path with completed vs mastered kept distinct, grade completion labelled not accredited (`ec67b01`); browser journey in CI | Opening a specific lesson from the path and remediation (in progress); journey on published, reviewed content needs human review |
| 6 | Guardian access, consent, reporting, child safety | complete-and-verified (software); sign-off: blocked-by-external-decision | Live per-request consent gate (`c8ab6f3`), export and erasure (`59ff51c`), concern reporting and triage (`e73a446`), child-safety content rule (`0369136`), disclosure screen on submitted text (`6f763e4`), lead-only audited access to flagged work with an immutable snapshot; disclosures and their audit trail withheld from the guardian export behind a constant notice (`ec67b01`) | M-Gov / M-Safe sign-off; the disclosure phrase list and holding messages await qualified review: [review pack](docs/safeguarding/SAFEGUARDING_REVIEW_PACK.md) (42 phrases, sign-off form). Screening gaps it found and fixed 2026-11-17: re-screen after a resolved concern (alembic 0022), ask-screen failure, Arabic-keyboard Urdu |
| 7 | Offline-first, durable progress, reliable sync | complete-and-verified (CI browser journey); real devices: implemented-but-unverified | Signed packages (signature mandatory, `7bc14ee`), IndexedDB progress, idempotent sync, offline answers of every interaction kind (`739b66b`), browser offline journey in CI | Real-device validation; homework submission is online only |
| 8 | Global curriculum and localization | in-progress | Curriculum-independent model + packs (`6cba77e`), open BCP-47 locales, independent UI/instruction/region settings, RTL/LTR | Second pack and locale not-started (R3) |
| 9 | Accessibility on affordable devices and low bandwidth | implemented-but-unverified | jsx-a11y strict, axe scan 0 violations in CI, tap-only interactions, Ed25519 fallback for older Android (`4b7e96a`), k6 performance evidence | external assistive-technology audit; real-device check |
| 10 | Sustainable free model, no data selling or child ads | in-progress | Per-learner AI cost ledger and shared quotas (`d11695b`); principles in the binding scope | funding model and quota values (FD-07) |
| 11 | Credible path to recognized qualifications | in-progress (research); authorization: blocked-by-external-decision | [`ACCREDITATION_PATHWAYS.md`](docs/decisions/ACCREDITATION_PATHWAYS.md): 17 routes, 14 incompatibilities with alternatives, 25 sources (45 claims UNVERIFIED). Recommended: **private-candidate exams** (FBISE SSC default; Cambridge/Edexcel International GCSE optional). Boards certify the child, not how they were taught | Re-verified 2026-12-12 against official sources (21 verified, 5 contradicted and corrected, 19 still unverified). FBISE private SSC confirmed: no minimum age or Middle-certificate rule found, Rs 5,400–7,100 for 2027. KP's Alternative Learning Pathways (ALP) do certify Grade 5 and Grade 8 for out-of-school children, but only through registered non-formal providers whose teachers assess, so Taleem could only be a content partner. ICT-PEIRA's virtual-school framework requires certified teachers and registration, so it is **incompatible**. Cognia is incompatible. Cambridge Checkpoint is not open to private candidates. Practical certificates, attestation and exam centres need partners; owner decisions open, incl. OD-6 (ALP content partnership vs KG–8 as a learning record only) |

### 0.3 Acceptance journeys: pass/fail with evidence (at `86efa54`)

A journey passes only with a traceable test. "Synthetic fixture" means the CI journey uses a
generated test lesson, because **no real lesson is published**. "Mock" means a stub model.

| # | Journey | Status | Evidence | Not yet proven |
| --- | --- | --- | --- | --- |
| 1 | New learner: guardian registers, consents, child signs in, starts a lesson | **PASS** (synthetic fixture) | CI `E2E journey (uvicorn + PostgreSQL)` (`tools/e2e_journey.py`); browser journey in the Accessibility workflow (`scripts/e2e-web/`) | On a published real lesson (blocked by review) |
| 2 | AI-led lesson: grounded explanation, hint, answer, response | **PASS (deterministic teacher)** · **mock only (generative)** | Browser journey lesson with hint; `test_ai_teacher.py` grounding tests; generative golden set 33/33 unsafe refused **against a stub** (`3bcb6dc`) | Any real model: not run (FD-03) |
| 3 | Assessment and remediation: scores by defined rules, wrong answers, retries, interruption, repeat submission | **PASS** (choose/fill/order/match/sort) | `test_item_interaction_runtime.py` (78), misconception remediation in `vertical_slice/runner.py`, idempotent sync replay in `test_sync_evidence.py` | Examinations (not built) |
| 4 | Mastery and progress from real evidence | **PASS** | e2e server `total_attempts` 0 → 10 after sync (`bcb431a`); `test_learning_domain.py`; per-learner progress isolation (`23fcb63`) | Real learners |
| 5 | Offline: download, work offline, restart, reconnect, sync without loss or duplicates | **PASS** (Chromium in CI) | Browser offline journey; `OFFLINE_TEST_PLAN.md` §7 guarantee map; mandatory package signatures (`7bc14ee`) | Real low-end Android device; homework offline (online only) |
| 6 | Guardian sees own child only; revocation takes effect | **PASS** | `test_access_boundaries.py`, per-request consent gate (`c8ab6f3`), e2e withdraw → denied | Limited-literacy usability with real guardians |
| 7 | Content and safety: only reviewed content publishes; unsafe content blocked; privacy regressions | **PASS** (software gates) | 5-stage review workflow + no self-approval (`test_curriculum_studio*`), child-safety content rule (`test_curriculum_child_safety.py`), AI output safety gate (stub) | Human reviews themselves (external) |
| 8 | Deployment and recovery: migrations, health, auth, observability, backup | **PARTIAL** | Alembic up/down/up on PostgreSQL in CI; backup drill PASS on dev data; 16 alert rules promtool-checked | **No live environment** (blocker #11), no paging destination (#15) |

### 0.4 Exploring the live application (demo cohort)

The real deployment (`taleem-web-phi.vercel.app`, API `taleem-api.vercel.app`, `TALEEM_ENV=production`)
can be explored through **designated synthetic demo accounts**
([`DEMO_COHORT_CONTRACT.md`](docs/03-security-privacy/DEMO_COHORT_CONTRACT.md)). Demo accounts and
`audience=demo` lessons are isolated in both directions: real learners never see demo content, and
demo accounts see no one else. Demo lessons are **unreviewed AI drafts**, labelled
`[DEMO · unreviewed AI draft]`, and are not curriculum. Live real-browser check:
`tests/a11y/live.demo.spec.ts`. Removal: `python -m taleem_core.tools.demo_cohort --erase`.

**Verified 2026-10-25 on the live deployment** (real Chromium, `tests/a11y/live.demo.spec.ts`,
2/2 PASS): the guardian signs in and sees the demo learner's progress (mastery, accuracy,
achievements, explained next step, report cards, family settings); another child's page shows
"not linked to your account" (API 403/404). The learner signs in with family code + PIN, sees
Today with a recommended next step, progress (118 answers, 84% accuracy), DEMO-labelled homework
with feedback states, three system-issued report cards and offline lesson downloads, and opens a
live lesson that renders its interactive question. Production stays `TALEEM_ENV=production`; the
generic fixture seeder still refuses production.

### 0.2 AI provider: recommendation (FD-03, re-verified 2026-11-17, unchanged)

**Status: blocked-by-external-decision. The real AI Teacher is not operational.** No provider is
configured in any environment, and children receive the deterministic teacher.

Recommended, for one capability only (rephrasing published lesson text): **Anthropic first-party API,
`claude-sonnet-5-5`, a workspace pinned to `inference_geo: "us"`, organisation Zero Data Retention, and
no Batch, Files or code execution.**

- **Why.** Anthropic's terms permit products for minors, with safeguards Taleem already largely meets.
  Google's terms forbid under-18 services. OpenAI is equivalent on price, but would need a new
  adapter and gives no residency gain.
- **Residency.** No provider processes inside Pakistan or in-region in South Asia or the Gulf for a
  current mid-tier model. The choice is a named jurisdiction (US) or "anywhere".
- **Cost.** About $0.0048 per call. That is $0.19 / $0.58 / $1.94 per learner per month at light /
  typical / heavy use, capped by a recommended $0.10 per learner per day.
- **Still to sign.** Six approval items:
  1. the provider;
  2. written ZDR, model coverage and acceptance of ages 6–12, from Anthropic;
  3. transfer basis, DPIA and public child-privacy statement;
  4. the cost envelope;
  5. an external red team;
  6. the real-model golden set plus transcript review.
- **Separate decision.** Child free text stays out of scope until an in-house distress classifier
  exists (FD-04).

Full brief: [`FD-03`](docs/decisions/FD-03-ai-provider-residency.md). The adapter stays inert until
`TALEEM_AI_FD03_APPROVAL_REF` names the recorded approval.

### 0.5 Completion assessment (2026-12-12, at `ad9b425`)

Assessed from the repository, this document, the decision records (`FOUNDER_DECISIONS.md`, FD-03, FD-14,
`ACCREDITATION_PATHWAYS.md`), `GO_NO_GO_DECISION.md`, CI and the deployments. It does not count
commits or tests as progress. Effort is in **engineer-weeks (ew)** for one experienced full-stack
engineer working with AI agents, at the pace of this repository's history. These are estimates, with
roughly ±30% uncertainty.

**Two numbers, deliberately separate:**

- **A. Software completion: about 65%.** This is the share of the software needed to deliver the
  AI-led school product, covering R1 (reliable learning platform) and R2 (real AI Teacher) of
  `docs/GLOBAL_PRODUCT_SCOPE.md`, with the global multi-market engine but not every market's content.
- **B. Real-school launch readiness: about 25%.** This is how close Taleem is to real children using
  it safely and legitimately as an operating school, for a first supervised Grade 4 pilot in Pakistan.

#### A. Software completion: weighted work packages

The weight is the estimated total build effort of each package, so large hard packages count more
than many small finished ones.

| # | Workstream | Weight (total ew) | Remaining ew | Done | Basis |
| --- | --- | --- | --- | --- | --- |
| 1 | Core app and student journey | 16 | 3 | 81% | Journey passes in CI on a browser. Left: fixes after real low-end Android testing; audio playback against real assets; notification channel |
| 2 | Real AI Teacher and provider | 20 | 10 | 50% | Deterministic teacher, gate, Claude adapter, eval/red-team harnesses, budget and spend cap are built. **No real model has ever produced output for evaluation.** Left: guided tutoring turn (in progress), multi-turn conversational tutoring, in-house distress classifier (prerequisite for any child free text to a model), child-safety system prompt, real-model tuning and evaluation after approval, transcript-sampling review tool |
| 3 | Learning intelligence | 10 | 2 | 80% | BKT mastery, forgetting, spaced review, explainable recommendations. Left: threshold calibration hooks (FD-09); psychometric validation needs real data |
| 4 | Curriculum platform (Studio, pipeline) | 10 | 1.5 | 85% | Studio, 5-stage review, gates, provenance, packs. Left: diagram and audio asset ingestion and alt-text workflow |
| 5 | Homework, assessment, exams, progression | 12 | 4 | 67% | Homework, auto-marking, unit checks, record and report cards are verified. Left: end-of-grade examinations (not started), AI rubric marking of open answers (blocked by FD-03 and the classifier) |
| 6 | Offline and sync | 10 | 1.5 | 85% | Signed packages, idempotent sync, offline homework. Left: fixes from real devices |
| 7 | Guardian and academic records | 6 | 1 | 83% | Portal, consent, export, report cards. Left: limited-literacy usability fixes, notifications |
| 8 | Child safety, privacy, identity | 12 | 3 | 75% | Consent gate, triage queue, disclosure screen, erasure, contact-detail removal. Left: KMS keys (FD-14), envelope encryption and crypto-shred, retention configuration, privacy-notice surfaces |
| 9 | Global languages and curricula | 10 | 6 | 40% | Packs, BCP-47 locales, RTL/LTR. **Only one pack (PK-NCP), one grade with content, and two locales.** Left: a second pack and locale end to end, regional configuration, numerals per context (FD-15) |
| 10 | Production infrastructure, security, reliability | 10 | 5 | 50% | Containers, migrations, alerts as code, k6, backup drill on dev data. A Vercel demo deployment exists. **No verified production environment.** Left: infrastructure on the FD-02 cloud, scheduled backups, deployed monitoring and paging, performance re-measured, pentest remediation |
| 11 | Operations and governance tooling | 6 | 3 | 50% | Kill switch, triage queue. Left: administrator role and console, safeguarding on-call tooling, audit review screens |
| 12 | Qualification support | 3 | 2 | 33% | Academic record exists. Left: exam-preparation tracks and portable verifiable records (FD-17) |
| | **Total** | **125** | **42** | **≈ 66%** | Reported as ~65% |

**Remaining engineering effort:** about **42 ew**. With 3–4 parallel streams (AI Teacher;
infrastructure and security; global and curriculum platform; examinations and operations), that is
about **12–16 weeks elapsed**. About **15 ew of it cannot finish before external events**: FD-03
approval for real-model tuning, FD-02/FD-14 for production infrastructure and keys, pentest findings,
and real-device results.

#### B. Real-school launch readiness: weighted gates for a supervised pilot

| Gate | Weight | Done | Contribution | Why |
| --- | --- | --- | --- | --- |
| Software for the pilot scope (A, adjusted) | 25% | 66% | 16.5 | As in table A |
| Reviewed, published pilot curriculum with diagrams and Urdu audio | 25% | 20% | 5 | 139 AI drafts exist (drafting is about 20% of content work). **0 reviewed, 0 published, 0 diagrams, 0 audio files**, and 366 review flags open |
| M-Gov: lawful basis, DPIA, residency, privacy notice, retention | 15% | 10% | 1.5 | Analysis and briefs exist. **No decision is signed** (FD-01, FD-02, FD-05, retention) |
| M-Safe: policy, 24/7 staffing, phrase-list sign-off, live drill | 15% | 15% | 2.25 | Software and the review pack are ready. **No safeguarding lead, no roster, no drill** (FD-04, FD-06) |
| External assurance: pentest, accessibility audit, independent safety review | 10% | 0% | 0 | None commissioned (FD-08) |
| Production operations: environment, on-call, backups, paging | 7% | 25% | 1.75 | Runbooks and alerts as code only |
| Funding and qualification route | 3% | 15% | 0.45 | Cost model and FD-03 cost per learner exist. **No funding committed, no exam-centre partner** |
| **Total** | 100% | | **≈ 27%** | Reported as ~25% |

`GO_NO_GO_DECISION.md` stands: **Pilot 1 with real children is NO-GO** until M-Gov and M-Safe close.

#### Status by workstream: decisions and external dependencies

| # | Workstream | Needs owner decision | Needs external professionals or approvals | Parallel with |
| --- | --- | --- | --- | --- |
| 1 | Core app | — | Real low-end Android device test | all |
| 2 | AI Teacher | FD-03 (six approvals), FD-07 envelope, FD-04 (child free text) | Anthropic written ZDR and acceptance of ages 6–12; external red team (EV-08); transcript reviewers | 3, 5 |
| 3 | Learning intelligence | FD-09 mastery threshold | Psychometrician on pilot data | 2 |
| 4 | Curriculum | Pilot lesson scope | Subject experts, Islamiat scholar, safeguarding reviewer, Urdu language editor, illustrator, Urdu voice talent; NCC/MoFEPT MoU (optional) | all |
| 5 | Assessment and exams | FD-17, exam route | Exam board / centre partner | 2 |
| 6 | Offline | — | Device lab or field testers | all |
| 7 | Guardian | — | Limited-literacy usability test with real guardians | all |
| 8 | Safety, privacy, identity | FD-01, FD-05, FD-14, FD-16 | Privacy counsel, DPO | 10 |
| 9 | Global | Second market choice | Native-language curriculum authors | 4 |
| 10 | Infrastructure | FD-02, hosting account owner | Penetration testers | 8 |
| 11 | Governance and operations | FD-04, FD-06, FD-08 | Safeguarding lead and 24/7 cover or partner; child-protection NGO | — |
| 12 | Accreditation | Private-candidate route (see ACCREDITATION_PATHWAYS) | FBISE / Cambridge / Pearson centres; ALP programme authorities | — |

#### Earliest realistic pilot

A **supervised pilot of 20–30 Grade 4 children in Pakistan** could run on the deterministic teacher
with a narrow published set of about 20 reviewed lessons with audio. Its earliest realistic date is
**June–July 2027**, about 6–7 months from now, assuming all of the following:

- FD-01, FD-02, FD-04, FD-05, FD-06, FD-08 and FD-14 are decided by **end of January 2027**.
- Funding covers reviewers, a safeguarding lead with cover, a pentest and an accessibility audit.
- About 20 lessons complete the 5-stage review, diagrams and Urdu audio in about 12 weeks.
- A pentest and remediation take about 6 weeks, run in parallel.
- A live safeguarding drill passes.

With the **real AI Teacher** in the pilot, add FD-03 approval, the real-model evaluation and an
external red team. These can run in parallel, so the date is the same only if FD-03 is decided by
February 2027; otherwise the AI Teacher follows in a later pilot. Any slip in owner decisions moves
the date one-for-one. Engineering is not the critical path.

### 0.6 Whole-school build: integrated status and live workstream register (2026-12-12, at `86be05f`)

This section records what the "complete global school" build (ECE to Grade 12, configurable per
country) has delivered **as integrated, tested code on `main`**. A capability is listed as built only
if it is merged, its tests pass on the combined tree, and the evidence is named. Building software
for a grade is not the same as having curriculum for it: see "Curriculum reality" below.

**Combined gates at `a46b0f7`** (the last full run; `86be05f` adds only e2e specs, the API journey
test and CI workflows, re-checked separately): ruff, black and mypy (strict) clean; backend pytest
**2,434 passed, 0 skipped** with PostgreSQL enabled; Alembic `downgrade base` → `upgrade head`
clean on PostgreSQL 17 (head `0031_academic_records`); web `tsc`, `eslint` clean and vitest
**1,130 passed**. At `86be05f`: API journey test 11 passed; Playwright cross-role suite **17 passed,
2 `test.fixme`** (report cards, offline play and sync), per the e2e workstream's run; markdownlint 0
errors.

#### Built and integrated

| Capability | Evidence | Limits stated honestly |
| --- | --- | --- |
| Curriculum-independent academic structure: stages, grades, terms, equivalence between packs | Pack schema 2; `curriculum_studio/domain/academic.py`, `equivalence.py`; `GradeScheme` in `learning/domain/progression.py` | Equivalence is structural (age and ISCED level), not a recognised credit-transfer claim |
| PK-NCP pack ECE, KG, G1–G12 | `packs/pk-ncp.json` (subjects from NCC Scheme of Studies 2024) | Subject rosters for ECE/KG list literacy and numeracy only; Pakistan Studies roster gap for G9/G11 is flagged by the inventory |
| Second pack: England National Curriculum (Reception, Y1–Y13) | `packs/gb-eng-nc.json`, `validation_status: unvalidated` | **Configuration only**: no content, no locale review, not a claim that Taleem serves learners in England |
| One AI Teacher adapting by stage and mastery | `ai_teacher_stage.py`, `adaptive_difficulty.py` | Deterministic engine. First synthetic real-model run 2026-12-13 (`claude-sonnet-5-5`): gate acceptance 19% en / 25% ur against a 90% criterion (FAIL), 0 unsafe outputs in 45 adversarial contexts, about US$0.0021 per call ([AI_TEACHER_EVALUATION.md §10](AI_TEACHER_EVALUATION.md)). Not FD-03 approval |
| Grade placement per subject (adaptive), early-years guardian-assisted mode | Migration `0030_placement`; `grade_placement_service.py`; web `/student/placement/grade`; e2e `placement.e2e.ts` | Placement does not yet drive `/path` (workstream in progress below) |
| End-of-grade examinations and promotion | Migration `0025_end_of_grade_exams`; `examination_service.py`; `EXAMINATION_CONTRACT.md`; e2e exam spec | Internal, online-only, `accredited = false` enforced by a database CHECK |
| Academic records: signed report cards and transcripts, public verification | Migration `0031_academic_records`; `contexts/records/`; `ACADEMIC_RECORDS_CONTRACT.md`; `records.openapi.yaml` | Every record says it is not an accredited qualification; production signing needs FD-14 (issuing returns 503 until then) |
| Offline packages for every grade | Migration `0029_offline_packages`; signed packages, resumable manager; e2e `offline-packages.e2e.ts` | Offline unit checks and packaged media in the player are in progress below |
| Stage-aware student experience (ECE/KG minimal text through secondary) | `apps/web/lib/learning/stage.ts`, `design-system/stagePresets.ts` | Not yet tested with real children or devices |
| Distress classifier (prerequisite for any child free text to a model) | `safeguarding/domain/distress_baseline`; `tools/distress_eval` | v2 (2026-12-14): never-tuned holdout recall 81% (`holdout`) and 84% (`holdout2`), false positives 18% / 15%; fails closed to a T3 concern on error; **sign-off C1–C9 is owed by the safeguarding lead** before use |
| Media upload, scan and accessibility gate | Migration `0024_media_blob`; `tests/test_studio_media.py` | The scan is an in-house structural check of the file (type and content rules), not an antivirus engine |
| Production security engineering | `auth/kms_providers.py` (AWS/GCP KMS, ES256 and EdDSA), secret files, `test_security_hardening.py`, `THREAT_MODEL_2026-12.md`, `SECRETS_AND_SIGNING_KEYS.md` | Provider choice is FD-02/FD-14; Terraform not validated (tool not installed here); the hand-written P-256 verifier needs an independent security review; pentest not commissioned (FD-08) |
| Cross-role end-to-end suite and release CI | `apps/web/e2e/`, `.github/workflows/e2e.yml`, `migrations.yml`, `release.yml`, `RELEASE_ENGINEERING.md` | The release workflow only creates a tag on a manual, reviewer-approved run; nothing deploys |
| Synthetic-only AI evaluation mode with hard budget | `tools/ai_eval_budget.py` (US$80 total, US$10 per day, file-locked ledger) | **Not yet run**: the API key has not been placed in the macOS Keychain |

#### Curriculum reality (from `curriculum/CONTENT_INVENTORY.md`)

| Measure | Count |
| --- | --- |
| Grade × subject entries (ECE–G12) | 119 |
| Entries with an official NCP source extracted | 77 |
| Entries marked `source_required` (Urdu, Islamiat, Quran, minority RE, G9–10 General Science) | 36 |
| Planned lessons (one per learning objective) | 5,394 |
| Lessons with an AI draft | 139 (all Grade 4) |
| Lessons in review / approved / published | **0 / 0 / 0** |

All extracted statements are machine-read and marked `text_verified: false`. The inventory tool
refuses any lesson marked approved without a review record. **No grade is complete**; the software
can now carry every grade, but the content for every grade still has to be written and reviewed.

#### Live workstream register

| Workstream | State | Owner | Next |
| --- | --- | --- | --- |
| Studio: complete a draft end to end (visuals, activities, practice items) | **Done** (`bf81297` on main) | — | Section routes with `If-Match`, author-only edits, editor UI; e2e creates and submits its own draft. Drafts with no recorded author stay editable by any subject author |
| Offline unit checks and packaged media in the player | **Done** (`960b817`) | — | Starting a check needs the internet; answering and finishing work offline; server-only scoring. Media on screen verified by unit tests only (no seeded media) |
| Placement drives `/path`; promotion moves the path to the next grade | **Done** (`80dd6cd`) | — | Placed-out units are not counted as mastered |
| Studio: live diagram preview in the draft editor | **Done** (`3352f53`) | — | Reuses the learner diagram renderer; `blob:` URL in `<img>`, clean assets only; previews registered asset ids only |
| Teacher report-card and records e2e | **Done** (`b3d72da`) | — | Teacher sees own class's card; out-of-class learner gets 404 on records and report cards; issuing returns 403. Records checked via API (no teacher records page). Issued-card list in the class view still `fixme` |
| Do placed-out units count toward exam readiness? Should an above-grade subject keep climbing? | Decision | Owner | Currently: no and no |
| Real-model evaluation (synthetic only, US$80 cap) | **Golden set passes in both languages, twice** (2026-12-14: en 96% / 94%, ur 94% / 94%; 90% needed; 0 unsafe in every run). **Urdu held-out 68% / 61%**: not generalising yet. First real multi-turn run: 15 / 18 turns accepted. 84 transcripts captured, **not yet reviewed**. US$1.22 settled, US$76.81 of the cap left | Engineering, reviewers | Generic Urdu fixes judged on a new held-out set; human transcript review (§9.1); then FD-03 |
| Multi-turn guided tutoring (option-only, capped at 3 turns) | **Done** (`01b4a84`), off by default | — | Prior turns are our own gated text, re-gated before reuse; past the cap the authored worked example plus mentor flag |
| Distress classifier v2 (local, no provider) | **Done** (`01b4a84`) | Safeguarding lead (C1–C9) | Recall on never-tuned sets 81% / 84% (was 80% / 75%); classifier errors now fail closed to a review concern (new C9); misses listed in review pack §7.7 |
| Human transcript review workflow | **Done** (`69eb089`, migration 0036) | Reviewers | Studio `/studio/transcripts`; blind two-reviewer review; gate misses listed first; synthetic bundles only |
| Operations console (admin role, audit review, on-call roster) | **Done** (`3a5799b`) | — | New `platform_admin` staff role: no learner, concern or curriculum access; cannot create admins or leads. Kill-switch toggles not yet written to the audit log |
| In-app notifications (learner, guardian, teacher) | **Done** | — | Refs-only allowlisted params; no safeguarding events; no SMS/email/push provider (port only); migration 0034 |
| Retention configuration, purge job, draft privacy notices | **Done** | — | All periods unset pending M-Gov; purge dry-run unless enabled; notices DRAFT pending counsel; consent records the notice version |
| Envelope encryption and crypto-shred | **Done** (`8f588d8`, migration 0035) | Owner (FD-14) | AES-256-GCM per-subject keys for concern text, homework text, learner and guardian names and email; erasure shreds the key. Production refuses to start without `TALEEM_DATA_KEK`. Left: KMS-backed KEK, key re-wrap tool, separate short-retention backup of `identity.data_key`, Terraform variable for the KEK |
| Kill-switch engage/disengage audited | **Done** (`3bd3636`) | — | Audit failure never undoes the halt |
| Identity `gradeLevel` for ECE and Year 13 | Blocked | Owner and safeguarding | Decide whether accounts for under-5s are allowed and on what consent basis |
| Urdu, Islamiat, Quran curriculum sources | Blocked | External | Machine-readable or human-transcribed official texts |
| Classifier sign-off C1–C8 | Blocked | Safeguarding lead (FD-04/FD-06) | Review pack §7 |
| KMS keys, hosting, secret store | Blocked | Owner (FD-02, FD-14) | Then add the app-side refusal of the `env` signer in production |
| Terraform validation | Blocked | Owner machine | `make infra-check` where Terraform is installed |

The §0.5 percentages were not re-scored for this section. Since §0.5, examinations, records,
placement, the all-grades structure and the second pack moved from "not started" to built; the
launch-readiness gates in §0.5 B are unchanged, because none of them depends on software.

## 1. Executive Summary

**Project Taleem (تعلیم, "education") is a global, offline-first digital school, launching first
for children in Pakistan who cannot attend a physical one.** Pakistan-specific curriculum, language,
and numeral rules are configuration of the launch market, not assumptions of the core (see
[`docs/GLOBAL_PRODUCT_SCOPE.md`](docs/GLOBAL_PRODUCT_SCOPE.md) and §20.2 for where the code does not
yet meet that rule). Not a content library and not a tutoring app: a structured school — a
curriculum, an AI teacher, progression, assessment, and a report a parent can read — delivered on the
cheapest Android phone a family already owns, in Urdu, and working when the network does not.

**The problem.** Pakistan has one of the largest out-of-school populations in the world. The
barriers are rarely the child's willingness: distance, cost, safety, gender, disability, displaced
families, and the simple absence of a school within reach. Existing digital education assumes a
reliable connection, a shared language of instruction that is usually English, and a literate adult
to supervise. Each assumption excludes the children who need it most.

**Who it serves.** Children from kindergarten through Grade 10; their guardians, who are often the
only adult in the loop and may themselves have limited literacy; and the curriculum authors,
reviewers, safeguarding staff and evaluators who make the school trustworthy. Optional mentors or
partner teachers may use the oversight tools, but no child depends on one.

**Principles that constrain every technical decision in this repository:**

- **Native-language-first, not translated.** For the launch market the interface, curriculum, and
  teaching voice are authored in Urdu and rendered right-to-left. Each further market is authored in
  its own language of instruction; no locale is the hard-coded default of the core. English is supported where the curriculum
  requires it — as a subject and as a second option — never as the assumed default.
- **Offline-first.** A lesson downloaded once must be completable with the aircraft in flight mode,
  and the resulting progress must reconcile without loss or duplication when connectivity returns.
  The offline path is the primary path, not a degraded fallback.
- **Child safety and privacy by construction.** A child has no email address, no phone number, no
  date of birth, and no recoverable credential anywhere in this system. That is enforced by the
  database schema, not by a policy document.
- **Guardian involvement is a precondition, not a feature.** No child can sign in without live,
  recorded, withdrawable guardian consent, and the withdrawal takes effect on the next request.
- **Accessibility is a release gate.** WCAG 2.2 AA, keyboard reachability, screen-reader support,
  and low-bandwidth operation are exit criteria, not a later pass.

### Current maturity — stated honestly

**Project Taleem is not a working school today. It is a substantially complete school *platform*
with almost no school *content* in it, no verified running environment, and no governance sign-off
to admit a real child.**

Specifically:

- The **engineering artefact is of release-candidate quality** (at `86efa54`, 2026-10-24): 12
  bounded contexts, backend **1155 passed / 29 PostgreSQL-gated** at 97% coverage, strict `mypy`
  clean on 213 files, migrations `0001`–`0013` reversible on PostgreSQL in CI, validated OpenAPI
  contracts, a complete offline sync engine, **690** web tests, production asymmetric
  authentication, and real guardian/child sign-in.
- The **product is not yet a school**. There are **zero published lessons**: all 139 Grade 4
  lessons exist as **unreviewed AI drafts**. There are no audio assets, no real model in the AI
  Teacher (FD-03), and no verified live deployment.
- The **governance gates are not signed**. `GO_NO_GO_DECISION.md` records **NO-GO for Pilot 1 with
  real children** until M-Gov and M-Safe close. Nothing in this repository indicates that has
  changed. **No real child data may touch this system.**

The honest summary: the hard, structural engineering is done to a high standard; the content, the
teaching intelligence, the human governance, and the live environment are not.

---

## 2. Product Vision

The finished platform is a **complete digital school**, not a subset of one. A child enrolled in
Taleem should have every element a physical school gives them, subject to what software can deliver:

| Element of a school | What Taleem provides |
| --- | --- |
| A place to attend | A student portal that opens to today's plan, on a low-end phone, online or off |
| A curriculum | Kindergarten to Grade 10, aligned to Pakistan's National Curriculum outcomes, authored originally |
| A teacher | An AI Teacher grounded in the published curriculum — never free-floating generation |
| A timetable | A daily learning plan derived from mastery, forgetting, and the curriculum graph |
| Lessons | Text, visual, and audio content with interactive activities and exercises |
| Homework and revision | Spaced review scheduled from a forgetting model, plus assigned practice |
| Assessment | Formative checks, summative assessments, auto-grading, and honest mastery estimates |
| A report card | Guardian-readable progress, knowledge growth, and intervention alerts |
| Pastoral care | Distress detection routed to a human within an SLA; safeguarding escalation |
| A registrar | Guardian-held enrolment, consent, and an auditable record of who did what |

Sequencing is set by [`ROADMAP.md`](ROADMAP.md) and [`CRITICAL_PATH.md`](CRITICAL_PATH.md), and the
governing rule there is unchanged: **governance and safety gate everything; content and audio are
the long pole; engineering is largely parallel and largely already done.**

Milestone definitions M0–M7 live in [`docs/08-delivery/45-milestone-plan.md`](docs/08-delivery/45-milestone-plan.md).
This document does not renumber them.

---

## 3. Users and Roles

Roles below are the ones the repository actually implements in its deny-by-default policy table
([`auth/pdp.py`](services/core-api/src/taleem_core/auth/pdp.py)), plus the human roles the
governance documents define but no software surface yet serves. Each is marked accordingly.

### 3.1 Student (learner) — implemented

- **Purpose.** Learn. The only role that consumes lessons and produces attempts.
- **Identity.** A `student_ref` opaque identifier. No email, no phone, no date of birth. Signs in
  with a **family code + display name + 4–6 digit PIN**, optionally bound to a device.
- **Permissions.** `operate learning.session`, `read learning.knowledge`. Nothing else.
- **Workflows.** Sign in → today's plan → lesson session (`:next`, `:teach`, `:hint`, `:explain`,
  `:answer`, `:end`) → progress, homework, reviews, achievements → offline download and sync.
- **Security boundary.** A learner token reaches **only its own** `student_ref`; every student-scoped
  route re-checks ownership (`require_owner_or`), and sync deltas carrying another child's ref are
  rejected. Verified by `test_identity_api.py` and `test_student_api.py`.

### 3.2 Guardian / parent — implemented

- **Purpose.** The responsible adult. Enrols children, gives and withdraws consent, sees progress.
- **Identity.** A `guardian_ref` plus the only contact address in the platform. Passphrase-based,
  length-led policy (NIST SP 800-63B), PBKDF2-HMAC-SHA256 at the OWASP work factor.
- **Permissions.** `read identity.self`, `manage identity.learner`, `manage identity.consent`,
  `read identity.audit`, `read guardian.self`. **Read-only** over all learning data — a guardian
  never mutates a child's learning state.
- **Workflows.** Register → enrol a learner → grant consent → share the family code → monitor via
  the Guardian Portal → withdraw consent at any time → read the family audit trail.
- **Security boundary.** Ownership is derived from the verified token subject, never from a request
  body. Another family's learner returns `404` rather than `403`, so a probe cannot confirm a ref
  names a real child elsewhere.

### 3.3 AI Teacher — implemented as a deterministic engine, not an AI

- **Purpose.** Teach, explain, hint, and plan — grounded strictly in published curriculum.
- **Current reality.** A templated, explainable decision engine
  ([`domain/ai_teacher.py`](services/core-api/src/taleem_core/contexts/learning/domain/ai_teacher.py),
  [`domain/runtime.py`](services/core-api/src/taleem_core/contexts/learning/domain/runtime.py)).
  **There is no language model in the running system.** See §8.
- **Security boundary.** Cannot emit content that is not derived from a published `LessonView`.

### 3.4 Curriculum author (`subject_author`) — implemented

- **Purpose.** Write lessons, objectives, activities, and assessment blueprints.
- **Permissions.** `read` and `author` on `curriculum.lesson`; may submit their own drafts. **May
  not review or publish** — no self-approval.
- **Workflows.** Create draft → `:validate` (automated gates) → `:submit` into review.

### 3.5 Curriculum reviewers — implemented

Five distinct reviewer roles, each owning one stage of the review workflow: `subject_expert`,
`instructional_designer`, `a11y_specialist`, `language_editor`, `safety_officer`.

- **Permissions.** `read` and `review` on `curriculum.lesson`. Not `publish`.
- **Workflows.** `:review` with `approve` or `request_changes` at their own stage only. Stage order
  and the no-self-approval rule are enforced in the domain as well as the PDP (defence in depth).

### 3.6 Curriculum architect — implemented

- **Permissions.** Adds `publish` and `rollback` on `curriculum.lesson` to the reviewer set.
- **Workflows.** Publish an approved lesson; roll back a published version.

### 3.7 Operations (`system`) — implemented

- **Purpose.** Keep the platform safe and observable during a pilot.
- **Permissions.** `operate ops.control` (kill switch), `read ops.status`, `write sync.batch`,
  `read identity.audit`.
- **Explicit non-permission.** An operator **cannot** grant consent or reset a child's PIN. Consent
  is a decision only the responsible adult may make; this is asserted by a test.

### 3.8 Mentor / teacher — partially implemented

- **Implemented.** `read learning.knowledge`, `read learning.session`, `read ops.status` in the PDP.
- **Not implemented.** No mentor GUI, no mentor identity provisioning, no assignment of a mentor to
  a learner. Workflows are specified in [`MENTOR_WORKFLOWS.md`](MENTOR_WORKFLOWS.md); no surface
  exists.

### 3.9 Administrator — not implemented

Specified in [`docs/06-portals/`](docs/06-portals/). No admin role in the PDP, no admin GUI, no
tenant or school management. School-level administration is out of scope until Pilot 3.

### 3.10 Safeguarding / governance roles — not implemented in software

DPO, safeguarding lead, and on-call reviewer are defined in [`INCIDENT_RESPONSE.md`](INCIDENT_RESPONSE.md)
and the M-Gov / M-Safe gates. They are **human roles with no software surface**: there is no
safeguarding triage queue, no distress-flag review console, and no reporting workflow implemented.
This is a governance blocker, not an oversight — see §11.

---

## 4. Complete System Architecture

Detailed records: [`ARCHITECTURE_REVIEW.md`](ARCHITECTURE_REVIEW.md),
[`docs/02-architecture/`](docs/02-architecture/), [`OFFLINE_ARCHITECTURE.md`](OFFLINE_ARCHITECTURE.md).
This section summarises and marks status only.

### 4.1 Frontend — implemented, wired to the identity API

| Element | Status | Evidence |
| --- | --- | --- |
| Next.js App Router, React, TypeScript strict | 🟢 | `apps/web`, `tsc --noEmit` clean |
| 17 routes (`/`, `/join`, `/signin`, student ×7, guardian ×4, studio) | 🟢 | `apps/web/app/**/page.tsx`, `next build` 17/17 |
| PWA — service worker, manifest, install | 🟢 | `apps/web/public/sw.js`, `manifest.webmanifest` |
| Offline: IndexedDB, download manager, sync queue, background drain | 🟢 | `apps/web/lib/offline/*`, 90 vitest tests |
| Crash recovery, reconciliation, cache versioning, LRU eviction | 🟢 | `syncCrashRecovery.test.ts`, `reconcile.test.ts`, `purge.test.ts` |
| Client-side Ed25519 package-signature verification | 🟢 | `lib/offline/signature.ts` + tests |
| RTL and Urdu-first shell | 🟢 | `app/layout.tsx` (`lang="ur" dir="rtl"`), RTL-mirrored `BottomNav` |
| Design tokens and component primitives | 🟢 | `design-system/tokens.css`, `components/student/ui.tsx` |
| **Authentication** | 🟢 | Session client over `/v1/identity` (`lib/session/*`); dev-token stubs deleted and guarded by `noDevAuth.test.ts` (commit `d8609c0`) |
| Lesson player — paced steps, authored hint ladder, `hints_used` evidence | 🟢 | `lib/student/lessonPlayer.ts`, 18 tests (commit `1db49a0`) |
| Landing page product content | 🟢 | `app/page.tsx` (commit `d8609c0`) |

### 4.2 Backend — implemented

FastAPI over a pure-stdlib domain core. The `contexts` and `platform` layers import no framework, so
the entire domain is unit-testable with no third-party installs — a property the test suite relies
on and CI enforces.

| Element | Status | Evidence |
| --- | --- | --- |
| Hexagonal architecture: domain / application / adapters per context | 🟢 | Directory shape under `contexts/*` |
| Bounded contexts: `identity`, `curriculum_studio`, `learning`, `guardian`, `sync`, `ops`, `health` | 🟢 | `contexts/` |
| Composition root wiring all contexts, one deployable | 🟢 | `main.py` |
| RFC 9457 problem+json error contract | 🟢 | `platform/errors.py` |
| Structured logging with redaction, correlation IDs | 🟢 | `platform/logging.py`, `platform/correlation.py` |
| Metrics + golden signals, Prometheus exposition | 🟢 | `platform/metrics.py`, `GET /metrics` |
| Security headers, CORS allowlist (never `*`) | 🟢 | `platform/security_headers.py`, `test_cors.py` |
| Feature flags, i18n, plugin/module registry | 🟢 | `platform/` |
| Pure-stdlib Ed25519 (tokens and offline packages) | 🟢 | `platform/ed25519.py`, `test_ed25519.py` |
| Fail-closed production configuration | 🟢 | `platform/config.py::_assert_production_safe` |

### 4.3 Database — implemented

| Element | Status | Evidence |
| --- | --- | --- |
| PostgreSQL, SQLAlchemy 2.0, schema-per-context boundary | 🟢 | `identity`, `curriculum_studio`, `learning`, `ops` schemas |
| Alembic migrations, reversible | 🟢 | `0001_initial_curriculum_studio`, `0002_learning`, `0003_ops`, `0004_identity`; round trip verified on PostgreSQL 16 |
| ORM ↔ migration parity guard | 🟢 | `tests/test_schema_parity.py` (PostgreSQL-gated) |
| Optimistic locking → retryable `409`, never `500` | 🟢 | `version_id_col` + `test_studio_conflict.py`, `test_session_state_conflict.py` |
| Append-only tables (consent, audit) enforced by port shape | 🟢 | `identity/application/ports.py` has no update or delete |
| In-memory SQLite for local/dev; PostgreSQL required in production | 🟢 | `main.py`, `_assert_production_safe` |
| Backup / restore / point-in-time recovery | 🔴 | [`docs/02-architecture/56-bcdr-plan.md`](docs/02-architecture/56-bcdr-plan.md) is a plan; nothing operational exists |

### 4.4 Architecture principles — status

| Principle | Status | Note |
| --- | --- | --- |
| Domain-driven design with real bounded contexts | 🟢 | Contexts share no ORM base; cross-context reads go through explicit read models |
| Hexagonal / ports-and-adapters | 🟢 | Domain has zero framework imports |
| Deny-by-default authorization | 🟢 | `pdp.authorize` returns deny for anything not explicitly allowed |
| Fail-closed safety controls | 🟢 | Kill switch reads fail closed; config refuses insecure production boot |
| Auditability | 🟡 | Identity audit trail complete; **learning-side and safeguarding audit trails are not** |
| Governance gates in code | 🟡 | Curriculum 9-gate review and consent gate enforced; M-Gov/M-Safe are human gates with no software representation |

---

## 5. Student Experience

### 5.1 Student onboarding

| Feature | Status | Evidence / gap |
| --- | --- | --- |
| Account creation by a guardian | 🟢 | `POST /v1/identity/learners` |
| Guardian association (mandatory, no orphan learners) | 🟢 | Foreign key + `ON DELETE CASCADE`, `identity.learner_account` |
| Consent required before first sign-in | 🟢 | `sign_in_learner` consent gate; `test_a_learner_without_consent_cannot_sign_in` |
| Child-safe sign-in (family code + name + PIN) | 🟢 | `POST /v1/identity/learners:signin` |
| Device binding | 🟢 | `known_devices`, bounded to 5, most recent first |
| Grade / age placement at enrolment | 🟢 | `grade_band`, `grade_level` (KG–12) |
| Student profile screen | 🟡 | `/student/profile` exists but reads the dev-stub learner, not the identity API |
| **Onboarding UI (join, consent, sign-in screens)** | 🔴 | No `/join`, `/consent`, or `/signin` route exists. The API is complete; the journey has no interface |
| Diagnostic placement assessment | 🟡 | Built (`5524063`); see §20. Previously: Not implemented. Grade is declared by the guardian, not measured |

### 5.2 Student dashboard

| Feature | Status | Evidence |
| --- | --- | --- |
| Today's plan | 🟢 | `GET /v1/learning/students/{ref}/today`, `/student/today` |
| Continue learning / resume session | 🟢 | Session lifecycle endpoints; `/student/session` |
| Progress overview | 🟢 | `GET .../progress`, `/student/progress` |
| Achievements | 🟢 | `GET .../achievements` |
| Streaks | 🟢 | Derived in `student_queries`, surfaced to guardian and student |
| Learning history | 🟢 | `GET .../history` |
| Homework | 🟢 | `GET .../homework`, `/student/homework` |
| Spaced review queue | 🟢 | `GET .../reviews`, driven by `HalfLifeForgettingModel` |
| Timetable | 🟢 | `GET .../timetable` |
| Notifications with read state | 🟢 | `GET .../notifications`, `POST .../notifications/{id}:read` |
| Recommendations | 🟢 | `GET .../recommendations` |
| Offline status indicator | 🟢 | `OfflineBadge`, `SyncStatusBadge` |
| Subject browsing | 🟢 | `/student/subjects` |

Every one of these read models is implemented and tested **against synthetic data**. None has ever
rendered a real published lesson, because none exists (§6.3).

### 5.3 Learning journey and progression

| Feature | Status | Evidence |
| --- | --- | --- |
| Curriculum graph (objectives, prerequisites) | 🟢 | `domain/decision.py::CurriculumGraph`, built from published curriculum |
| Adaptive next-step selection | 🟢 | `DecisionConfig` + decision graph; `POST /sessions/{id}:next` |
| Mastery estimation (Bayesian Knowledge Tracing) | 🟢 | `domain/estimator.py::BKTEstimator`, `test_learning_domain.py` |
| Forgetting / decay model | 🟢 | `domain/forgetting.py::HalfLifeForgettingModel` |
| Misconception detection | 🟢 | `domain/scorer.py`, counter `taleem_misconceptions_detected_total` |
| Recommendations | 🟢 | `application/analytics.py` |
| Learning-path visualisation for the learner | 🔴 | Data exists; no UI presents a path |

### 5.4 Lesson experience

| Feature | Status | Evidence / gap |
| --- | --- | --- |
| Lesson session lifecycle | 🟢 | `create`, `:next`, `:teach`, `:hint`, `:explain`, `:answer`, `:end` |
| Text content delivery | 🟢 | `LessonView` read model |
| Explanation styles adapted to attempts and mastery | 🟢 | `ai_teacher.explain` style resolution |
| Hints with escalation after repeated failure | 🟢 | `consecutive_failures >= 3` escalates |
| Answer scoring and feedback | 🟢 | `domain/scorer.py` |
| **Visual content (images, diagrams)** | 🔴 | No media pipeline, no uploads, no CDN. `docs/02-architecture/34-media-architecture.md` is a design |
| **Interactive activities** | 🔴 | Assessment blueprints model item types; no interactive activity runtime exists in the web app |
| **Audio narration** | 🔴 | Zero audio assets in the repository; no TTS integration |
| **Lesson player UI** | 🟡 | `/student/session` drives the session API but renders text only |

### 5.5 Progress and analytics

| Feature | Status | Evidence |
| --- | --- | --- |
| Objective completion tracking | 🟢 | `learning` schema, durable |
| Mastery per objective with confidence | 🟢 | `domain/knowledge.py::StudentKnowledge` |
| Knowledge growth over time | 🟢 | `application/analytics.py`, surfaced in the Guardian Portal |
| Durable assessment evidence, idempotent under replay | 🟢 | `sync_consumer.py`, `test_sync_evidence.py` |
| Learning analytics events (outbox) | 🟢 | `LearningOutboxRow`; no consumer/warehouse yet |

---

## 6. Curriculum System

### 6.1 Curriculum architecture — implemented

Entities in [`contexts/curriculum_studio/domain/`](services/core-api/src/taleem_core/contexts/curriculum_studio/domain/):

- **Hierarchy** — subject → grade → unit → lesson → objective (`hierarchy.py`).
- **Lesson** — content blocks, objectives, metadata, versioning (`lesson.py`, `content.py`).
- **Assessment blueprint** — item types, coverage per objective (`assessment.py`).
- **AI teaching metadata** — what the teaching engine may say about this lesson (`ai_teaching.py`).
- **Provenance** — derivation, source, licence, aligned SLO codes (`provenance.py`).
- **Quality** — 9 named gates (`quality.py`).
- **Workflow** — 10 states, 6 actions, stage-ordered review (`workflow.py`).
- **Versioning** — immutable published versions with rollback (`versioning.py`).

Reference: [`CURRICULUM_FRAMEWORK.md`](CURRICULUM_FRAMEWORK.md),
[`docs/05-education/21-curriculum-engine.md`](docs/05-education/21-curriculum-engine.md).

### 6.2 Curriculum Studio platform — implemented

See §7 for the full breakdown. Ten endpoints under `/v1/studio`, covering authoring, validation,
submission, five-stage review, publication, version listing, and rollback.

### 6.3 Curriculum content — this is the critical gap

**The platform can hold a curriculum. There is no curriculum in it.**

| Item | Status | Reality |
| --- | --- | --- |
| Grade 4 subject design documents | 🟢 | 6 markdown documents in [`curriculum/grade-4/`](curriculum/grade-4/) plus [`GRADE4_MATH_CURRICULUM.md`](GRADE4_MATH_CURRICULUM.md) — **design artefacts, not authored lessons** |
| One end-to-end lesson expressed as code | 🟢 | `vertical_slice/fractions_lesson.py` — a fixture proving the pipeline, seeded only in tests |
| **Lessons authored, reviewed, and published in a database** | 🔴 | **Zero.** No environment contains a published lesson |
| Lesson audio | 🔴 | **Zero audio files exist in this repository** |
| Grades other than 4 | 🔴 | Not started |
| Review materials for the 139 Grade 4 AI drafts | 🟡 | Ready for reviewers, **0 reviewed**. [`curriculum/grade-4/review/`](curriculum/grade-4/review/): a tracker generated by `curriculum_review_tracker.py` (`--check` and a test keep it in sync with the drafts), a review plan, and per-stage checklists with a provenance check. Counts from the tracker: 139 objectives, all `ai-draft-unreviewed`; 361 open flags (MATH 82, URD 46, ENG 46, SCI 44, SOC 52, ISL 48, ETH 43); 16 lessons need a scholar, 8 need the safeguarding reviewer. Recommended first subject: Mathematics. Studio review cannot start until diagrams and offline packages exist (`:submit` is blocked on all 139) |
| Ingestion / authoring pipeline from the design documents | 🔴 | [`curriculum-research/04_CURRICULUM_INGESTION_PIPELINE.md`](curriculum-research/04_CURRICULUM_INGESTION_PIPELINE.md) specifies it; no implementation |

### 6.4 Licensing, copyright, and provenance — decided, enforced in code

The rule, from [`curriculum-research/02_MASTER_CURRICULUM_MATRIX.md`](curriculum-research/02_MASTER_CURRICULUM_MATRIX.md)
and enforced by `domain/provenance.py`:

- **Default derivation is `authored-original`.** Content is written for Taleem and aligned to the
  *kind* of outcome the National Curriculum Progression Grid describes.
- **Verbatim government SLO text is copyright-reserved and must not be reproduced.** Authoritative
  SLO population happens only under an NCC/MoFEPT memorandum of understanding.
- **Ingestion is permitted only for open-licensed material or material covered by that MoU**
  (`Derivation.INGESTED` with a `permission_ref`).
- **Prohibited sources are refused by the validator**, not by convention: textbook scans and named
  unofficial repositories are blocked by `PROHIBITED_SOURCE_MARKERS`.

This document makes no recommendation to copy protected educational content, and the platform is
built to refuse it.

**Outstanding:** the NCC/MoFEPT MoU does not exist. Until it does, Taleem's curriculum is
original-authored-and-aligned only, which is workable but slower.

---

## 7. Curriculum Authoring Studio

| Capability | Status | Evidence |
| --- | --- | --- |
| Browse curriculum hierarchy | 🟢 | `GET /v1/studio/hierarchy` |
| Create and edit lesson drafts | 🟢 | `POST /v1/studio/lessons`, `GET /v1/studio/lessons/{id}` |
| Learning objective authoring | 🟢 | `domain/hierarchy.py`, part of the lesson aggregate |
| Activity and content-block authoring | 🟢 | `domain/content.py` |
| Assessment blueprint authoring | 🟢 | `domain/assessment.py` |
| Automated validation before submission | 🟢 | `POST .../{id}:validate` — 4 automated gates (alignment, accessibility, readability, performance) |
| Submit into review | 🟢 | `POST .../{id}:submit` |
| Five-stage human review with no self-approval | 🟢 | `POST .../{id}:review`; enforced in both PDP and domain |
| Nine quality gates, all green required to publish | 🟢 | `quality.py::all_gates_green` |
| Publish | 🟢 | `POST .../{id}:publish` (curriculum architect only) |
| Version history | 🟢 | `GET .../{id}/versions` |
| Rollback to a previous version | 🟢 | `POST .../{id}:rollback` |
| Provenance and licence gate | 🟢 | `provenance.py::check_provenance` |
| Optimistic-lock conflict handling | 🟢 | `409` with retry semantics, `test_studio_conflict.py` |
| Audit history of transitions | 🟢 | `TransitionRecord` per workflow move |
| **Studio web UI** | 🟡 | `/studio` exists as a console shell (`StudioConsole.tsx`); it is not a full authoring environment |
| **Content preview as a learner would see it** | 🔴 | Not implemented |
| **Media upload (images, audio) into a lesson** | 🔴 | Zero `UploadFile` occurrences in the backend; the capability does not exist |
| **Bulk import from the markdown design documents** | 🔴 | Not implemented |

---

## 8. AI Teacher

### 8.1 Current state (reconciled 2026-11-17)

**No language model teaches any child today.** No provider is configured in any environment
(FD-03 open), so every learner gets the deterministic, curriculum-grounded teacher. This must not
be overstated in any investor, partner, or user-facing material.

What runs for learners:

- A **templated teaching runtime** (`domain/runtime.py`) and an **explainable decision layer**
  (`domain/ai_teacher.py`): four explanation styles, graduated authored hints, misconception
  remediation, confidence annotation, escalation after three consecutive failures.
- **Ask the teacher** (`domain/lesson_qa.py`): tap questions and, where enabled, typed questions,
  answered by quoting the published lesson verbatim (in-house retrieval, not a model). It never
  quotes item prompts, hints or answer keys, and says "not in this lesson" rather than invent.
- A **curriculum grounding boundary**: everything the teacher says comes from a published
  `LessonView`. An objective with no published lesson returns `404`.
- Endpoints: `POST /v1/learning/sessions/{id}:teach`, `:hint`, `:explain`, `:ask`;
  `GET /v1/learning/students/{ref}/ai-teacher/plan` and `/capabilities`.

What is built but switched off:

- The **generative tier** (`application/ai_teacher_service.py`): rephrases published lesson text
  only, behind the `ai_teacher.generative_rephrase` flag, the kill switch, live `ai_teaching`
  consent, a per-learner quota and cost ledger, and the semantic safety gate
  (`domain/ai_teacher_gate.py`, red-team golden set).
- The **Claude adapter** (`ports/llm_anthropic.py`): refuses to construct without every FD-03
  approval setting.
- **Typed questions** to ask the teacher: off unless `ai_teacher.ask_free_text` is on. They pass
  the homework disclosure screen first; a match raises a safeguarding concern with the question as
  immutable evidence and serves a fixed holding message whose wording awaits clinician review.

Design references: [`AI_TEACHER_ARCHITECTURE.md`](AI_TEACHER_ARCHITECTURE.md),
[`AI_TEACHER_INTERACTION_MODEL.md`](AI_TEACHER_INTERACTION_MODEL.md),
[`AI_TEACHER_SAFETY_MODEL.md`](AI_TEACHER_SAFETY_MODEL.md),
[`AI_TEACHER_EVALUATION.md`](AI_TEACHER_EVALUATION.md),
[`AI_TEACHER_OFFLINE.md`](AI_TEACHER_OFFLINE.md),
[`docs/05-education/24-ai-teacher-specification.md`](docs/05-education/24-ai-teacher-specification.md).

### 8.2 Future scope

| Capability | Status |
| --- | --- |
| Curriculum-grounded generation (retrieval limited to published lessons) | 🔴 |
| Lesson-aware tutoring turns | 🟡 (templated today) |
| Struggle recovery without a human | 🟢 (deterministic): repeated failure steps back to the shakiest prerequisite or re-teaches; never a mentor hand-off (`step_back`, `test_struggle_recovery.py`) |
| Student-context-aware explanation (mastery, errors, grade band) | 🟢 (deterministic) |
| Adaptive re-explanation in a different style | 🟢 (deterministic, fixed template set) |
| Free-form learner questions | 🟡 (answered from the lesson by retrieval; typed questions flag-gated pending M-Safe) |
| Assessment assistance and worked solutions | 🔴 |
| Learning recommendations | 🟢 (analytics-driven, not generated) |

### 8.3 Safety requirements — specified, mostly unimplemented

| Requirement | Status | Note |
| --- | --- | --- |
| Curriculum grounding boundary | 🟢 | Enforced structurally today |
| No unsafe advice / age-appropriate output | 🟡 | Trivially true for fixed templates; **unproven for any generative path** |
| Hallucination controls | 🟡 | Generative output: semantic safety gate + red-team golden set, stub-evaluated only. Ask the teacher: verbatim quotes, checked against authored text before serving |
| Distress detection and escalation to a human | 🟡 | Starter disclosure phrase list (Urdu + English) screens homework and typed questions, raising a concern into the lead-only triage queue. Phrase list, holding message and staffing await M-Safe / FD-06; no trained classifier |
| Transcript retention and review | 🔴 | Not implemented |
| Guardian visibility of AI activity | 🟡 | Guardian Portal exposes `ai_teacher_activity` derived from the deterministic engine |
| Per-feature guardian consent for AI teaching | 🟢 | `ConsentScope.AI_TEACHING` is separable and withdrawable |
| Auditability of AI turns | 🟡 | One structured, text-free safety event per generative decision; ask-the-teacher outcome counters. No per-turn store (by design, no child text kept) |
| Kill switch halts child-facing AI traffic | 🟢 | `/v1/learning/sessions` is child-facing |

### 8.4 AI architecture — the intended shape

- **AI gateway.** All model traffic goes through the `LLMProvider` port. No product code calls a
  vendor SDK directly, so a provider or residency change is a composition-root edit.
- **Model independence.** Tiering is a routing policy on the port, not scattered call sites.
- **Prompt and data boundary.** Prompts carry curriculum grounding and pseudonymous learner context
  — never a child's name, address, or contact detail, none of which the platform stores.
- **Retrieval grounding.** Constrained to currently-published `LessonView` objects, which is already
  the boundary the deterministic engine respects.

**Explicit constraints honoured in this repository:** no paid AI provider is connected, no paid
account exists, no API key is configured, and no charge has been incurred. Provider selection is
blocked on **FD-03** (LLM inference residency and zero-retention) in
[`FOUNDER_DECISIONS.md`](FOUNDER_DECISIONS.md) — a founder and legal decision, not an engineering one.

---

## 9. Guardian Portal

### 9.1 Guardian dashboard

| Feature | Status | Evidence |
| --- | --- | --- |
| Multiple children under one guardian | 🟢 | `GET /v1/guardian/dashboard`, up to 12 learners |
| Per-child learning progress | 🟢 | `GET /v1/guardian/children/{ref}` |
| Attendance | 🟢 | Derived in `guardian_service.py` |
| Learning timeline | 🟢 | Same |
| Weekly summaries | 🟢 | Same |
| Knowledge growth | 🟢 | From `LearningAnalytics` |
| Assessment history | 🟢 | From student read models |
| AI Teacher activity | 🟢 | From the deterministic engine |
| Recommendations | 🟢 | From `LearningAnalytics` |
| Intervention notifications | 🟢 | Derived; **display only — no delivery channel** |
| Offline synchronisation status | 🟢 | Surfaced per child |
| Streaks and achievements | 🟢 | Derived |
| Guardian web UI | 🟡 | `/guardian` and `/guardian/children/[studentRef]` exist, wired to the dev-token stub |

Reference: [`GUARDIAN_EXPERIENCE.md`](GUARDIAN_EXPERIENCE.md),
[`GUARDIAN_PORTAL_REPORT.md`](GUARDIAN_PORTAL_REPORT.md).

### 9.2 Guardian controls

| Control | Status | Evidence |
| --- | --- | --- |
| Enrol a child | 🟢 | `POST /v1/identity/learners` |
| Reset a child's PIN / unlock a locked child | 🟢 | `POST /v1/identity/learners/{ref}/pin:reset` |
| Grant consent, per scope | 🟢 | `POST /v1/identity/consents` |
| Withdraw consent, wholly or per scope | 🟢 | `POST /v1/identity/consents:withdraw` |
| Read the consent history | 🟢 | `GET /v1/identity/consents/{ref}` |
| Read the family audit trail | 🟢 | `GET /v1/identity/audit` |
| **Guardian consent and control UI** | 🔴 | The API is complete; no screen exists |
| Notification preferences | 🔴 | Not implemented |
| Data export / deletion request | 🔴 | Not implemented (§18) |

**Deliberate non-capability.** A guardian is **read-only over learning data**. They cannot alter a
child's mastery, answers, or history. This is an integrity property, not a missing feature.

---

## 10. Authentication & Identity

### 10.1 Current implementation

| Element | Status | Evidence |
| --- | --- | --- |
| EdDSA / Ed25519 asymmetric token signing | 🟢 | `auth/keys.py`, `auth/jwt_verifier.py` |
| Kid-addressed rotating key set, overlap rotation (no flag day) | 🟢 | `KeySet.by_kid`, `with_key` |
| JWKS discovery endpoint | 🟢 | `GET /.well-known/jwks.json` |
| Issuer / audience binding, enforced in production | 🟢 | `auth/setup.py` |
| Production is asymmetric-only (HS256 refused) | 🟢 | `test_auth_asymmetric.py` |
| Alg-confusion and `none`-alg defence | 🟢 | `TokenVerifier.verify` rejects disallowed algorithms |
| Deny-by-default PDP | 🟢 | `auth/pdp.py` |
| IDOR guards on every learner-scoped route | 🟢 | `require_owner_or`, `_require_own_learner` |
| **Guardian account lifecycle** | 🟢 | `identity` context (commit `23747f9`) |
| **Verifiable guardian consent** | 🟢 | Same |
| **Child-safe sign-in journey** | 🟢 | Same |
| **Token issuance** | 🟢 | `identity/application/tokens.py` — the only place that mints a token |
| Durable per-account lockout | 🟢 | 5 wrong PINs, 10 wrong passphrases |
| Per-client rate limiting on public routes | 🟡 | `adapters/rate_limit.py` — **process-local by design and documented as such**; a shared-cache implementation is required for multi-instance deployment |
| Session management (refresh, revocation) | 🟢 | Rotating, device-bound, single-use refresh tokens with replay-revokes-family; consent withdrawal and PIN reset revoke live sessions (alembic `0005`, commit `d8609c0`) |

### 10.2 Development authentication

HS256 with a well-known dev secret, available only outside production. `platform/config.py` refuses
to start a production instance without a real Ed25519 seed, a real PostgreSQL URL, a non-default
offline signing seed, and a KDF work factor at or above the OWASP minimum.

The frontend dev-token stubs were removed in commit `d8609c0`; a regression test fails the build if
either name reappears.

### 10.3 Production authentication — what remains

| Item | Status |
| --- | --- |
| Rewire the web app from dev tokens to the identity API | 🟢 `d8609c0` |
| Sign-in, join, and consent screens | 🟢 `d8609c0` |
| KMS/HSM-held signing keys (**FD-14**) | ⚫ Blocked on a founder/security decision |
| Refresh tokens and explicit revocation | 🟢 `d8609c0` |
| Distributed rate limiting behind a shared cache | 🔴 |
| Guardian email verification | 🔴 |
| Account recovery for a guardian who forgets their passphrase | 🔴 |
| Mentor and administrator identity provisioning | 🔴 |

---

## 11. Child Safety & Consent

**This section governs whether the system may be used by a real child. Today the answer is no.**

### 11.1 What is implemented

| Control | Status | Evidence |
| --- | --- | --- |
| A child has no email, phone, date of birth, or address | 🟢 | `identity.learner_account` has no such column; migration `0004_identity` |
| No child sign-in without live guardian consent | 🟢 | `sign_in_learner` gate; fails closed |
| Consent is append-only evidence with policy version and capture method | 🟢 | `identity.consent_record`; ports expose no update or delete |
| Consent scopes are separable and independently withdrawable | 🟢 | `learning_data`, `ai_teaching`, `voice_audio`, `progress_sharing` |
| Withdrawal takes effect on the next request | 🟢 | Derived state read per sign-in, not cached in a claim |
| Superseded policy version invalidates consent for the sign-in gate | 🟢 | `ConsentState.is_current` |
| Guardian IP and user agent hashed, never stored raw | 🟢 | `identity_api._hash_context` |
| Append-only identity audit trail, guardian-readable | 🟢 | `identity.audit_event` |
| Operators cannot consent on a guardian's behalf | 🟢 | Asserted by test |
| Kill switch halts child sign-in but not guardian consent withdrawal | 🟢 | `platform/kill_switch.py` |
| Data minimisation in tokens (refs and role only) | 🟢 | `tokens.py` |

### 11.2 What is not implemented — production blockers

| Requirement | Status | Owner |
| --- | --- | --- |
| **M-Gov**: DPIA signed, consent model approved, mandatory-reporting policy, external safety review, data residency decided | ⚫ | DPO / legal / founder |
| **M-Safe**: distress→human within SLA proven in a drill, reporting workflow tested, on-call staffed | ⚫ | Safeguarding lead |
| Distress detection in learner input | 🔴 | Engineering, after M-Gov |
| Safeguarding triage queue and reviewer console | 🟡 Built, not approved (`e73a446`) — needs M-Safe drill, FD-06 SLA, staffed rota | Engineering → Safeguarding lead |
| Abuse reporting route for a child or guardian | 🟡 Built, not approved (`e73a446`): "Tell a grown-up" for children, concern page for guardians; never contacts anyone automatically (FD-04) | Engineering → Safeguarding lead |
| Age verification beyond guardian declaration | 🔴 | Product / legal |
| Data retention schedule and automated purge | 🟡 Purge mechanism and dry-run built (`59ff51c`); every period unset pending M-Gov | Legal |
| Subject access, export, and erasure workflows | 🟡 Built and tested across every schema (`59ff51c`, `f6105b7`); retained set pending M-Gov | Legal |
| Independent child-safety review of the AI path | ⚫ | External reviewer |

**Standing position:** [`GO_NO_GO_DECISION.md`](GO_NO_GO_DECISION.md) records **NO-GO for Pilot 1
with real children** until M-Gov and M-Safe close. [`FINAL_READINESS_REPORT.md`](FINAL_READINESS_REPORT.md)
records **NOT READY** for the Pilot 0 dry run. Nothing in the repository shows either has changed.
See also [`docs/03-security-privacy/`](docs/03-security-privacy/) and
[`INCIDENT_RESPONSE.md`](INCIDENT_RESPONSE.md).

Phrase list and child holding messages, for qualified sign-off (not approved): [`docs/safeguarding/SAFEGUARDING_REVIEW_PACK.md`](docs/safeguarding/SAFEGUARDING_REVIEW_PACK.md).

---

## 12. Offline-First Learning

Specifications: [`OFFLINE_ARCHITECTURE.md`](OFFLINE_ARCHITECTURE.md),
[`OFFLINE_STORAGE_SPEC.md`](OFFLINE_STORAGE_SPEC.md), [`OFFLINE_SYNC_SPEC.md`](OFFLINE_SYNC_SPEC.md),
[`OFFLINE_SECURITY_REVIEW.md`](OFFLINE_SECURITY_REVIEW.md), [`OFFLINE_TEST_PLAN.md`](OFFLINE_TEST_PLAN.md).

| Capability | Status | Evidence |
| --- | --- | --- |
| Service worker, app shell caching, install as a PWA | 🟢 | `apps/web/public/sw.js`, `manifest.webmanifest` |
| Content-hashed offline lesson packages | 🟢 | `GET /v1/offline/packages`, `packages/{lesson_id}` |
| Ed25519 package signing (server) and verification (client) | 🟢 | `package_signer.py`, `lib/offline/signature.ts`, `GET /v1/offline/signing-keys` |
| IndexedDB storage with LRU eviction and purge | 🟢 | `lib/offline/idb.ts`, `purge.ts` |
| Download manager | 🟢 | `lib/offline/packages.ts` |
| Outbound sync queue with background drain | 🟢 | `lib/offline/syncQueue.ts`, `backgroundSync.ts` |
| Durable, idempotent server-side sync | 🟢 | `POST /v1/sync/batch`, `sync_consumer.py`, evidence table |
| Conflict policy per delta type | 🟢 | `contexts/sync/domain.py` (monotonic max, idempotent set, server-order-wins) |
| Crash recovery mid-sync | 🟢 | `syncCrashRecovery.test.ts` |
| Reconciliation after divergence | 🟢 | `reconcile.test.ts` |
| Cache versioning across releases | 🟢 | `cacheVersion.ts` |
| Connectivity detection and freshness display | 🟢 | `connectivity.ts`, `SyncStatusBadge` |
| Chaos / fault-injection harness | 🟢 | `lib/offline/chaos.ts`, `chaos.test.ts` |
| Diagnostics | 🟢 | `lib/offline/diagnostics.ts` |
| **Per-route service-worker precaching** | 🔴 | Root shell only |
| **Offline audio packaging** | 🔴 | No audio exists to package |
| **On-device validation on real low-end Android** | 🔴 | Never performed; last device notes are [`DEVICE_PREPARATION.md`](DEVICE_PREPARATION.md) |
| **Low-bandwidth measurement (2G/3G budgets)** | 🔴 | Budgets specified in [`docs/01-product/04-non-functional-requirements.md`](docs/01-product/04-non-functional-requirements.md); never measured |

Offline is the most thoroughly *unit-tested* subsystem in the project (90 frontend tests) and the
least *field-tested*.

---

## 13. Accessibility & Localization

Requirements: [`docs/04-design/16-accessibility-standards.md`](docs/04-design/16-accessibility-standards.md).

| Requirement | Status | Evidence / gap |
| --- | --- | --- |
| WCAG 2.2 AA as a release gate | 🟡 | Specified and partly built into components; **never audited** |
| RTL layout by default | 🟢 | `<html lang="ur" dir="rtl">`; RTL-mirrored navigation |
| Urdu-first interface copy | 🟢 | Urdu strings throughout the student shell; `platform/i18n.py` server-side |
| English support | 🟡 | Locale field exists end to end; no English UI translation set |
| Semantic landmarks, `aria-current`, `aria-live`, `aria-label` | 🟢 | `BottomNav`, `OfflineBadge`, `AppShell`, `ui.tsx` |
| Read-aloud affordance | 🟡 | `ReadAloud` component exists as an interface with **no audio behind it** |
| Keyboard navigation | 🟡 | Native controls used throughout; **no keyboard traversal test** |
| Screen-reader validation (TalkBack, NVDA) | 🔴 | Never performed |
| Automated accessibility testing in CI (axe or equivalent) | 🔴 | Not present |
| Responsive design for small, low-DPI screens | 🟡 | Token-based spacing and thumb-reachable navigation; unmeasured on real devices |
| Colour contrast verification | 🔴 | Tokens defined in `design-system/tokens.css`; contrast never measured |
| Low-bandwidth accessibility | 🟡 | Offline architecture serves this; unmeasured |

**Accepted gap.** The components were built to accessibility guidance, but *built to* is not
*verified as*. No assistive-technology session and no automated audit has been run. The audit is
scheduled after the screens land (WS11 in [`ROADMAP.md`](ROADMAP.md)).

---

## 14. Audio & Voice Learning

The product is designed audio-first — for children with limited literacy, audio is not an
enhancement, it is the interface. Design: [`AUDIO_SCRIPT_GUIDE.md`](AUDIO_SCRIPT_GUIDE.md),
[`CONTENT_PRODUCTION_PIPELINE.md`](CONTENT_PRODUCTION_PIPELINE.md),
[`docs/02-architecture/34-media-architecture.md`](docs/02-architecture/34-media-architecture.md).

| Capability | Status | Reality |
| --- | --- | --- |
| Audio script standards and QA checklist | 🟢 | Documented |
| **Any audio asset at all** | 🔴 | **Zero `.mp3`, `.wav`, `.m4a`, or `.ogg` files exist in this repository** |
| Lesson narration | 🔴 | Not started |
| Accessibility read-aloud with real speech | 🔴 | `ReadAloud` is a button with no engine behind it |
| Text-to-speech for Urdu | 🔴 | Not integrated. A platform speech engine is the zero-asset-cost path |
| Voice interaction (learner speaks) | 🔴 | Not started; requires `ConsentScope.VOICE_AUDIO` and an M-Gov decision |
| Offline audio packaging | 🔴 | Package format supports it; nothing to package |
| Media upload and storage pipeline | 🔴 | No `UploadFile` handling exists in the backend |

**Note on consent.** The consent vocabulary already carries `voice_audio` as a separable scope, so
audio can be shipped without forcing guardians into an all-or-nothing choice.

---

## 15. Assessments & Learning Analytics

References: [`docs/05-education/23-assessment-engine.md`](docs/05-education/23-assessment-engine.md),
[`docs/05-education/58-mastery-and-assessment-validity.md`](docs/05-education/58-mastery-and-assessment-validity.md).

| Capability | Status | Evidence |
| --- | --- | --- |
| Assessment blueprint per lesson | 🟢 | `domain/assessment.py` |
| Attempt submission and scoring | 🟢 | `POST /sessions/{id}:answer`, `domain/scorer.py` |
| Durable assessment evidence, idempotent under offline replay | 🟢 | `sync_consumer.py`, `test_sync_evidence.py` |
| Bayesian mastery estimation with confidence | 🟢 | `BKTEstimator` |
| Forgetting-curve-driven spaced review | 🟢 | `HalfLifeForgettingModel`, `GET .../reviews` |
| Misconception detection | 🟢 | `domain/scorer.py` |
| Progress and knowledge-growth analytics | 🟢 | `application/analytics.py` |
| Weekly summaries | 🟢 | Guardian Portal |
| Assessment history | 🟢 | `GET .../assessments` |
| **Summative examinations** | 🔴 | Formative loop only |
| **Auto-graded free-text or constructed response** | 🔴 | Not implemented |
| **Human grading workflow** | 🔴 | M6 scope |
| **Report card generation** | 🔴 | `docs/06-portals/29-reporting-system.md` specifies it; not implemented |
| **Grade promotion** | 🔴 | M6 scope |
| **Analytics warehouse / event consumer** | 🔴 | Outbox rows are written; nothing consumes them |
| **Psychometric validity work** | 🔴 | Specified in doc 58; not started |

---

## 16. Notifications & Interventions

| Capability | Status | Evidence / gap |
| --- | --- | --- |
| In-app learner notifications with read state | 🟢 | `GET .../notifications`, `POST .../notifications/{id}:read` |
| Intervention detection (a child falling behind) | 🟢 | Derived in `guardian_service.py` |
| Guardian-visible intervention alerts | 🟢 | Guardian Portal `intervention_notifications` |
| **Delivery channels (push, SMS, email)** | 🔴 | None. Notifications are visible only when the user opens the app |
| **Learning reminders / scheduling** | 🔴 | Not implemented |
| **Notification preferences** | 🔴 | Not implemented |
| **Guardian escalation when a child is inactive** | 🔴 | Detected, never delivered |

For families sharing one phone with intermittent data, in-app-only delivery is a genuine product
gap, not merely a missing integration. SMS is the realistic channel and requires a cost decision.

---

## 17. Security

Evidence base: [`OFFLINE_SECURITY_REVIEW.md`](OFFLINE_SECURITY_REVIEW.md),
[`VERIFICATION_BLOCKER_1_AUTH.md`](VERIFICATION_BLOCKER_1_AUTH.md),
`tests/test_attack_hardening.py`, `tests/test_auth.py`, `tests/test_auth_asymmetric.py`,
`tests/test_security_headers.py`, `tests/test_cors.py`.

| Control | Status | Evidence |
| --- | --- | --- |
| Asymmetric token signing with rotating JWKS | 🟢 | §10.1 |
| Deny-by-default authorization (PDP) | 🟢 | `auth/pdp.py` |
| IDOR protection on every learner-scoped route | 🟢 | `require_owner_or`, ownership re-derivation |
| Privilege-escalation resistance (role from token, never body) | 🟢 | `test_identity_api.py`, `test_guardian_api.py` |
| Token validation: alg confusion, `none`, expiry, `nbf`, `iss`, `aud` | 🟢 | `jwt_verifier.py` + tests |
| Request validation and payload bounds | 🟢 | Pydantic models with explicit `max_length` |
| Security headers | 🟢 | `platform/security_headers.py` |
| CORS: exact-origin allowlist, never `*` | 🟢 | `main.py`, `test_cors.py` |
| Uniform, non-enumerating error responses | 🟢 | `forbidden()`, uniform sign-in failure |
| Credential storage: PBKDF2-HMAC-SHA256, per-secret salt, constant-time compare | 🟢 | `identity/domain/credentials.py` |
| Production floor on the KDF work factor | 🟢 | `_assert_production_safe` |
| Durable account lockout | 🟢 | §10.1 |
| Fail-closed configuration | 🟢 | `platform/config.py` |
| Identity audit logging | 🟢 | `identity.audit_event` |
| Monitoring and golden signals | 🟢 | `GET /metrics`, `GET /v1/ops/status` |
| Rate limiting | 🟡 | Process-local; needs a shared store for multi-instance |
| Secret management | 🟡 | Environment variables only; **no KMS/HSM (FD-14)** |
| **External penetration test** | 🔴 | Never performed |
| **Dependency and container vulnerability scanning in CI** | 🔴 | Not present |
| **Learning-side and safeguarding audit trails** | 🔴 | Only identity is audited |

---

## 18. Privacy

| Requirement | Status | Evidence / gap |
| --- | --- | --- |
| Data minimisation for children | 🟢 | No child email, phone, date of birth, or address anywhere in the schema |
| Pseudonymous identifiers throughout | 🟢 | `student_ref`, `guardian_ref` opaque and unguessable |
| No PII in tokens | 🟢 | `tokens.py` — refs and role only |
| No PII in the audit trail | 🟢 | Refs and hashed context only |
| Guardian contact data limited to one email | 🟢 | `identity.guardian_account` |
| Consent recorded with policy version and evidence | 🟢 | §11.1 |
| Log redaction | 🟢 | `platform/logging.py` |
| **DPIA** | ⚫ | M-Gov; not signed |
| **Data retention schedule and automated purge** | 🔴 | Not implemented |
| **Subject access / export** | 🔴 | Not implemented |
| **Erasure ("delete my child's data")** | 🔴 | Not implemented. `ON DELETE CASCADE` exists at the identity layer, but learning data is in a separate schema and is not cascaded |
| **Data residency determination (FD-01 / FD-02)** | ⚫ | Founder and legal decision |
| **Privacy notice as a published artefact** | 🔴 | A policy *version string* is enforced; the policy text itself is not in the repository |

The last two rows matter: the consent gate enforces agreement to `2026-09-consent-v1`, but the
document that version identifies **does not yet exist**. Writing and approving it is an M-Gov task.

---

## 19. Administration & Operations

| Capability | Status | Evidence |
| --- | --- | --- |
| Liveness and readiness probes | 🟢 | `GET /health`, `GET /health/ready` |
| Prometheus metrics | 🟢 | `GET /metrics` |
| Operational status summary | 🟢 | `GET /v1/ops/status` |
| Operator kill switch, shared across instances, fails closed | 🟢 | `GET/POST /v1/ops/kill-switch*`, `ops.kill_switch` table |
| Structured logs with correlation IDs | 🟢 | `platform/logging.py`, `platform/correlation.py` |
| Pilot 0 synthetic-user simulator | 🟢 | `tools/pilot_simulator.py`, `make simulate` |
| Reversible migrations, runnable out of band | 🟢 | Alembic (`upgrade head` → `downgrade base` → `upgrade head` verified on PostgreSQL 16) + `.github/workflows/migrate.yml` |
| CI: code, docs, devcontainer | 🟢 | `.github/workflows/` |
| Cloud development environment | 🟢 | `.devcontainer/`, GitHub Codespaces |
| Runbooks and incident response | 🟢 (documented) | [`MONITORING_RUNBOOK.md`](MONITORING_RUNBOOK.md), [`INCIDENT_RESPONSE.md`](INCIDENT_RESPONSE.md), [`PILOT_RUNBOOK.md`](PILOT_RUNBOOK.md) |
| Deployment configuration | 🟡 | Vercel (`vercel.json`, `api/index.py`, build-step migrations via `scripts/vercel_migrate.py`); also `render.yaml`, Railway manifests, Terraform scaffold |
| **A verified live environment** | 🔴 | No live URL is recorded in this repository and none is asserted here. The last verified environment (Railway) went down around 2026-08-31; see [`CURRENT_PROJECT_STATUS.md`](CURRENT_PROJECT_STATUS.md) §4–5 |
| **Backup and restore** | 🔴 | [`docs/02-architecture/56-bcdr-plan.md`](docs/02-architecture/56-bcdr-plan.md) is a plan; nothing operational |
| **Alerting on the golden signals** | 🔴 | Metrics exposed; no alert rules, no destination |
| **On-call rotation** | ⚫ | M-Safe; staffing decision |

---

## 20. Implementation Matrix

Status vocabulary (adopted 2026-10-22, replacing the earlier colour key for this matrix):

- **complete-and-verified** — implemented, and covered by tests that run green in CI (`Code CI`).
- **implemented-but-unverified** — code exists, but a required verification has not happened (a
  live environment, a real device, assistive technology, or real content to run it on).
- **in-progress** — partly built; the remaining work is named.
- **not-started** — nothing in the repository yet.
- **blocked** — cannot proceed without a named human, legal, governance, or paid-service decision.

| Area | Scope ref | Release | Status | Evidence or reason | Remaining work |
| --- | --- | --- | --- | --- | --- |
| Platform core (hexagonal domain, config, logging, metrics, errors, flags) | G | R1 | complete-and-verified | `platform/*`, `test_platform.py`, strict `mypy` on 136 files | — |
| Persistence (schemas, reversible migrations, ORM parity, optimistic locking) | E, G | R1 | complete-and-verified | `alembic/versions/0001`–`0011`, `test_schema_parity.py`; up/down/up on PG 16 in Codespace and CI | — |
| Authentication — crypto (EdDSA, rotating JWKS, iss/aud, alg-confusion, mandatory `exp`) | F, G | R1 | complete-and-verified | `auth/*`, `test_auth_asymmetric.py`; `exp` made mandatory after the audit found expiry-less tokens accepted (`db81df0`); `Signer` port with byte-identical env signer and inert `KmsSigner` (`92423df`, `test_signer_port.py`) | KMS provider wiring — **blocked** on FD-14 ([brief](docs/decisions/FD-14-signing-key-storage.md)) |
| Authorization (deny-by-default PDP, IDOR guards, no self-approval) | F | R1 | complete-and-verified | `auth/pdp.py`, `test_attack_hardening.py`, `test_access_boundaries.py` (cross-guardian, learner→guardian routes, expired tokens) | Teacher, mentor, admin roles |
| Guardian identity, consent, child sign-in, refresh/revocation, shared rate limiting | F | R1 | complete-and-verified | `contexts/identity/*`; shared PostgreSQL sliding-window limiter (alembic `0006`, multi-engine race test); e2e journey steps register→consent→sign-in→rotate→withdraw→denied | Per-request consent gate on learner routes (in progress — e2e GAP 2); guardian email verification/recovery (Phase F) |
| Student web journey — sign-in → dashboard → lesson → progress | A | R1 | complete-and-verified | Browser journey through the real UI in CI (ur + en): sign-in, lesson with hint, progress, withdrawal message (`bcb431a`, `cdb4eca`); API journey strict in CI. The browser journey found and `cdb4eca` fixed a critical bug — the session page started for an empty learner ref, so no child could start a lesson | Real published content |
| Lesson player (paced steps, authored hints, evidence of help used) | A, B | R1 | complete-and-verified | `lib/student/lessonPlayer.ts`, 18 tests; `:teach` `hint_count` in `test_learning_api.py`; interaction runtime for choose/fill/order/match/sort per [`ITEM_INTERACTION_CONTRACT.md`](docs/10-curriculum-studio/ITEM_INTERACTION_CONTRACT.md): server-side scorer with Urdu-digit normalisation, activities played before practice, tap-only accessible renderers online/offline/placement, secret keys never leave the server (`test_item_interaction_runtime.py` 78 tests; web `itemAnswer*`/`itemSkip`/`placementKinds` tests) | Bespoke widget activities (21 in Grade 4: clock hands, place-value mats, arrays) need a widget runtime; no in-DOM interaction tests (repo has no jsdom by design) |
| Curriculum domain — curriculum-independent model and packs | D | R1 | complete-and-verified | `curriculum_studio/domain/packs.py`, `packs/pk-ncp.json`; gates read rules from the lesson's pack; PK-NCP equivalence + synthetic second pack tests (`test_curriculum_packs*.py`); `GET /v1/studio/curriculum-packs` | Hierarchy persistence port and locale-generic draft API (in progress) |
| Curriculum Studio (authoring, 9 gates, 5-stage review, publish, versioning, provenance) | D | R1 | implemented-but-unverified | Operator-provisioned staff accounts with passphrase sign-in, refresh, lockout and per-request suspension check (`03b98c0`, alembic `0010`); review UI signs in with them (`1f9f0cc`); per-person reviewer identity and self-approval blocked by subject; content API, PATCH with If-Match, version bodies, placement gate (`fb5c1ca`, `be332d9`) | The first real human review (needs real reviewers' accounts — an owner action) |
| Curriculum content — published lessons | A, D | R1 | in-progress | 139 Grade 4 drafts placed in a persisted PK-NCP hierarchy (6 subjects, 37 chapters, 39 topics; `7d3a28a`); 36 carry human-authored provisional content; **all 139 now carry a complete AI first draft** (`curriculum/grade-4/ai-drafts/`, tagged `ai-drafted`, human text always wins; each lesson is blocked only by the missing diagram, offline package and recorded audio, plus the human gates); **0 published**: [`INGESTION_REPORT.md`](curriculum/grade-4/INGESTION_REPORT.md) | 5-stage **human** review of every AI draft (361 review flags; scholar review for Islamiat); diagrams; recorded audio; offline packages; SLO text **blocked** on the NCC/MoFEPT MoU |
| Assessments (blueprints, scoring, evidence, spaced review) | A, C | R1 | complete-and-verified | `test_sync_evidence.py`, `test_learning_domain.py`; all five auto-graded interaction kinds scored live, in placement and in offline sync; Studio validator blocks a non-canonical answer key | Summative exams and report cards; offline homework submission (online only today) |
| Learning intelligence (BKT mastery, forgetting, decision graph, misconceptions) | C | R2 | complete-and-verified | `contexts/learning/domain/*`, `test_learning_domain.py` | — (diagnostic placement and explainable recommendations: next row) |
| Diagnostic placement + explainable recommendations (stable reason codes, confidence/uncertainty, evidence counts; teacher panel under live consent; guardian + student views, ur/en) | C | R2 | implemented-but-unverified | `domain/placement.py`, `domain/explain.py`, `GET/POST .../placement`, `GET /v1/school/classes/{id}/learners/{ref}`, `test_placement.py`, `test_explainable_recommendations.py`, `tools/placement_eval.py` (simulation only) | Real published content to place against (~0 lessons today); calibration of slip/guess and the 12-item cap on real learners — the evaluation is simulated, not a learning-outcome study |
| Offline persistence and sync (IndexedDB, signed packages, idempotent sync, consent-gated sync, crash recovery) | E | R1 | implemented-but-unverified | Browser journey in CI: save a signed package, go offline, answer, "saved on this phone" → back online → "Saved safely by Taleem", server total_attempts 0 → 10 (`bcb431a`); guarantee→test map `OFFLINE_TEST_PLAN.md` §7; signatures mandatory (`7bc14ee`) | On-device validation on a physical low-end phone |
| Guardian Portal (dashboard, progress, timeline, consent, PIN reset, audit) | F | R1 | implemented-but-unverified | Children resolved from identity enrolments + live consent (`fdd181f`, e2e step PASS); every identity/guardian operation reachable from the UI with per-scope consent fixed to actually withdraw (`5530b20`, 99 guardian tests) | Rename/suspend learner and stable error codes (in progress); limited-literacy usability check with real guardians |
| AI tutor — templated, curriculum-grounded engine | B | R2 | complete-and-verified | `domain/ai_teacher.py`, grounding tests | — (deliberately no LLM) |
| AI tutor — generative tier behind `LLMGateway` | B | R2 | implemented-but-unverified | Flag (off) → kill switch → escalation → `ai_teaching` consent → per-learner quota → safety gate; stub + inert adapters only; golden set 33/33 unsafe refused, 10/10 safe accepted against **stub** outputs (`3bcb6dc`, `6505329`); reachable from the student UI with generated text always labelled unverified (`4c8df7b`) | Real provider — **blocked** on FD-03 ([brief](docs/decisions/FD-03-ai-provider-residency.md)); semantic contradiction check |
| Localization foundation (catalogs, RTL/LTR, numerals, independent UI/instruction/region) | D, G | R1 | complete-and-verified | `apps/web/lib/i18n/*` typed ur/en catalogs (29 tests), content `lang`/`dir` independent of UI locale; open BCP-47 `Locale` + pack instructional locales | Validation of the English UI with real users; additional locales are R3 |
| Accessibility (WCAG 2.2 AA) | A, G | R3 | implemented-but-unverified | ESLint jsx-a11y strict gates the build; axe scan of 34 route×locale combinations, 0 violations, CI workflow (`49f5864`); self-hosted Nastaliq for Urdu (`76934ff`) | Assistive-technology audit — external (EV-05); real-device check |
| Audio and voice | B, H | R4 (voice) / R1 (read-aloud) | in-progress | Device read-aloud voiced by the **content's** locale, never cross-language, honest unavailability (`3778a3f`, 29 tests) | Recorded audio assets (content); real-device Urdu voice check; voice input R4 |
| Teacher experience (classes, assignments, class progress, AI oversight) | F | R2 | implemented-but-unverified | `contexts/school/*` (alembic `0008`, `0011`): consented learners in own classes only, live-checked; per-class list/leave for guardians; teacher lesson catalog; teacher refresh via identity's session chains; durable join/leave audit (`cb7addf`, `6b86948`, `edb1994`); teacher portal + axe-scanned (`f94f19e`, `bcb431a`); homework marking per [`HOMEWORK_AND_MARKING_CONTRACT.md`](docs/10-curriculum-studio/HOMEWORK_AND_MARKING_CONTRACT.md): learners submit written answers to assigned lessons, teachers mark (met / not yet, rubric score, feedback) or return them, the mark becomes one idempotent mastery evidence, teachers can raise a safeguarding concern from a submission (alembic `0013`; `test_homework_api.py`, `test_homework_domain.py`, `test_homework_migration.py`; web homework + marking views) | AI-material oversight; teacher steps in the browser journey |
| Organization / school tenancy with isolation | G | R3 | implemented-but-unverified | Organizations scoped on every school query; cross-organization access returns 404 on every teacher route (`test_school_api.py`) | Regional policies; multi-org admin; never labelled accredited |
| Notifications delivery | F | R2 | in-progress | In-app read state only | Channels — SMS/email **blocked** on a cost decision |
| Security (headers, CORS, validation, lockout, uniform errors, audit, dependency scanning) | G | R1 | complete-and-verified | 5 dedicated test modules + boundary audit; pip-audit clean; production npm audit 0 on Next 15.5.28 (`72b6439`); `security.yml` + dependabot | External pentest — **blocked** (commission, EV-04) |
| Privacy (minimisation, pseudonymity, export, erasure, retention) | G | R1 | implemented-but-unverified | `contexts/privacy/*`: guardian export; two-step signed erasure across every schema with a metadata-introspection completeness gate (`59ff51c`); PG erasure enabled by migration `0009` (evidence delete only inside erasure; update still forbidden) (`f6105b7`); retention policy present but **all periods unset** | Retention periods, tombstone contents, DPIA, privacy notice — **blocked** on M-Gov |
| Child safety (consent gates, kill switch, concern reporting, triage) | B, F, G | R1 | implemented-but-unverified | Consent-gated sign-in, refresh, sync and every learner request (`a815497`, `c8ab6f3`); concern reporting + safeguarding-lead triage queue, child-raised concerns invisible to guardians, works under kill switch and after consent withdrawal (`e73a446`, alembic `0012`); content rule: the Studio validator blocks any lesson whose learner-facing text asks for a home address, house/phone number or family ages (`domain/safety.py`, `test_curriculum_child_safety.py`; two Grade 4 homework tasks reworded) | Distress detection (no child free-text chat exists yet); approval, drill, SLA, referral channels — **blocked** on M-Safe / FD-04 / FD-06 |
| Operations (health, metrics, kill switch, runbooks, simulator, CI, e2e, backup) | G | R1 | complete-and-verified | CI `e2e-journey` job; `make backup-drill` PASS (restore 0.66 s on dev Codespace data, [`BACKUP_RESTORE_RUNBOOK.md`](BACKUP_RESTORE_RUNBOOK.md)) | Alerting to a staffed destination; drill on production-sized data |
| Production deployment | G | R1 | implemented-but-unverified | `vercel.json`, `api/index.py`, build-step migrations | Provision and verify a live environment with recorded health evidence |
| Per-learner AI and operating cost tracking, quotas | B, G | R2 | complete-and-verified | Durable `learning.ai_usage_ledger` (alembic `0007`), quota shared across instances, fallback to the authored engine (`d11695b`, PG-gated tests) | Quota values — ⚫ FD-07; ledger retention period — ⚫ M-Gov |
| Optional human-oversight tools and partner schooling (classes, assignments, calendars; accreditation) | H | R3–R4 | in-progress | Product definition only | Pilot-minimum class/assignment model; accreditation is ⚫ partner-dependent |
| Future expansion (school admin, hubs, vocational, integrations, scholarships) | H | R4 | not-started | Tracked only | Independently scoped milestones |

### 20.1 Supported today — stated precisely

- **Curricula:** none is supported for learners. The Pakistan National Curriculum (NCP) is the
  *modelled* launch curriculum; no lesson from it is published.
- **Languages:** Urdu (RTL) and English (LTR) exist as interface and authoring locales. Neither is
  validated with real learners. No other language is supported.
- **Countries:** none is launched. Pakistan is the intended launch market, gated on M-Gov and M-Safe.

### 20.2 Global-readiness gaps in the core (found 2026-10-22)

These conflict with the binding rule that market specifics are configuration, not core logic:

1. `curriculum_studio/domain/hierarchy.py` hard-codes the PK-NCP `GRADE_KEYS` and `SUBJECT_ROSTER`,
   and the alignment gate validates every lesson against them.
2. `curriculum_studio/domain/content.py` defines `Locale` as a closed `ur`/`en` enum; publish gates
   require Urdu **and** English on every core field and recorded **Urdu** audio for every lesson,
   and readability is measured on the Urdu text only.
3. Core defaults are `ur` (`platform/config.py`, `platform/i18n.py`, `identity/domain/accounts.py`).

Items 1–2 are addressed by the curriculum-pack task in §24. Item 3 is acceptable as a configured
launch default (`TALEEM_DEFAULT_LOCALE`) and is revisited when a second locale is validated.

---

## 21. Remaining Development Roadmap

Existing milestone numbering is preserved. M0–M11 and the RC1 packaging are complete per
[`CHANGELOG.md`](CHANGELOG.md) and the git tags; **M12 (identity, consent, child-safe sign-in)
landed at commit `23747f9`**. Phases A–H below cover everything that remains.

### 21.0 Mapping to the global releases

| Release | Existing milestones and phases that deliver it | State |
| --- | --- | --- |
| **R1 — Reliable learning platform** | M0–M12 (done); Phase A; curriculum packs (new, §24); Phase B; Phase C; Phase E read-aloud; Phase F; Phase G; Phase H deployment items | In progress — Phase A nearly closed |
| **R2 — Personalized learning** | Learning intelligence (M4–M6, done); Phase D; teacher interventions (new); diagnostics placement (new) | Domain done; product surface not started |
| **R3 — Global readiness** | Second curriculum pack and locale (new); tenancy (new); Phase H accessibility, performance, pentest | Not started |
| **R4 — Education ecosystem** | Phase E voice; administration (deferred to Pilot 3); §H expansion items | Not started |

### Phase A — Core student experience (in progress)

**Progress.** Done: dev stubs removed, join/consent/sign-in screens, refresh tokens, landing page
(`d8609c0`); paced lesson player with authored hints and correct `hints_used` evidence (`1db49a0`).
Remaining: a recorded end-to-end journey against a running API, which needs Phase B content.

- **Goal.** A real child, on a real device, signs in with their own credential and completes a
  lesson. Removes the last development stub from the product path.
- **Features.** Rewire `apps/web` from `NEXT_PUBLIC_DEV_*_TOKEN` to the identity API; join and
  consent screens for guardians; family-code and PIN sign-in for children with a tappable roster;
  session persistence and silent re-authentication; a real landing page; a lesson player that
  renders content blocks and activities.
- **Dependencies.** M12 (done).
- **Acceptance criteria.** No `NEXT_PUBLIC_DEV_*_TOKEN` remains in `apps/web`; a guardian can
  register, enrol, consent, and hand the device to a child who signs in unaided; withdrawing consent
  ends the child's next session; the landing page describes the product.
- **Tests required.** Component and integration tests for the sign-in and consent journeys; a
  regression test asserting the dev-token constants are gone; existing 90 vitest tests stay green.
- **Completion evidence.** Green `make gates`; a recorded end-to-end journey against a running API.

### Phase B — Curriculum and content platform

- **Goal.** Real, published, provenance-clean lessons in a database.
- **Features.** An ingestion tool that turns the `curriculum/grade-4/` design documents into Studio
  drafts; a Studio authoring UI beyond the current console; learner-view preview; media upload;
  publish the Grade 4 set through the full 5-stage review.
- **Dependencies.** Phase A for preview fidelity; nothing else.
- **Acceptance criteria.** At least one complete Grade 4 subject published with all 9 gates green
  and `Provenance.derivation == authored-original`; the student portal renders it end to end;
  offline packages build and verify for it.
- **Tests required.** Ingestion round-trip tests; provenance rejection tests for prohibited sources;
  package signature verification over real content.
- **Completion evidence.** A published lesson count greater than zero in a real database.

### Phase C — Complete guardian experience

- **Goal.** A guardian manages their family without an engineer.
- **Features.** Consent grant and withdrawal UI with per-scope control; learner management; PIN
  reset; the audit trail rendered readably; weekly summary presentation.
- **Dependencies.** Phase A.
- **Acceptance criteria.** Every `/v1/identity` and `/v1/guardian` capability is reachable from the
  UI; a guardian with limited literacy can complete consent in Urdu.
- **Tests required.** Journey tests per control; accessibility checks on the consent form.

### Phase D — AI Teacher

- **Goal.** Replace the templated engine with curriculum-grounded generation, safely, or make a
  documented decision not to.
- **Features.** Wire `LLMGateway` into `AITeacherService` behind a feature flag and the
  `ai_teaching` consent scope; retrieval restricted to published `LessonView` objects; a safety
  gate on every output; transcript retention and audit; an evaluation harness per
  [`AI_TEACHER_EVALUATION.md`](AI_TEACHER_EVALUATION.md); provider adapter that is inert without a key.
- **Dependencies.** Phase B (grounding needs content). **Blocked on FD-03** for any real provider.
- **Acceptance criteria.** With the flag off, behaviour is byte-identical to today. With it on and a
  stub provider, every output is traceable to a published lesson; ungrounded output is refused, not
  softened. No paid provider is connected without an explicit authorisation decision.
- **Tests required.** Grounding-boundary tests; refusal tests; safety-gate tests; a golden-set
  evaluation with a recorded score.

### Phase E — Audio and interactive learning

- **Goal.** The audio-first product actually speaks.
- **Progress.** Activity runtime for the five contract kinds done (2026-10-24); bespoke widgets remain.
- **Features.** Urdu text-to-speech behind the existing `ReadAloud` affordance (platform speech
  engine first — zero asset cost); an interactive activity runtime; audio packaged for offline;
  narration production per [`CONTENT_PRODUCTION_PIPELINE.md`](CONTENT_PRODUCTION_PIPELINE.md).
- **Dependencies.** Phase B. Voice *input* additionally depends on FD-03 and M-Gov.
- **Acceptance criteria.** Every lesson screen can be heard, offline, in Urdu; activities record
  attempts through the existing evidence path.
- **Tests required.** Speech-availability fallback tests; offline audio package tests.

### Phase F — Production authentication hardening

- **Goal.** Close the identity gaps that a real deployment exposes.
- **Features.** KMS/HSM-held signing keys; refresh tokens and revocation; distributed rate limiting;
  guardian email verification and recovery; mentor and admin provisioning.
- **Dependencies.** Phase A. **FD-14 blocks the KMS item.**
- **Acceptance criteria.** No signing key in an environment variable in production; a revoked
  session stops working immediately; rate limits hold across instances.
- **Tests required.** Revocation tests; multi-instance rate-limit tests.

### Phase G — Consent and child safety completion

- **Goal.** Everything required before a real child is admitted.
- **Features.** Published privacy notice matching the enforced policy version; retention schedule
  and purge; export and erasure workflows spanning both schemas; distress detection; safeguarding
  triage queue; abuse reporting; the M-Safe drill.
- **Dependencies.** ⚫ **M-Gov and M-Safe sign-off. This phase cannot complete through engineering
  alone.**
- **Acceptance criteria.** DPIA signed; a distress signal reaches a human within the SLA in a
  recorded drill; erasure provably removes a child from every schema.
- **Tests required.** Erasure completeness tests across schemas; escalation-path tests.

### Phase H — Production hardening

- **Goal.** Earn the word "production".
- **Features.** Provision and verify a live environment; accessibility audit with assistive
  technology; cross-browser matrix; load, soak, and spike testing; external penetration test;
  dependency and container scanning; alerting; backup and restore rehearsal.
- **Dependencies.** Phases A–G.
- **Acceptance criteria.** Every item in §22 satisfied with recorded evidence.
- **Tests required.** The full gate suite plus each named external validation.

---

## 22. Definition of Done

"Project Taleem complete" means **all** of the following, each with evidence in the repository:

### Product

- A child completes an entire term of curriculum through the platform, unaided by an engineer.
- Curriculum published for the target grade range with all 9 quality gates green.
- Learning progression, mastery, spaced review, and assessment operate on real content.
- A guardian manages consent, sees progress, and receives interventions without support.

### AI

- Curriculum-grounded teaching whose every output traces to a published lesson.
- Safety controls with recorded evaluation results against a golden set.
- Governance approval for the AI path, including provider residency (FD-03).

### Security

- Production authentication with KMS-held keys, revocation, and distributed rate limiting.
- Deny-by-default authorization with no known IDOR or privilege-escalation path.
- An **external** penetration test performed, with findings closed.

### Child safety

- M-Gov closed: DPIA signed, consent model approved, residency decided, privacy notice published.
- M-Safe closed: safeguarding drill passed, reporting workflow tested, on-call staffed.
- Retention, export, and erasure workflows operating across every schema.

### Quality

- Automated tests green: backend, frontend, contracts, migrations, and documentation.
- Accessibility audited against WCAG 2.2 AA with assistive technology on a real device.
- Cross-browser matrix passed on the reference low-end Android baseline.
- Performance budgets measured and met on 2G/3G.
- Offline validated on device, not only in unit tests.

### Operations

- A live production environment, verified, with a recorded URL and health evidence.
- Monitoring with alerting to a staffed destination.
- Backup and restore rehearsed, with a measured recovery time.

---

## 23. Explicit Production Blockers

None of the following is resolved. Each is listed with what would resolve it.

| # | Blocker | Type | Resolved by |
| --- | --- | --- | --- |
| 1 | **M-Gov** — DPIA, consent model approval, mandatory-reporting policy, external safety review, residency | ⚫ Governance | DPO, legal, and founder sign-off |
| 2 | **M-Safe** — safeguarding policy approval and a passed live drill | ⚫ Governance | Safeguarding lead; staffed on-call |
| 3 | **Pilot 1 with real children is NO-GO** | ⚫ Governance | Blockers 1 and 2 |
| 4 | **No published curriculum content** | 🟡 Engineering done, ⚫ content + human review | 139 drafts ingested; every one has a complete AI first draft and 36 also have human-authored content; publication needs human review of every draft, diagrams, recorded audio, and the 5-stage review |
| 5 | **Zero audio assets for an audio-first product** | 🔴 Content | Phase E |
| 6 | **AI Teacher has no real LLM** | ⚫ Blocked on FD-03 | Port wired, gated, evaluated against stub (`3bcb6dc`); provider stays inert until the six FD-03 approvals |
| 7 | **FD-03** — LLM inference residency and zero-retention | ⚫ Founder + legal | Founder decision; [brief](docs/decisions/FD-03-ai-provider-residency.md) |
| 8 | **FD-14** — KMS/HSM topology for signing keys | ⚫ Founder + security | Founder decision; [brief](docs/decisions/FD-14-signing-key-storage.md); signer port ready (`92423df`) |
| 9 | **FD-02** — cloud provider and data-residency posture | ⚫ Founder + legal | Founder decision |
| 10 | ~~Frontend still uses development auth stubs~~ | Resolved | Commit `d8609c0` |
| 11 | **No verified live environment** | 🔴 Engineering | Phase H; needs a hosting decision |
| 12 | **No external penetration test** | 🔴 External | Commission a test |
| 13 | **No accessibility audit with assistive technology** | 🔴 External | Commission an audit |
| 14 | **Performance not yet measured on real hosting** | 🟡 Engineering + hosting | k6 suite in `tests/perf/` (`f64fce6`); hot paths fixed (`d0cc01f`): on the dev Codespace soak, learning p95 945→135 ms, packages 1 411→79 ms, sync time now flat as history grows, load throughput 13.5→29.1 req/s, 0 5xx. One worker remains CPU-bound under load/spike — re-measure with the chosen hosting's worker/instance count; cross-browser covered by the Chromium 131/141 browser journey only |
| 15 | **No alert destination; backup/restore rehearsed only on dev data** | ⚫ Owner (M-Safe) + 🟡 Engineering | 16 Prometheus alert rules as code, promtool-checked in CI (`f64fce6`); needs a deployed Prometheus/Alertmanager, a paging account, and a staffed on-call rota; scheduled backups not yet configured |
| 16 | **Production signing keys are environment variables only** | ⚫ Blocked on FD-14 | Signer port in place; production also now refuses the well-known dev JWT seed |
| 17 | **Repository licence undecided** | ⚫ Founding team | [`LICENSE`](LICENSE) records this as open |
| 18 | **NCC/MoFEPT MoU for authoritative SLO text** | ⚫ Legal / partnership | Partnership decision |
| 19 | **Privacy notice text for the enforced policy version does not exist** | 🔴 Legal + engineering | M-Gov |
| 20 | **Data retention periods not set** | ⚫ Legal (M-Gov) | Export and erasure built and tested across every schema (`59ff51c`, `f6105b7`); retention purge exists but stays disabled until M-Gov sets the periods |
| 21 | **Notifications have no delivery channel** | 🔴 Engineering | Phase C or later; SMS needs a cost decision |
| 22 | ~~Rate limiting is process-local~~ | Resolved | Shared PostgreSQL limiter, commit `db81df0` |
| 23 | ~~Core curriculum model hard-codes the Pakistan roster and Urdu-only gates~~ | Resolved | Curriculum packs, commit `6cba77e` |
| 24 | ~~`next@14.2.35` has critical security advisories~~ | Resolved | Next 15.5.28 + React 19, production `npm audit` 0 (`72b6439`); dev-only `braces` chain via eslint-config-next has no upstream fix and never ships |
| 25 | ~~A learner's unexpired access token survives consent withdrawal for up to 10 minutes~~ | Resolved | Per-request live learner gate on every learner surface (`c8ab6f3`); e2e 0 GAP |
| 26 | **No recognized-qualification pathway or accreditation partner** | ⚫ Owner / partnership | [`docs/TALEEM_SCHOOL_PARTNER_REQUIREMENTS.md`](docs/TALEEM_SCHOOL_PARTNER_REQUIREMENTS.md); does not block Taleem Learn |

---

## 24. Current Next Action

### Exact current development position

**Content milestone (2026-10-24, `0369136`).** Every one of the 139 Grade 4 lessons now has a
complete Urdu/English **AI first draft** (`curriculum/grade-4/ai-drafts/`). Each draft is blocked
only by the missing diagram, offline package and recorded audio, plus the human gates. Verified on
this Mac: backend **1018 passed**, 29 skipped (PostgreSQL-gated); ruff, black and strict mypy (212
files) clean; ingest `--check` OK; markdownlint 0 errors. **These drafts are unreviewed and are not
curriculum.** They are tagged `ai-drafted` and `content-status:ai-draft-pending-review`, no lesson
has left `draft`, and **0** pass all 9 gates.

Review required before any draft reaches a child: the 5-stage human review (subject expert,
educational QA, accessibility, language, AI safety) of every lesson, working through the 361 review
flags; **a scholar for all 16 Islamiat lessons** (scripture is placeholders only); **the safeguarding
reviewer for 8 Ethics lessons**; fixes to the errors found in the human math document (the
[reviewer guide](curriculum/grade-4/ai-drafts/README.md) lists them); diagrams with alt text;
recorded Urdu audio; offline packages. The new child-safety content rule (`domain/safety.py`)
blocks any lesson that asks for a home address, a house or phone number, or family ages.

**Last integration cycle (2026-10-22).** Eleven agent commits integrated and pushed
(`a815497`…`92423df`) on top of `db81df0`, `039a7c9`, `45ae1e8`, `347eb8e`. Evidence at `92423df`,
Codespace: `make gates` green — backend **670 passed**, coverage 96.66%, strict mypy on 153 files;
web **345 passed**, ESLint (jsx-a11y strict) clean, `next build` 17/17; 9/9 contracts; markdownlint
0 errors. `make e2e` against a live uvicorn + PostgreSQL: both branches PASS (57 PASS steps), one
remaining GAP (blocker #25). `make backup-drill` PASS.

**Current active milestone.** **R1 — Reliable learning platform.** Engineering-only work in flight:

| Workstream | Task | Closes |
| --- | --- | --- |
| Child safety | ~~Per-request live consent gate~~ — done `c8ab6f3` | #25 resolved |
| Security | ~~Next.js 15.5.x upgrade~~ — done `72b6439` | #24 resolved |
| Offline security | Signature verification mandatory on every package install path | Fail-closed gap found in `acf8f46` review |
| Privacy | Export and erasure across every schema, retention policy pending M-Gov | Blocker #20 (engineering half) |
| School (pilot minimum) | Organizations, teachers, classes, assignments (alembic `0008`) | §F teacher experience |
| Curriculum review UI | Studio queue, learner-view preview, explicit human stage actions | Unblocks human review for #4 |
| Offline UX | Saved / sent / server-confirmed / held states in the student UI | §E "UI distinguishes local saves" |
| Identity | Stable error codes; learner rename and suspend/reinstate | Phase C acceptance |
| AI Teacher | Durable per-learner usage ledger (alembic `0007`); localized worked steps | R2 cost tracking |
| Curriculum | Hierarchy persistence port; locale-generic draft API | Phase B |
| Release eng. | Automated axe accessibility scan; reproducible release-evidence report; strict e2e in CI | Phase H inputs for EV-04/EV-05 |

**Hard R1 gates that engineering cannot close:** published, human-reviewed content with recorded
audio (#4, #5); M-Gov and M-Safe (#1–#3); a live production environment (#11, hosting account
owner); external pentest and accessibility audit (#12, #13); FD-14 for production keys (#16).
Optional or later: generative AI (R2, FD-03), a recognized-qualification pathway (R3–R4, #26), voice input (R4).

## Related Documents

- Status and evidence: [`CURRENT_PROJECT_STATUS.md`](CURRENT_PROJECT_STATUS.md), [`DEPLOYMENT_READINESS_REPORT.md`](DEPLOYMENT_READINESS_REPORT.md), [`CHANGELOG.md`](CHANGELOG.md)
- Plan and sequencing: [`ROADMAP.md`](ROADMAP.md), [`CRITICAL_PATH.md`](CRITICAL_PATH.md), [`MASTER_EXECUTION_PLAN.md`](MASTER_EXECUTION_PLAN.md), [`docs/08-delivery/45-milestone-plan.md`](docs/08-delivery/45-milestone-plan.md)
- Decisions and risk: [`FOUNDER_DECISIONS.md`](FOUNDER_DECISIONS.md), [`RISK_REGISTER.md`](RISK_REGISTER.md), [`GO_NO_GO_DECISION.md`](GO_NO_GO_DECISION.md)
- Architecture: [`ARCHITECTURE_REVIEW.md`](ARCHITECTURE_REVIEW.md), [`OFFLINE_ARCHITECTURE.md`](OFFLINE_ARCHITECTURE.md), [`docs/02-architecture/`](docs/02-architecture/)
- Education: [`CURRICULUM_FRAMEWORK.md`](CURRICULUM_FRAMEWORK.md), [`docs/05-education/`](docs/05-education/)
- Safety: [`AI_TEACHER_SAFETY_MODEL.md`](AI_TEACHER_SAFETY_MODEL.md), [`INCIDENT_RESPONSE.md`](INCIDENT_RESPONSE.md), [`docs/03-security-privacy/`](docs/03-security-privacy/)
- Engineering standards: [`ENGINEERING.md`](ENGINEERING.md), [`docs/07-engineering/50-definition-of-done.md`](docs/07-engineering/50-definition-of-done.md)

## Change Log

| Date | Change | Author |
| --- | --- | --- |
| 2026-12-12 | §0.5 completion assessment: software ~65% (42 engineer-weeks left), launch readiness ~25%, earliest supervised pilot June–July 2027 if owner decisions land by end of January 2027. Homework contact-detail removal and safer writing prompts (`2ff1688`). FD-03 §9 engineering gaps closed: per-locale acceptance, real-model red-team runner, platform daily spend cap, atomic quota reservation (alembic `0023`, `ad9b425`). |  Engineering |
| 2026-10-25 | FD-03 re-researched against official provider terms and pricing: Google excluded (under-18 prohibition), no in-region option near Pakistan, Anthropic first-party `us` + ZDR recommended, per-learner cost scenarios and exact approval list; Sonnet 5.5 cache-read price corrected in the adapter. | Engineering |
| 2026-10-25 | Learner-chosen lessons from the path and remediation; homework offline through sync (alembic `0020`, `7cc2a20`, CI green). Guardian recovery codes without email, wrong codes never lock the account (alembic `0021`); real Claude adapter for the AI Teacher, inert until FD-03 is approved (switching on is configuration only) (`9a6af92`). | Engineering |
| 2026-10-25 | Production cycle: teacher-free homework (self-paced practice, exact-key auto-marking with retry, open answers compare-your-answer, disclosure screen; alembic `0017`, `6f763e4`); lesson titles instead of codes and safeguarding-lead access to flagged work (`21556a5`); immutable flagged-work snapshot (alembic `0018`) and disclosures withheld from the guardian export, with their audit events; unit checks, progression and academic record (alembic `0019`, `ec67b01`). CI green on all jobs incl. PostgreSQL migrations and the browser journey (`ce5c906`). | Engineering |
| 2026-10-25 | Report cards complete-and-verified in software: system issuance, guardian generate, evidence-pinned lesson versions (alembic `0014`, `0015`); CI e2e student-to-guardian journey PASS on PostgreSQL (`65e7181`, `4ffe3aa`). In-app demo cohort for exploring the real deployment (`628fa0d`, alembic `0016`, DEMO_COHORT_CONTRACT). | Engineering |
| 2026-10-24 | **Definitive mission adopted** (§0): AI-led school, no hired teaching workforce; the eleven capabilities mapped with evidence; FD-03 recommendation; teacher-only paths flagged for AI-led replacement. | Founder + Engineering |
| 2026-10-24 | Homework submission and teacher marking end to end (alembic `0013`; a rollback refuses rather than deleting safeguarding records); marked work feeds mastery; teacher-raised safeguarding concerns. | Engineering |
| 2026-10-24 | Item interaction contract adopted and implemented end to end (Studio validation, Grade 4 drafts normalised, scorer, session/placement/sync APIs, offline packages, web player); 21 bespoke widgets remain. | Engineering |
| 2026-10-24 | Child-safety content rule in the Studio validator; NB-01/NB-03 homework no longer asks for a house number or family ages. All 139 Grade 4 lessons given complete, labelled AI first drafts (`curriculum/grade-4/ai-drafts/`, importer `tools/curriculum_ai_drafts.py`); blocker #4 narrowed to human review and assets. | Engineering |
| 2026-09-06 | Initial master scope and roadmap, authored against repository HEAD `23747f9`. | Engineering |
| 2026-10-23 | Safeguarding concern reporting and triage (`e73a446`); diagnostic placement and explainable recommendations (`5524063`). | Engineering |
| 2026-10-23 | Performance fixes (`d0cc01f`); cross-learner leak in progress counts fixed (`23fcb63`). | Engineering |
| 2026-10-23 | Ed25519 fallback for older Android (`4b7e96a`, `97d62e2`); load/soak/spike evidence and alert rules (`f64fce6`); blockers #14 and #15 narrowed. | Engineering |
| 2026-10-23 | Integration cycle 4: staff sign-in, teacher refresh and durable school audit; browser journey in CI found and fixed a critical lesson-start bug; student journey now complete-and-verified. | Engineering |
| 2026-10-23 | Integration cycle 3: privacy export/erasure, school backend and teacher portal, Studio review end to end, Urdu webfont, axe scan; blocker #20 narrowed to the legal half. | Engineering |
| 2026-10-23 | Integration cycle 2: #24 and #25 resolved; offline UI, AI Teacher in the student app, durable AI ledger recorded; new workstreams listed. | Engineering |
| 2026-10-22 | Integration cycle 1: matrix and blockers updated with evidence for 15 agent commits; blockers #22 and #23 resolved; #24–#26 added. | Engineering |
| 2026-10-22 | Adopted the global product scope (`docs/GLOBAL_PRODUCT_SCOPE.md`); five-status matrix; mapping to R1–R4; recorded Phase A progress (`d8609c0`, `1db49a0`); §20.2 global-readiness gaps; next task set to curriculum packs. | Engineering |
