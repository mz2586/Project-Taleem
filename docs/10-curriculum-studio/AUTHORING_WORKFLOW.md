# Authoring Workflow

| | |
|---|---|
| **Status** | Phase 3 · The review workflow every lesson passes · Related: [CURRICULUM_AUTHORING_GUIDE](./CURRICULUM_AUTHORING_GUIDE.md) · [QUALITY_ASSURANCE_STANDARD](./QUALITY_ASSURANCE_STANDARD.md) |
| **Date** | 2026-07-20 |

## 1. States & transitions

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> InReview: submit
    InReview --> SubjectExpert: route
    SubjectExpert --> EducationalQA: approve
    SubjectExpert --> Draft: request changes
    EducationalQA --> Accessibility: approve
    EducationalQA --> Draft: request changes
    Accessibility --> Language: approve
    Accessibility --> Draft: request changes
    Language --> AISafety: approve
    Language --> Draft: request changes
    AISafety --> Approved: approve
    AISafety --> Draft: request changes
    Approved --> Published: publish (all gates green)
    Published --> Archived: supersede
    Published --> Draft: new revision (new version)
    Approved --> Rollback: rollback to prior version
    Published --> Rollback: rollback to prior version
    Rollback --> Published
```

## 2. Review chain (roles → gate)

Each transition is a **review decision** by the responsible role; approval advances, "request changes"
returns to Draft with recorded notes.

| Stage | Role | Gate ([QA](./QUALITY_ASSURANCE_STANDARD.md)) |
|---|---|---|
| Subject-Expert Approval | Subject Expert | Technical accuracy + curriculum alignment |
| Educational QA | Instructional Designer | Educational review + age-appropriateness + readability |
| Accessibility Review | A11y Specialist | Accessibility (WCAG 2.2 AA) |
| Language Review | Language Editor (Urdu + English) | Language + translation quality |
| AI Safety Review | Safety Officer | AI safety (AI teaching object + content) |

**Curriculum Architect** owns Draft and Publish. **No self-approval** — the author cannot approve their
own gate.

## 3. Publish preconditions (all must hold)

1. All required fields valid ([LESSON_STANDARD §2](./LESSON_STANDARD.md)).
2. Provenance clean (original / permitted).
3. **All 9 quality gates green.**
4. Full review chain approved (5 role sign-offs).
5. State == `Approved`.

Publishing creates a **new immutable version** and emits a publish event to the Curriculum Engine + AI
Knowledge Base ([CURRICULUM_ARCHITECTURE §5](./CURRICULUM_ARCHITECTURE.md)).

## 4. Versioning, rollback, audit

- **Version control:** every publish snapshots the full lesson (content hash, gate results, change
  summary). Editing a published lesson starts a **new revision → new version**; published versions are
  immutable ([21 §5](../05-education/21-curriculum-engine.md)).
- **Rollback:** re-activate a prior published version (audited, reversible). Learner records cite the
  exact version learned against.
- **Audit trail:** every state transition, review decision, publish, and rollback is append-only with
  actor role + timestamp + note ([13 §9](../03-security-privacy/13-security-model.md)).

## 5. Concurrency & locking

- A lesson in review is read-only to authors; a "request changes" unlocks it back to Draft.
- Optimistic concurrency on edits (version check) prevents lost updates.
- **Who edits a draft:** only its author (the token subject recorded at creation); reviewers and the
  architect never edit. A draft with no recorded author (seeded or imported) is open to any subject
  author.

## 5a. Completing a draft

A draft is completed in the Studio editor, through the API only (`curriculum-studio.openapi.yaml`):

- **Prose, keywords, offline package, recorded-audio refs and the AI teaching object:**
  `PATCH /v1/studio/lessons/{id}` (If-Match).
- **List sections, one entry at a time:** `POST /v1/studio/lessons/{id}/sections/{section}`,
  `PUT …/{index}`, `DELETE …/{index}` (If-Match) for diagrams, activities, practice questions,
  homework, challenge problems, hints, misconceptions, remediation routes and worked examples.
- **Media first:** a diagram or recording is registered and scanned with `POST /v1/studio/media`; a
  diagram entry must name a registered, clean visual asset, and a recording ref passes the
  accessibility gate only if it names a registered, clean audio asset.
- Entries are checked on save with the gates' own rules (canonical answer keys per
  [ITEM_INTERACTION_CONTRACT](./ITEM_INTERACTION_CONTRACT.md), unique item ids); the full validation
  still runs at submit and publish. Authors never read answer keys back, so rewording an item keeps
  its stored key. Editing never submits, approves or publishes.

## 6. Enforcement

The workflow is a **domain state machine** — illegal transitions are rejected by the domain, not just the
UI. The publish gate is enforced server-side; the authoring UI reflects state but cannot bypass it.

## Change log

| Date | Change | Author |
|---|---|---|
| 2026-07-20 | Authoring workflow: state machine, 5-role review chain → 9 gates, publish preconditions, versioning/rollback/audit, concurrency, server-side enforcement. | Curriculum Studio |
| 2026-12-12 | §5 draft ownership; §5a completing a draft through the API and Studio editor (list sections, media, audio, AI teaching object). | Curriculum Studio |
