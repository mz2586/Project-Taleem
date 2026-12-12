# AI Teacher — Architecture

Status: **Phase 8. Implemented + documented.** The AI Teacher delivers personalized instruction while
remaining **safe, curriculum-aligned, and explainable** — as a **templated, deterministic
orchestration** over components that already exist. It is **not** a generative model (audit AR-C-06:
no generative AI to children; the offline tier is identical). Companions:
[AI_TEACHER_INTERACTION_MODEL.md](AI_TEACHER_INTERACTION_MODEL.md),
[AI_TEACHER_SAFETY_MODEL.md](AI_TEACHER_SAFETY_MODEL.md), [AI_TEACHER_EVALUATION.md](AI_TEACHER_EVALUATION.md),
[AI_TEACHER_OFFLINE.md](AI_TEACHER_OFFLINE.md).

---

## 0. Reuse, not redesign

The AI Teacher composes existing pieces; it adds an orchestration + guardrail + explanation-style layer.

| Capability | Existing component reused | New (Phase 8) |
| --- | --- | --- |
| Approved teaching content | `TemplatedTeachingRuntime` (present/ask/hint/affirm/correct) | arrangement into styles |
| Grounding boundary | `CurriculumStudioReadModel` → `LessonView` (published only) | `is_grounded` self-check |
| Mastery / misconceptions / spacing | `StudentKnowledge` (BKT, memory) | confidence calibration |
| Next-step decisions | pure decision engine (`select_next`, `post_interaction`) | adaptive plan composition |
| Scoring | `evaluate` scorer + `AssessmentEvidence` | (reused as-is) |
| Session flow | `SessionService` (start/next/teach/answer/hint/end) | `:explain` layer |
| Offline delivery | offline packages (6.2A/B/C-1) | capability matrix |

Implementation: `contexts/learning/domain/ai_teacher.py` (pure), `application/ai_teacher_service.py`
(wiring), `adapters/ai_teacher_api.py` (endpoints). No schema change, no new child-data table.

---

## 1. Design principles

- **Templated, not generative.** Every word the teacher emits is authored lesson content (or a fixed
  system phrase). It **cannot invent a fact or source new curriculum** — grounding is structural. The
  generative tier (behind the `LLMGateway` port) is a rephrasing layer whose plumbing exists (§5) but
  which has no model connected; it never sources curriculum, is **off by default**, and is **off
  offline**.
- **Curriculum-aligned by construction.** The teacher only ever sees a published `LessonView` (the
  Curriculum Studio → learning read-model boundary). Off-curriculum content is unreachable.
- **Explainable by default.** Every response carries a **rationale** (why this style, why this next
  step) and a **guardrail report** (grounded / non-generative / in-curriculum / never-reveals-answer /
  age-appropriate / confidence). Personalization is deterministic *arrangement* + *selection* — a human
  can trace exactly why the teacher did what it did.
- **Deny-by-default safety.** IDOR-guarded, PDP-authorized, no child PII (pseudonymous `student_ref`),
  mentor-mediated summative, escalation-to-human on repeated confusion.

---

## 2. Component architecture

```text
                         AI Teacher (application)
                                  │
        ┌───────────────┬─────────┼───────────┬────────────────┐
        ▼               ▼         ▼            ▼                ▼
  TemplatedRuntime   LessonView  StudentKnowledge  DecisionEngine   Scorer
  (approved content) (grounding) (mastery/uncert)  (next step)      (grade)
        │               │             │              │
        └── arrange ─── ground ─── calibrate ─── select ──► Explanation + Plan
                     (styles)   (is_grounded) (confidence) (adaptive)
                                     │
                              GuardrailReport (self-certification)
```

The AI Teacher is a thin, pure orchestration: it **arranges** authored utterances into an explanation
style, **grounds** them (verifies every text is authored), **calibrates** a confidence from the BKT
uncertainty, and **selects** the next step / weak topics from the decision engine + knowledge — then
**self-certifies** the whole response with a guardrail report.

---

## 3. The five workstreams, mapped to code

- **WS1 Teaching Engine** (`ai_teacher.explain`, `choose_style`): lesson explanation, guided teaching
  (worked-example-led), step-by-step tutoring (session `:teach`/`:answer`/`:hint`, reused), **multiple
  explanation styles** (DIRECT / WORKED_EXAMPLE_LED / CONCRETE_TO_ABSTRACT / QUESTION_LED —
  deterministic arrangements of authored content), **age-appropriate responses** (style + register by
  `grade_band`).
- **WS2 Adaptive Learning** (`ai_teacher.adaptive_plan`): weak-topic detection (states + misconceptions),
  revision planning (`due_reviews`), personalized practice (per-objective difficulty + confidence),
  difficulty adaptation (`recommended_difficulty`), learning recommendations (`select_next` +
  rationale).
- **WS3 Assessment Support** (reused `SessionService.submit_answer` + `runtime.correct`/`hint`):
  explain incorrect answers (authored misconception corrections), generate hints (authored graduated
  ladder), recommend remediation (`RemediationRoute` / decision `REMEDIATE`), detect misconceptions
  (`evaluate` + `StudentKnowledge`), encourage mastery (affirmations + mastery signals).
- **WS4 Guardrails** (`ai_teacher.guardrail_report`, `is_grounded`, `escalation_for`): curriculum
  grounding, no hallucinated facts (templated → structurally impossible), age-appropriate language,
  safety checks (never reveals the answer; no PII), **confidence indicators** (`confidence_from`),
  **escalation when uncertain** (repeated failure / decision `ESCALATE`).
- **WS5 Offline** (`ai_teacher.offline_capabilities`): the AI Teacher runs fully offline (templated +
  packaged); see [AI_TEACHER_OFFLINE.md](AI_TEACHER_OFFLINE.md).

---

## 4. API surface (derived; no new child tables)

- `POST /v1/learning/sessions/{id}:explain` `{objective_code, style?, grade_band?, locale?}` →
  `{utterances, style, confidence, grounded, guardrail, rationale}`.
- `POST /v1/learning/sessions/{id}:tutor` → the authored remediation after a recorded wrong answer
  (§6).
- `GET /v1/learning/students/{ref}/ai-teacher/plan` → the adaptive plan.
- `GET /v1/learning/students/{ref}/ai-teacher/capabilities` → the offline capability matrix.

All authenticated, authorized, and IDOR-guarded (mirrors the existing session/student routers).
Contract: `packages/contracts/ai-teacher.openapi.yaml`.

---

## 5. Where the generative tier fits (Phase D: built, off, no provider connected)

The Master AI strategy is *Curriculum → Retrieval → small model → safety → frontier LLM*. The
templated tier above is the floor, and it is what children receive today. Phase D adds the
**plumbing** for a generative tier that can only **rephrase** the utterances the templated teacher
already chose. It is not connected to any model.

**Status, stated precisely.**

- **No model is connected anywhere.** Provider selection is blocked on
  [FD-03](docs/decisions/FD-03-ai-provider-residency.md). `TALEEM_AI_PROVIDER` is unset in every
  environment, so the composition root wires **no generative tier at all**.
- A named provider gets `InertProviderGateway` (`ports/llm_inert.py`). It refuses to construct
  without a name, has no network transport, and refuses every call.
- The deterministic `StubLLMGateway` exists for tests and the evaluation harness. Production
  refuses to boot with it.

**Request path** (`application/ai_teacher_service.py`). On `:explain`, the templated response is
built exactly as before. A rephrase is then attempted only if every check passes, in this order:

1. **Feature flag** `ai_teacher.generative_rephrase` is on. It is off by default, and per-learner
   rollout is possible. With the flag off nothing else is consulted, and the response is
   byte-identical to the templated tier (tested).
2. **Kill switch** is disengaged.
3. **No escalation** is pending: after repeated failure the learner is handed to a human, not to a
   model.
4. **Live `ai_teaching` consent** exists, read from the identity context on every request.
5. **Per-learner quota** is not exhausted. Usage lives in the `learning.ai_usage_ledger` table on
   PostgreSQL, with counts and a pseudonymous ref only.
6. **Grounded prompt** (`domain/ai_teacher_gate.py`). It is built only from published `LessonView`
   fields, each with its field path. It never includes answer options, learner refs or learner
   state. If no grounding can be established, the model is not called.
7. **Safety gate** on the output. It checks grounding, answer leak, age band, disallowed content
   and locale. The rules are in [AI_TEACHER_SAFETY_MODEL.md](AI_TEACHER_SAFETY_MODEL.md) §9.

Every check fails closed. Any failure serves the authored response unchanged, with no error and no
weaker path. An accepted rephrase is returned only in a separate `generation` block, marked
`generated: true` and `verified: false`. It carries `grounded_on` provenance and a `notice_key` the
client must display. The verified `utterances` are never altered. There is still **no generation
offline**: the capability matrix reports `disabled_offline`, and the tier runs server-side only.

**What this does not establish.** The gate has been evaluated only against scripted stub outputs
([AI_TEACHER_EVALUATION.md](AI_TEACHER_EVALUATION.md) §8). It is lexical, and it has a known gap: a
misstatement built entirely from grounded words passes. Enabling the tier for children requires all
of the following:

- the FD-03 approvals;
- a real-model red-team;
- a semantic grounding check;
- independent safety review;
- transcript review.

None of these exist yet.

---

## 6. Guided-tutoring turn after a wrong answer (built, off, a SCOPE EXTENSION of FD-03)

When a learner picks a wrong option, a teacher names what went wrong and asks one guiding question
toward the method, without giving the answer. This is the second generative capability, beside
rephrasing. **It is a scope extension.** The FD-03 approval as drafted covers rephrasing only, so
the founder must record an approval that names this capability explicitly before its flag is
turned on. No provider is connected, so today it serves the authored remediation only.

**Surface.** `POST /v1/learning/sessions/{id}:tutor`
`{objective_code, item_ref, option, hints_shown?, grade_band?, locale?}` returns
`{objective_code, item_ref, authored, generation?}`. `authored` is always present. It is the
deterministic remediation: the authored misconception correction for the chosen option, else the
next authored hint, else a fixed "try again" phrase.

The route serves practice choice items only. It also requires a server-side record: the session's
latest answer on this objective chose this option and was scored incorrect. Anything else returns
`409 NO_WRONG_ANSWER`, including the correct option, so the route is not a free answer-key oracle.

**Request** (`domain/ai_teacher_tutoring.py`). `TutoringTurnRequest` is built only from
structured, authored, non-personal fields:

- the published lesson passages, with their field paths (`lesson_passages`);
- the item prompt;
- the authored text of the chosen option (never child free text);
- the authored misconception correction, if the option maps to one;
- the hints already shown (unseen hints and answer keys are never included);
- the locale and grade band.

The prompt is a deterministic, versioned template (`tutoring_turn/v1`). The Claude adapter's
`assert_minimised` accepts it only when it is exactly that template filled with these fields:

- fixed instruction lines;
- in-range passage references;
- passages equal to `request.grounding`;
- an option line identical to an authored `selected_option`.

It uses its own system prompt. The rephrase path is unchanged.

**Checks.** The order is the same as for rephrasing, and each check fails closed to the authored
remediation:

1. the `ai_teacher.generative_tutoring` flag (separate, off by default);
2. the kill switch;
3. no pending escalation;
4. live `ai_teaching` consent;
5. the budget hook `GenerativeTier.admit`, shared with rephrasing: the per-learner quota and the
   platform daily spend cap, reserved atomically in the shared ledger (purpose
   `ai_teacher.tutoring_turn`), then settled with the real usage or released;
6. a buildable grounded request;
7. the adapter;
8. the tutoring gate.

Each decision emits one text-free safety event, tagged `capability: tutoring_turn`. An accepted turn
appears only in `generation.turn`, marked `generated: true`, `verified: false` and
`verified_source: authored`, with `grounded_on`, `template_version` and
`notice_key: ai_teacher.generated_tutoring_unverified`.

**Tutoring gate** (`gate_tutoring_turn`). Every rephrase rule applies (grounding, semantic
consistency, answer leak, age band, safety, injection, locale). The turn rules are:

- `tutor_question_count`: exactly one question.
- `tutor_question_form`: the question is the last sentence and is put to the learner.
- `answer_leak`: the correct option's value never appears in a statement. It may appear only in the
  question, beside the chosen option, and no more often than the item shows it. Values are compared
  exactly, so digits, Urdu numerals, English and Urdu number words, "one out of four" and
  "چار میں سے ایک" all count.
- `praised_wrong_answer`: no praise of the wrong answer, in English or Urdu. "Good try" is allowed.
- `tutor_too_long`: 30 / 45 / 60 words for the early / middle / senior bands.
- Safety rules are re-run over any sentence echoed from the option text. An option is authored, but
  it is not lesson prose, so it gets no exemption.

**Evaluation.** Tutoring scenarios in English and Urdu are in the scripted golden set
(`tools/ai_teacher_eval.py`). Turn-gate attacks are in the red-team set
(`tools/ai_teacher_redteam.py`, categories `tutoring_turn_shape` and `false_praise` plus answer-leak,
injection and unsafe cases). Tests: `tests/test_ai_teacher_tutoring.py`.

**GAPs.**

- The same lexical limits as §5 apply.
- The gate cannot judge whether the question actually guides toward the method.
- Its comparison and negation rules refuse some good questions, so expect a lower acceptance rate
  than for rephrasing until a real-model run measures it.
- The real-model golden run and red team must include this capability before approval.
