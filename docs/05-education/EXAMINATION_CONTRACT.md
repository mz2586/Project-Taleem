# End-of-Grade Examination Contract

**Status:** binding · **Adopted:** 2026-12-12 · **Owner:** Learning + Grading & Reporting

Taleem's internal promotion gate. Every grade ends with one examination per subject, built from the
published lessons' own assessment items, marked automatically, and taken by the child alone — no
learner step depends on a teacher. Extends PROGRESSION_AND_EXAMINATION_CONTRACT.md (unit checks)
and reuses its scorer, item kinds, sitting rules and evidence path.

**Honest label (always shown):** "Taleem end-of-grade examination — internal, not an accredited
qualification". It is not a board examination and not a certificate. Every response carries
`accredited: false`; the database refuses a promotion row with `accredited = true`.

## 1. Blueprint

One blueprint per grade + subject, derived on read from the lessons the learner's cohort can see
(`domain/examination.py: build_blueprint`). Defaults (`ExamSettings`):

| Rule | Default |
| --- | --- |
| Items | 20–40; at most 3 per objective |
| Coverage | every objective with an auto-scored item gets ≥ 1 item before any gets a second |
| Item pool | summative → formative → practice items of each lesson (auto-scored kinds only) |
| Difficulty mix | intro 30 % · developing 40 % · secure 30 % (by lesson difficulty; best effort) |
| Time guide | 90 s per item — recorded, never enforced |
| Pass mark | 60 % per subject (per-subject override possible) and 60 % overall for promotion |
| Window | 48 h from start: resumable, then `incomplete` (never a failure) |
| Retake | 7 days after a result below the pass mark; a different draw |

The public blueprint (overview) shows coverage, counts and rules — never item refs or keys.
A subject is `not_ready` until every lesson of it has been practised by the learner.

## 2. Sitting

- One open examination at a time per learner (partial unique index `uq_exam_in_progress`).
- The paper is drawn on the server and **frozen**: item refs plus the lesson version each was drawn
  from. Answers are scored against that pinned version even if the lesson is republished.
- Items never on an earlier paper of the same subject are preferred, so a retake is a different draw.
- Item order is shuffled per sitting (seeded by the sitting id).
- No feedback while answering: the answer response never reveals right/wrong. Each item is answered
  once; a repeat is idempotent.
- Submit requires every item answered (`EXAM_UNANSWERED`). Scoring is deterministic (one point per
  correct item; a withdrawn item does not count), with a per-objective breakdown.
- After submit only: the review (your answer, right/wrong, the right answer), remediation targets
  (objectives with a missed item) and the retake date.
- Timing: started, finished, active time (idle gaps capped at 10 min) and `over_time` are recorded.
  Time never changes the result.
- Each answer is recorded as summative evidence for the pinned lesson version.
- Online only — the web says so; nothing is queued offline.

## 3. Promotion

A pass that completes every examinable subject of the grade, with the overall average at or above
the overall pass mark, writes one `learning.grade_promotion` row (unique per learner + grade) and a
`GradePromoted` outbox event. It appears in the academic record (`examinations`, `promotions`,
`examination_notice`), the guardian's view, and report cards (`derive/3`: examinations submitted in
the period). The identity grade level is not changed here.

## 4. API

`packages/contracts/learning.openapi.yaml`: `GET /v1/learning/students/{studentRef}/exams`,
`POST …/exams/{subjectKey}/sittings`, `GET …/sittings/{sittingId}`, `POST …:answer`,
`POST …:submit`, `GET /v1/guardian/children/{studentRef}/exams` (own child only). Errors:
404 not found, 409 not ready / another open / passed / unanswered, 410 window closed,
429 `RETAKE_NOT_YET` with `retake_after`.

## 5. Privacy

`learning.exam_sitting` and `learning.grade_promotion` are exported and erased with the learner's
learning records. Migration `0025_end_of_grade_exams` refuses to downgrade while rows exist.

## Change Log

| Date | Change | Author |
| --- | --- | --- |
| 2026-12-12 | Contract adopted: blueprint, frozen sittings, retakes, promotion, guardian + report card. | Engineering |
