> **PROPOSED — OWNER APPROVAL REQUIRED. NOTHING HERE IS REVIEWED, APPROVED OR COMMISSIONED.**
>
> This is a proposal for which 20 Grade 4 lessons to take through human review first, for a pilot
> planned for June–July 2027. Every lesson named here is still an **AI first draft that no human has
> reviewed** (`ai-draft-unreviewed`, Studio state `draft`). No reviewer, illustrator or voice talent
> has been engaged. Only an approval recorded in the Curriculum Studio review workflow counts as
> review; nothing in this file does.

# Grade 4 Pilot: Proposed 20-Lesson Review Package

| | |
| --- | --- |
| **Status** | PROPOSED. Needs the owner's approval, then the curriculum architect's sign-off on the lesson list |
| **Prepared** | 2026-12-12, from the committed `spine.json`, `ai-drafts/` and `review_flags.csv` |
| **Decides** | Which 20 lessons go through Pass A and Pass B review first, what each needs, and who reviews it |
| **Does not decide** | Whether the pilot runs. Pilot 1 with real children is NO-GO until M-Gov and M-Safe ([master scope §23](../../../PROJECT_TALEEM_MASTER_SCOPE.md), blockers 1 to 3) |
| **Related** | [Review plan](REVIEW_PLAN.md) · [Review tracker](REVIEW_TRACKER.md) · [review_flags.csv](review_flags.csv) · [Reviewer checklists](REVIEWER_CHECKLISTS.md) · [Reviewer guide](../ai-drafts/README.md) · [Ingestion report](../INGESTION_REPORT.md) · [Audio script guide](../../../AUDIO_SCRIPT_GUIDE.md) · [External engagement requests](../../../docs/pilot/EXTERNAL_ENGAGEMENT_REQUESTS.md) |

## 1. Summary

- **Proposed set:** 20 lessons across five subjects. Mathematics 5, Urdu 4, English 4, General
  Science 5, Social Studies 2. Islamiat and Ethics are left out (reasons in §3).
- **Open review flags in the set: 43** of the 364 in `review_flags.csv`. By lane: subject expert
  27, language editor 8, instructional designer 5, accessibility specialist 3, AI-safety reviewer 0,
  scholar 0, safeguarding 0.
- **No lesson in the set** has a bespoke widget activity, is mentor-mediated, has a flag that blocks
  release until audio exists, needs a scholar, or needs the safeguarding reviewer.
- **Every lesson in the set** still lacks its diagrams with alt text, its recorded Urdu audio and its
  offline package. The Studio validator blocks `:submit` on all 139 drafts until `visual_concepts`
  and `offline_package` exist ([ingestion report](../INGESTION_REPORT.md), "Submission blockers").
- **Reviewer effort (estimate):** about 9 to 13 reviewer-hours per lesson for the five Studio
  stages, plus illustration and voice recording (§6.3). This is an estimate, not a measurement.

### Owner decision needed first

The [review plan](REVIEW_PLAN.md) §2 recommends finishing **all 31 Mathematics lessons first**,
because Phase B acceptance needs one complete subject published with all 9 gates green. This
proposal instead spreads 20 lessons across five subjects so the pilot can show a cross-subject
school day. **No subject is complete under this proposal**, so Phase B would not be met by it. The
owner chooses one:

| Option | What it gives | What it costs |
| --- | --- | --- |
| A. This cross-subject set (20 lessons) | Pilot learners meet five subjects; the lowest-flag lessons go first | Phase B not met; five subject experts and an Urdu and an English editor needed at once |
| B. Review plan's Mathematics-first order | Phase B met when all 31 Mathematics lessons publish | 13 Mathematics activities are bespoke widgets with no runtime; the instructional designer must decide each one |
| C. Both, in sequence | Option A for the pilot, Option B continuing in parallel | Most reviewer hours |

## 2. How the set was chosen

The rules, in order:

1. **Prerequisite-closed.** Every lesson's prerequisites from `spine.json` are either in the set or
   it is a root. A pilot learner never meets a lesson whose prerequisite is unreviewed.
2. **No hard blockers beyond the common ones.** Excluded: the 21 lessons with a bespoke widget
   activity, the 23 mentor-mediated lessons, the 3 lessons whose release waits for recorded audio,
   and all 32 Islamiat and Ethics lessons.
3. **Fewest flags, then whole units.** Among the rest, lessons with the fewest open flags, keeping
   whole strands so a unit check is meaningful: Mathematics unit 1 (all four lessons) and Science
   unit 1 (all five lessons).
4. **Start from exemplars.** Each subject's chain starts at an exemplar ★ lesson where one exists,
   because exemplars set the vocabulary and house style ([review plan](REVIEW_PLAN.md) §3).

| Subject | Lessons | Open flags | Flags per lesson | Units covered | Chain |
| --- | --- | --- | --- | --- | --- |
| Mathematics | 5 | 10 | 2.0 | `MATH-G4-U1` complete; `MATH-G4-U5` first lesson | NB-01 → NB-02 → NB-03 → NB-04; FR-01 (root) |
| Urdu | 4 | 9 | 2.3 | `URD-G4-U1` (2 of 3), `URD-G4-U2` (2 of 3) | RD-01 → RD-02; RD-01 → RD-03 → RD-04 |
| English | 4 | 8 | 2.0 | `ENG-G4-U4` (4 of 5) | GR-01 → GR-02 → GR-03; GR-01 → GR-04 |
| General Science | 5 | 11 | 2.2 | `SCI-G4-U1` complete | LIV-01 → LIV-02 → LIV-05; LIV-01 → LIV-03 → LIV-04 |
| Social Studies | 2 | 5 | 2.5 | `SOC-G4-U4` (2 of 4) | ECO-01 → ECO-02 |
| **Total** | **20** | **43** | **2.15** | | |

For comparison, all 139 drafts average 2.6 flags per lesson.

Left out on purpose:

- **Urdu VO-01, RD-05; English GR-05:** VO-01's activity needs the future widget runtime (its flag F3);
  RD-05 and GR-05 are mentor-mediated.
- **Mathematics units 2 to 4, 8 and parts of 5 and 6:** they carry 13 widget activities, and
  ME-01 to ME-03 and AS-04 depend on widget lessons.
- **Mathematics unit 7 (GE-01 to GE-04):** possible, but GE-01's worked example is an author
  instruction, not a script, and must be rewritten in `GRADE4_MATH_CURRICULUM.md` first
  ([reviewer guide](../ai-drafts/README.md)).
- **Most of Social Studies:** the highest flag density (3.2 per lesson) and 6 widget activities.

## 3. Islamiat and Ethics: not included

They are left out of this pilot set. Including them would add review load that the pilot does not
need to prove the platform:

- **Islamiat (16 lessons):** every lesson needs a qualified scholar at the subject-expert stage, and
  seven scripture placeholders must be filled by that scholar
  ([reviewer checklists](REVIEWER_CHECKLISTS.md), scholar addendum). That is an extra specialist
  role, plus the sensitivity of religious content delivered by software.
- **Ethics (16 lessons):** eight lessons (HON-03, HON-04, KIN-03, KIN-04, RES-02, RES-04, REP-01,
  REP-04) need the safeguarding reviewer. The safeguarding gate itself (M-Safe) is not closed
  ([safeguarding approval package](../../../docs/safeguarding/SAFEGUARDING_APPROVAL_PACKAGE.md)).
  The other eight Ethics lessons are low-risk, but Ethics and Islamiat form one Studio subject
  (`islamiat_ethics`), so neither is complete without the other.
- Islamiat is a required subject for Pakistani learners on the exam routes
  ([accreditation pathways](../../../docs/decisions/ACCREDITATION_PATHWAYS.md), I-14). Leaving it out
  of the pilot does not remove it from the curriculum. It is the next set to review once a scholar
  is engaged and M-Safe is signed.

If the owner wants Ethics in the pilot anyway, the least-loaded choice is the five Ethics lessons
with no safeguarding flag and two flags each: KIN-01, KIN-02, RES-01, REP-02, REP-03. They would still need
the AI-safety stage and should be approved only after M-Safe.

## 4. Work needed before review can start

These are author tasks, not review decisions. They come from the
[reviewer guide](../ai-drafts/README.md) and the [review plan](REVIEW_PLAN.md) §4.

1. **Fix the human source errors that touch this set.** `MATH-G4-NB-03`: the wording of
   `m-bigger-number-more-digits-always` is the reverse of the error its correction fixes (NB-03 F1).
   This is a fix in `GRADE4_MATH_CURRICULUM.md` §4, followed by a re-run of the ingest.
2. **Write the missing language side of one-language list fields.** In Mathematics, `hints` are
   Urdu only in 27 lessons and `homework` is English only in 30 (review plan §2). `ENG-G4-GR-03`'s
   hints are Urdu only. A person writes the missing side; the AI drafts do not fill list fields.
3. **Order the assets** in §5 for all 20 lessons: diagrams with alt text, Urdu audio scripts, recorded
   audio with captions, and offline packages.
4. **Staff the roles** in §6 and give each reviewer the provenance check in the
   [reviewer checklists](REVIEWER_CHECKLISTS.md) §0.

Review then runs in the two passes of the [review plan](REVIEW_PLAN.md) §1: Pass A (content
pre-review against the flags, recording decisions in a copy of `review_flags.csv`) can start as soon
as reviewers exist. Pass B (the five Studio stages) can start for a lesson only after its assets exist.

## 5. The 20 lessons

Lessons are listed in review order: subject, then prerequisite order. Flags are quoted exactly from
[`review_flags.csv`](review_flags.csv). "Missing assets" quotes the draft's English
`accessibility_notes`, which say which diagrams and alt text are still to be made. The Urdu string
count is a lower bound for audio segments: it counts only the Urdu learner-facing strings in the AI
draft file. The [audio script guide](../../../AUDIO_SCRIPT_GUIDE.md) §8 plans 12 to 25 segments per
lesson. No per-lesson Urdu audio script exists in the repository for any lesson; the guide has one
four-segment example for `MATH-G4-NB-01` (§2).

Every lesson needs all five Studio stages, in order, by five different people, none of them its
author: `subject_expert` → `instructional_designer` → `a11y_specialist` → `language_editor` →
`safety_officer`. Mathematics reviewers also use [CONTENT_QA_CHECKLIST.md](../../../CONTENT_QA_CHECKLIST.md).

### `MATH-G4-NB-01` — Read & write numbers

| Field | Value |
| --- | --- |
| Draft title | Read & write numbers |
| Unit | `MATH-G4-U1` |
| Prerequisites | none (root) |
| Notes | exemplar ★; 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: the doc's worked-example script says 'we read the number from the right'; the draft says places are found from the right but the number is said from the left; confirm wording
- F2 [`language_editor`]: language editor: check Urdu number names (چھپن، بیالیس، ننانوے، چونتیس) and whether 'دو ہزار پانچ' or 'دو ہزار اور پانچ' is house style

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): The place-value chart and word/number cards are still to be made; their alt text should read each place name and digit. Urdu audio is not yet recorded; clear spoken number names are essential here. Alternative to the drag activity: for each number name, tap one of three figures.
- Urdu audio script: **not written**. The AI draft holds 20 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 1, summary 1, worked-step 7); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (1), Urdu/English language editor (1).

### `MATH-G4-NB-02` — Place value

| Field | Value |
| --- | --- |
| Draft title | Place value |
| Unit | `MATH-G4-U1` |
| Prerequisites | `MATH-G4-NB-01` |
| Notes | 20 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 3 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: confirm Urdu place names (اکائی، دہائی، سو، ہزار، دس ہزار) match the NCP Grade 4 terms
- F2 [`language_editor`]: language editor: confirm Urdu numerals are the house style for learner-facing Urdu text
- F3 [`language_editor`]: Urdu terminology: the activity cards/labels added for the interaction contract were written by AI (some only existed in English in the old answer key); confirm the Urdu wording

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): The place-value chart is still to be made; its alt text should read each column name and digit. Urdu audio is not yet recorded. Alternative to the drag activity: choose the place name for each digit.
- Urdu audio script: **not written**. The AI draft holds 19 Urdu learner-facing strings to segment (explanation 1, item-stem 8, misconception-correction 2, summary 1, worked-step 7); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: Urdu/English language editor (2), subject expert (1).

### `MATH-G4-NB-03` — Compare & order

| Field | Value |
| --- | --- |
| Draft title | Compare & order |
| Unit | `MATH-G4-U1` |
| Prerequisites | `MATH-G4-NB-02` |
| Notes | 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: m-bigger-number-more-digits-always is worded as 'more digits always means bigger', but its correction (count digits first) targets the opposite error of judging by the first digit; the draft tags that first-digit error with this id; confirm
- F2 [`a11y_specialist`]: rendering: check that > and < are not mirrored by bidi inside Urdu (RTL) text

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): The number cards and place-value chart are still to be made; alt text should read each number and say the sign in words (e.g. "is greater than"). Urdu audio is not yet recorded. Alternative to dragging: tap the smallest number first, then the next.
- Urdu audio script: **not written**. The AI draft holds 20 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 1, summary 1, worked-step 7); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (1), accessibility specialist (1).

### `MATH-G4-NB-04` — Rounding

| Field | Value |
| --- | --- |
| Draft title | Rounding |
| Unit | `MATH-G4-U1` |
| Prerequisites | `MATH-G4-NB-03` |
| Notes | 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: the misconception library has no rounding id (the doc suggests m-round-wrong-place 'if observed'); items are untagged and the two misconceptions are new wording
- F2 [`subject_expert`]: subject expert: confirm 'exactly 5 rounds up' matches the convention taught in Pakistani Grade 4 classrooms

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): The number-line picture is still to be made; its alt text should read both end numbers and the marked number. Urdu audio is not yet recorded. Alternative to the tap activity: choose between two buttons, "80" and "90".
- Urdu audio script: **not written**. The AI draft holds 21 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 2, summary 1, worked-step 7); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (2).

### `MATH-G4-FR-01` — Introduction to fractions

| Field | Value |
| --- | --- |
| Draft title | Introduction to fractions |
| Unit | `MATH-G4-U5` |
| Prerequisites | none (root) |
| Notes | exemplar ★; 20 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 1 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`a11y_specialist`]: accessibility specialist: confirm the alt text and the non-colour shading once the image exists

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): The circle image is still to be made; its alt text should read: a circle in four equal parts, one part shaded. Urdu audio is not yet recorded. Every activity works by tapping to choose; no dragging is needed. Shaded parts should also carry a pattern, not colour alone, for colour-blind learners.
- Urdu audio script: **not written**. The AI draft file for this lesson holds only `accessibility_notes` and its flag. The lesson's content is the human-authored fixture `vertical_slice/fractions_lesson.py`, imported by the ingest. The fixture's audio pointer (`audio/ur/fractions.mp3`) is not imported, because no audio file exists in the repository ([ingestion report](../INGESTION_REPORT.md), "What the ingest carries").
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: accessibility specialist (1).

### `URD-G4-RD-01` — Read a short age-appropriate Urdu text aloud with accuracy and expression

| Field | Value |
| --- | --- |
| Draft title | Reading aloud smoothly |
| Unit | `URD-G4-U1` |
| Prerequisites | none (root) |
| Notes | exemplar ★; 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 3 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: confirm punctuation names used here (ختمہ، سکتہ، سوالیہ نشان، ندائیہ نشان، رابطہ) match the Grade 4 school terms
- F2 [`instructional_designer`]: mentor team: the oral part has no recording feature yet; confirm the live mentor check is workable
- F3 [`instructional_designer`]: interaction contract: a1-tap-pauses (tap marks in the passage) is now a sort of mark and word cards into 'pause here' / 'do not pause'; confirm, and use a text-tap widget later

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): The story picture is still to be made; alt text: two children and a paper boat in a lane after rain. Urdu audio for instructions is not yet recorded. Alternative to the tap activity: the child reads each sentence and says which mark ends it. A child who cannot speak can show fluency by choosing marks or signing; the mentor decides.
- Urdu audio script: **not written**. The AI draft holds 22 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 9, misconception-correction 2, summary 1, worked-step 7); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: instructional designer (educational QA) (2), subject expert (1).

### `URD-G4-RD-02` — Decode less-familiar words using letter–sound patterns

| Field | Value |
| --- | --- |
| Draft title | Reading new words in parts |
| Unit | `URD-G4-U1` |
| Prerequisites | `URD-G4-RD-01` |
| Notes | 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`language_editor`]: language editor: confirm the syllable splits (مُ+سا+فر، کھِ+لا+ڑی، ٹَ+ما+ٹر) follow school practice
- F2 [`subject_expert`]: subject expert: 'بارہ سنگھا' in the challenge; confirm it is suitable or swap for a more common word

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): The colour-coded word-parts picture is still to be made; alt text should read each part separately. Urdu audio for the words is not yet recorded. Alternative to the drag ordering activity: choose 1, 2 for each part.
- Urdu audio script: **not written**. The AI draft holds 23 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 9, misconception-correction 2, summary 1, worked-step 8); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: Urdu/English language editor (1), subject expert (1).

### `URD-G4-RD-03` — Answer literal questions about a short read passage

| Field | Value |
| --- | --- |
| Draft title | Answering questions about a passage |
| Unit | `URD-G4-U2` |
| Prerequisites | `URD-G4-RD-01` |
| Notes | exemplar ★; 20 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: the passage is new original writing; check level, the word 'چھجا' (awning) and the regional naturalness of 'اتوار کا بازار'
- F2 [`instructional_designer`]: assessment: the passage is repeated in every item stem so each item stands alone; confirm the player shows it once instead

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): The passage deliberately has no audio, because reading itself is being measured. Urdu audio for instructions and feedback is not yet recorded. The bazaar picture is still to be made; alt text: mother and daughter under a shop awning in the rain. Alternative to the tap activity: choose the right sentence from three. For a blind or low-vision child the mentor decides on large print or Braille; audio would change what is measured.
- Urdu audio script: **not written**. The AI draft holds 13 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 1, summary 1); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (1), instructional designer (educational QA) (1).

### `URD-G4-RD-04` — Identify the main idea + sequence of events

| Field | Value |
| --- | --- |
| Draft title | Main idea and order of events |
| Unit | `URD-G4-U2` |
| Prerequisites | `URD-G4-RD-03` |
| Notes | 20 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: check that 'مرکزی خیال' and 'ترتیب' are the terms used in Grade 4 Urdu classes
- F2 [`instructional_designer`]: assessment: passage repeated in each stem so items stand alone; confirm the player shows it once

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): The passage deliberately has no audio, because reading is being measured. Urdu audio for instructions is not yet recorded. A four-step planting picture is still to be made, with alt text for each step. Alternative to the drag ordering activity: choose 1, 2, 3, 4 next to each event.
- Urdu audio script: **not written**. The AI draft holds 22 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 2, summary 1, worked-step 8); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (1), instructional designer (educational QA) (1).

### `ENG-G4-GR-01` — Identify nouns, verbs, adjectives

| Field | Value |
| --- | --- |
| Draft title | Naming, Doing and Describing Words |
| Unit | `ENG-G4-U4` |
| Prerequisites | none (root) |
| Notes | exemplar ★; 16 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 1 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: confirm the Urdu grammar terms اسم، فعل، صفت are used in the learners' Urdu lessons

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Urdu/English audio for words and instructions is not yet recorded. The three-box picture and its alt text are still to be made. Alternative to the drag activity: choose 'noun', 'verb' or 'adjective' next to each word. Boxes must be labelled by name, not by colour alone.
- Urdu audio script: **not written**. The AI draft holds 15 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 6, misconception-correction 2, summary 1, worked-step 3); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (1).

### `ENG-G4-GR-02` — Use singular/plural + articles (a/an/the)

| Field | Value |
| --- | --- |
| Draft title | One or Many, and a / an / the |
| Unit | `ENG-G4-U4` |
| Prerequisites | `ENG-G4-GR-01` |
| Notes | 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: confirm the Urdu term for articles (آرٹیکل) and for vowel sounds (حرفِ علت) used with Grade 4 learners
- F2 [`subject_expert`]: check that sound-spelling exceptions (an hour, a uniform) are deliberately left out of this lesson

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Hearing words matters for a/an, but English audio is not yet recorded. Pictures of the objects and their alt text are still to be made. Alternative to the drag activity: choose 'a' or 'an' next to each word. A child with hearing difficulty can use the first letter here, since all words in this lesson are regular.
- Urdu audio script: **not written**. The AI draft holds 20 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 2, summary 1, worked-step 6); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (2).

### `ENG-G4-GR-03` — Use simple present/past/future correctly

| Field | Value |
| --- | --- |
| Draft title | Today, Yesterday and Tomorrow |
| Unit | `ENG-G4-U4` |
| Prerequisites | `ENG-G4-GR-02` |
| Notes | 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 3 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`language_editor`]: human exemplar fields (worked example, hints, misconception, homework, notes) come from ENGLISH.md §3; check the AI translations of the one-language fields
- F2 [`subject_expert`]: the human worked example has a single step; consider adding a second worked example for a 'developing' lesson
- F3 [`subject_expert`]: irregular past forms (did, went) appear only once (p4); confirm that is acceptable at this stage

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Urdu/English audio for instructions and examples is not yet recorded. The timeline picture (yesterday, today, tomorrow) and its alt text are still to be made. Alternative to the drag activity: choose 'present', 'past' or 'future' next to each sentence.
- Urdu audio script: **not written**. The AI draft holds 14 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 1, summary 1, worked-step 1); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (2), Urdu/English language editor (1).

### `ENG-G4-GR-04` — Use capital letters + full stops correctly

| Field | Value |
| --- | --- |
| Draft title | Capital Letters and Full Stops |
| Unit | `ENG-G4-U4` |
| Prerequisites | `ENG-G4-GR-01` |
| Notes | 14 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: check 'the river indus' item: the answer key capitalises Indus only (not river); confirm house style for 'River Indus'
- F2 [`instructional_designer`]: interaction contract: a1-tap-capitals is now a sort (needs a capital / stays small); the key keeps 'river' small in 'the river indus', confirm

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Urdu/English audio for instructions is not yet recorded. The capital/small letters picture and its alt text are still to be made. Alternative to tapping words: choose 'capital' or 'small' next to each word. Show letters in a large size for children with low vision.
- Urdu audio script: **not written**. The AI draft holds 16 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 6, misconception-correction 2, summary 1, worked-step 4); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (1), instructional designer (educational QA) (1).

### `SCI-G4-LIV-01` — Distinguish living from non-living by their characteristics

| Field | Value |
| --- | --- |
| Draft title | Living and non-living things |
| Unit | `SCI-G4-U1` |
| Prerequisites | none (root) |
| Notes | exemplar ★; 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: the human worked example says living things 'move'; plants move only slowly (turning to light) — confirm this wording is acceptable
- F2 [`language_editor`]: language editor: Urdu translations of the English-only human fields (misconception, homework, notes) are AI-written; human English kept verbatim

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Urdu audio is not yet recorded; Science is audio-first, so this is the first need. Pictures of the living and non-living things, with alt text, are still to be made. Alternative to the drag activity: tap a "living" or "non-living" button for each thing.
- Urdu audio script: **not written**. The AI draft holds 13 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 1, summary 1); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (1), Urdu/English language editor (1).

### `SCI-G4-LIV-02` — Identify major parts of a plant + their functions

| Field | Value |
| --- | --- |
| Draft title | Parts of a plant and their jobs |
| Unit | `SCI-G4-U1` |
| Prerequisites | `SCI-G4-LIV-01` |
| Notes | 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 3 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: confirm the level is right — leaves make food from sunlight, air and water, with no mention of minerals or photosynthesis
- F2 [`subject_expert`]: subject expert: the potato-is-a-stem correction is accurate but may be too advanced; keep or drop
- F3 [`language_editor`]: Urdu terminology: the activity cards/labels added for the interaction contract were written by AI (some only existed in English in the old answer key); confirm the Urdu wording

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Urdu audio is not yet recorded; Science is audio-first, so this is the first need. The labelled mustard-plant diagram and its alt text (each part's name and position) are still to be made. Alternative to dragging labels: choose the name for each marked part.
- Urdu audio script: **not written**. The AI draft holds 21 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 9, misconception-correction 2, summary 1, worked-step 6); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (2), Urdu/English language editor (1).

### `SCI-G4-LIV-03` — Describe basic needs of plants + animals

| Field | Value |
| --- | --- |
| Draft title | What plants and animals need |
| Unit | `SCI-G4-U1` |
| Prerequisites | `SCI-G4-LIV-01` |
| Notes | 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: confirm 'plants need air' is acceptable without explaining which gases
- F2 [`subject_expert`]: subject expert: the dark-cupboard example is a thought experiment only; check no learner is asked to harm a plant

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Urdu audio is not yet recorded; Science is audio-first, so this is the first need. The plant-and-animal needs picture and its alt text are still to be made. Alternative to the sort activity: tap 'plant', 'animal' or 'both' for each need.
- Urdu audio script: **not written**. The AI draft holds 20 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 2, summary 1, worked-step 6); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (2).

### `SCI-G4-LIV-04` — Group animals by simple features (habitat/diet)

| Field | Value |
| --- | --- |
| Draft title | Grouping animals |
| Unit | `SCI-G4-U1` |
| Prerequisites | `SCI-G4-LIV-03` |
| Notes | 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: confirm Urdu terms مسکن، سبزی خور، گوشت خور، ہمہ خور match the provincial Grade 4 textbooks
- F2 [`subject_expert`]: subject expert: river turtles placed in 'land and water' — confirm this grouping suits the species meant

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Urdu audio is not yet recorded; Science is audio-first, so this is the first need. Animal pictures, the three habitat boxes and their alt text are still to be made. Alternative to dragging: tap 'land', 'water' or 'both' for each animal.
- Urdu audio script: **not written**. The AI draft holds 20 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 2, summary 1, worked-step 6); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (2).

### `SCI-G4-LIV-05` — Describe a simple life cycle (plant/insect)

| Field | Value |
| --- | --- |
| Draft title | Life cycles |
| Unit | `SCI-G4-U1` |
| Prerequisites | `SCI-G4-LIV-02` |
| Notes | 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: confirm 'پیوپا' is the Urdu term in Grade 4 books (some use کویا or خول)
- F2 [`subject_expert`]: subject expert: a mango tree takes years to fruit — check the worked example's 'several years' wording

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Urdu audio is not yet recorded; Science is audio-first, so this is the first need. The plant and butterfly cycle diagrams (with arrows) and their alt text are still to be made. Alternative to dragging cards: choose 'first, second, third, fourth' for each card.
- Urdu audio script: **not written**. The AI draft holds 21 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 2, summary 1, worked-step 7); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (2).

### `SOC-G4-ECO-01` — Distinguish needs from wants

| Field | Value |
| --- | --- |
| Draft title | Needs and wants |
| Unit | `SOC-G4-U4` |
| Prerequisites | none (root) |
| Notes | exemplar ★; 16 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 3 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`language_editor`]: human fields (hints, misconception, homework, parent and mentor notes) are kept verbatim on their authored side; the Urdu or English side of each is an AI translation to check
- F2 [`subject_expert`]: 'storybook' is sorted as a want while education is a need; confirm the subject expert agrees, or replace it with a clearer want
- F3 [`subject_expert`]: the winter sweater is a need only in cold weather; confirm this context-dependent item is suitable for an intro lesson

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Item pictures (water, roti, toy, sweets, sweater, book) are still to be made; each alt text should name the item. Urdu audio is not yet recorded. Alternative to the drag activity: tap a 'need' or 'want' button for each item.
- Urdu audio script: **not written**. The AI draft holds 12 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 7, misconception-correction 1, summary 1); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (2), Urdu/English language editor (1).

### `SOC-G4-ECO-02` — Describe common jobs + the goods/services they provide

| Field | Value |
| --- | --- |
| Draft title | Jobs, goods and services |
| Unit | `SOC-G4-U4` |
| Prerequisites | `SOC-G4-ECO-01` |
| Notes | 18 min |
| Current status | `ai-draft-unreviewed` (Studio state `draft`, AI first draft, unreviewed) |
| Open review flags | 2 |

Open review flags (verbatim from `review_flags.csv`):

- F1 [`subject_expert`]: subject expert: confirm 'اشیاء' and 'خدمات' are the Grade 4 Urdu terms for goods and services
- F2 [`a11y_specialist`]: challenge item uses '←' arrows inside Urdu text; check the arrow direction renders correctly right-to-left

Missing assets:

- Diagrams and alt text (from the draft's `accessibility_notes`): Pictures for the job and goods cards are still to be made; each alt text should describe the job and the work. Urdu audio is not yet recorded. Alternative to the sorting activity: tap a 'goods' or 'service' button for each card.
- Urdu audio script: **not written**. The AI draft holds 20 Urdu learner-facing strings to segment (explanation 1, hint 2, item-stem 8, misconception-correction 2, summary 1, worked-step 6); human-authored fields imported from the design documents add more.
- Offline package: not built (Studio submission blocker).

Reviewers: all five Studio stages (subject expert, instructional designer, accessibility specialist, language editor, AI-safety reviewer), plus illustrator and Urdu voice talent. Flags route first to: subject expert (1), accessibility specialist (1).

## 6. Reviewer roles

None of these people is engaged. The requests for quotes are in
[EXTERNAL_ENGAGEMENT_REQUESTS.md](../../../docs/pilot/EXTERNAL_ENGAGEMENT_REQUESTS.md) §6.

### 6.1 Who is needed for this set

| Role | Studio role | How many for this set | Lessons |
| --- | --- | --- | --- |
| Subject expert, Mathematics | `subject_expert` | 1 | 5 |
| Subject expert, Urdu | `subject_expert` | 1 | 4 |
| Subject expert, English | `subject_expert` | 1 | 4 |
| Subject expert, General Science | `subject_expert` | 1 | 5 |
| Subject expert, Social Studies | `subject_expert` | 1 | 2 |
| Educational QA / instructional designer | `instructional_designer` | 1 | 20 |
| Accessibility specialist | `a11y_specialist` | 1 | 20 |
| Urdu language editor (with English) | `language_editor` | 1, or 2 if no single editor covers both languages well | 20 |
| AI-safety reviewer | `safety_officer` | 1 | 20 |
| Illustrator | none (delivers assets to the subject author) | 1 | 20 |
| Urdu voice talent | none (delivers assets to the subject author) | 1 to 2 (one consistent narrator preferred) | 20 |
| Subject author (makes the fixes) | `subject_author` | at least 1 | 20 |
| Islamiat scholar | `subject_expert` (scholar) | 0 for this set | 0 |
| Safeguarding reviewer for Ethics | with `safety_officer` | 0 for this set | 0 |

One person may hold more than one role across different lessons, but the Studio refuses an approval
from anyone who authored or edited that lesson, and each lesson needs five different people for its
five stages ([reviewer checklists](REVIEWER_CHECKLISTS.md)). A subject author who fixes a lesson
cannot then review it.

### 6.2 Qualifications and per-lesson deliverables

Every reviewer's per-lesson deliverables include these three items. They are not repeated in each row:

1. **A stage decision in the Studio review workflow**: approve, or request changes, recorded by the
   reviewer's own staff account at their stage ([authoring workflow](../../../docs/10-curriculum-studio/AUTHORING_WORKFLOW.md)).
   The note follows the format `Flags: F1 resolved, F3 resolved; Checklist: pass; Sources: …`, with
   staff ids only. This decision is the signature. Nothing outside the Studio counts.
2. **A resolution for every flag in their lane**: in Pass A, the `reviewer`, `decision`, `date` and
   `studio_note` columns of a working copy of [`review_flags.csv`](review_flags.csv) (never the
   committed file, which is generated). In Pass B, the same resolutions cited in the Studio note.
3. **The provenance check** in [reviewer checklists](REVIEWER_CHECKLISTS.md) §0, confirmed.

| Role | Qualifications (required) | Further per-lesson deliverables |
| --- | --- | --- |
| Subject expert (one per subject) | Degree in the subject or in primary education; at least three years teaching Grades 3 to 5 in Pakistan; working knowledge of the National Curriculum of Pakistan Grade 4 outcomes and the Urdu school terms in provincial and federal Grade 4 textbooks (most flags in this set ask "is this the Grade 4 term?"). English: primary ESL experience. Urdu: Urdu-medium primary experience. | Checklist §1 completed; every item and answer key worked; a written correction for each factual or terminology error, for the subject author to apply |
| Educational QA / instructional designer | Instructional design for primary learners, preferably mastery-based digital lessons; item writing; able to judge age-appropriateness for 9 to 10 year olds in poor, rural and disabled households | Checklist §2 completed; decision on any activity converted for the interaction contract (flags such as `URD-G4-RD-01` F3, `ENG-G4-GR-04` F2); confirmation that the lesson works with no teacher present |
| Accessibility specialist | Professional WCAG 2.2 AA auditing; Urdu right-to-left rendering; TalkBack on a low-end Android phone; ideally lived experience of assistive technology | Checklist §3 completed in Pass B on a real device: every diagram's alt text checked in both languages; every audio segment and caption heard and checked; RTL symbols (`<`, `>`, arrows) checked |
| Urdu language editor (with English) | Native Urdu; experience editing children's Urdu in a simple spoken register; strong English for checking the English side and AI translations; knows NCP Grade 4 terminology | Checklist §4 completed; both language sides edited; the Urdu audio script for the lesson checked before recording ([audio script guide](../../../AUDIO_SCRIPT_GUIDE.md) §7 step 3); captions checked against the recording |
| AI-safety reviewer | Child online-safety or content-safety review experience; knows the [AI teaching standard](../../../docs/10-curriculum-studio/AI_TEACHING_STANDARD.md) and the [child-safety framework](../../../docs/03-security-privacy/15-child-safety-framework.md); safeguarding-vetted | Checklist §5 completed: no request for personal information, no frightening or shaming content, safe home activities, a non-empty `forbidden_behaviours` and `escalation_rules` in `ai_teaching_object` |
| Islamiat scholar (only if Islamiat is added) | Recognised religious scholarship; experience teaching children; acceptable across Pakistan's schools of thought (the owner decides how) | Scholar addendum in the checklists; the scripture placeholders filled from a named edition |
| Safeguarding reviewer (only if the 8 Ethics lessons are added) | Designated safeguarding lead or child-protection professional | Safeguarding addendum in the checklists, signed alongside the AI-safety stage |
| Illustrator | Children's educational illustration; clear labelled diagrams; colour-independent shading (patterns or labels); Pakistani everyday contexts; original work only, never traced or scanned | Every diagram the lesson's `accessibility_notes` lists, as an editable source file and a low-bandwidth export; a draft alt text (Urdu and English) for the accessibility specialist to check; written assignment or licence of the work to Taleem; a provenance note that the work is original |
| Urdu voice talent | Native Urdu speaker; clear standard Pakistani pronunciation; warm, unhurried delivery for children; can record to the guide's quality in a quiet room | Every segment of the approved Urdu audio script recorded to [audio script guide](../../../AUDIO_SCRIPT_GUIDE.md) §1 and §4 (MP3 44.1 kHz mono, 64–96 kbps, naming `audio/{locale}/{lesson_slug}/{role}-{order}.mp3`, trimmed silence, normalised loudness); retakes the language editor asks for; consent in writing for the use of the voice; a record of narrator, date and script version per asset. Captions (`.vtt`) and measured durations are made in post-production, by the talent's studio or by Taleem |

### 6.3 Effort per lesson (ESTIMATE)

**These are estimates, not measurements.** The repository holds no record of how long any review
takes, because no human review has happened. The basis for each figure is stated. Replace them with
measured times after the first three lessons.

Basis common to every row: a lesson in this set is 14 to 20 minutes of learner time (`spine.json`
`duration_min`), up to 20 drafted fields in two languages, 12 to 23 Urdu learner-facing strings in the
draft (FR-01's content is a human-authored fixture), and on average 2.15 open flags.

| Role | Hours per lesson (estimate) | Basis |
| --- | --- | --- |
| Subject expert | 2 to 3 | Read the whole bilingual lesson; work every item and answer key (activities, practice, challenge, homework); resolve about 1.4 flags in this lane; provenance check |
| Instructional designer | 1.5 to 2.5 | Checklist §2 (8 checks); about 0.25 flags per lesson in this lane; play the lesson end to end in the learner preview |
| Accessibility specialist | 1.5 to 2.5 | Pass B on a device: listen to every audio segment (12 to 25 per lesson, audio script guide §8) with captions, check each diagram's alt text in two languages, check RTL |
| Language editor | 3 to 4 | Edit both language sides; check the AI-translated fields; check the Urdu audio script before recording and the captions after |
| AI-safety reviewer | 0.75 to 1.25 | Checklist §5; no AI-safety flags in this set; check `ai_teaching_object` and home activities |
| **Five Studio stages together** | **about 9 to 13** | Sum of the rows above |
| Re-review after "request changes" | add 25% to the stage that returns it | Assumption: about one return per lesson in the first unit of each subject |
| Urdu audio script writing (subject author) | 2 to 3 | Write 12 to 25 spoken segments from the teaching strings, segment and tag them (audio script guide §6 and §7, steps 1 and 2) |
| Illustrator | 2 to 6 | One to three diagrams per lesson, from the `accessibility_notes` lists in §5 |
| Urdu voice talent | 1.5 to 3 | 12 to 25 short segments at 80 to 110 words a minute, with retakes |
| Audio post-production | 1 to 2 | Trim, normalise, export MP3 and `.vtt`, fill measured durations (audio script guide §7 step 5 and 6) |

For the 20-lesson set this is about 180 to 260 reviewer-hours for the five stages, plus 40 to 60
hours of script writing, 40 to 120 illustrator hours and 50 to 100 hours of recording and
post-production. Calendar time depends on how many lessons each reviewer takes per week, which is
not known. No cost is given here; see the [engagement requests](../../../docs/pilot/EXTERNAL_ENGAGEMENT_REQUESTS.md)
(every cost there is "quote required").

## 7. Status of all 139 drafts

Generated on 2026-12-12 from [`spine.json`](../spine.json) and [`review_flags.csv`](review_flags.csv)
by a throwaway script that is not part of the repository. Order is the spine order. Every draft has
the same status: `ai-draft-unreviewed`, Studio state `draft`, no stage approved. If the drafts change,
the [review tracker](REVIEW_TRACKER.md) is the maintained source; this table is a snapshot.

Totals: 139 drafts, 364 open flags, 20 proposed for the pilot (43 flags).

| # | Code | Subject | Status | Open flags | In pilot |
| --- | --- | --- | --- | --- | --- |
| 1 | `MATH-G4-NB-01` | Mathematics | `ai-draft-unreviewed` | 2 | **yes** |
| 2 | `MATH-G4-NB-02` | Mathematics | `ai-draft-unreviewed` | 3 | **yes** |
| 3 | `MATH-G4-NB-03` | Mathematics | `ai-draft-unreviewed` | 2 | **yes** |
| 4 | `MATH-G4-NB-04` | Mathematics | `ai-draft-unreviewed` | 2 | **yes** |
| 5 | `MATH-G4-AS-01` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 6 | `MATH-G4-AS-02` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 7 | `MATH-G4-AS-03` | Mathematics | `ai-draft-unreviewed` | 2 | no |
| 8 | `MATH-G4-AS-04` | Mathematics | `ai-draft-unreviewed` | 2 | no |
| 9 | `MATH-G4-ML-01` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 10 | `MATH-G4-ML-02` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 11 | `MATH-G4-ML-03` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 12 | `MATH-G4-ML-04` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 13 | `MATH-G4-DV-01` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 14 | `MATH-G4-DV-02` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 15 | `MATH-G4-DV-03` | Mathematics | `ai-draft-unreviewed` | 2 | no |
| 16 | `MATH-G4-DV-04` | Mathematics | `ai-draft-unreviewed` | 2 | no |
| 17 | `MATH-G4-FR-01` | Mathematics | `ai-draft-unreviewed` | 1 | **yes** |
| 18 | `MATH-G4-FR-02` | Mathematics | `ai-draft-unreviewed` | 4 | no |
| 19 | `MATH-G4-FR-03` | Mathematics | `ai-draft-unreviewed` | 2 | no |
| 20 | `MATH-G4-FR-04` | Mathematics | `ai-draft-unreviewed` | 2 | no |
| 21 | `MATH-G4-FR-05` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 22 | `MATH-G4-ME-01` | Mathematics | `ai-draft-unreviewed` | 2 | no |
| 23 | `MATH-G4-ME-02` | Mathematics | `ai-draft-unreviewed` | 2 | no |
| 24 | `MATH-G4-ME-03` | Mathematics | `ai-draft-unreviewed` | 2 | no |
| 25 | `MATH-G4-ME-04` | Mathematics | `ai-draft-unreviewed` | 4 | no |
| 26 | `MATH-G4-GE-01` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 27 | `MATH-G4-GE-02` | Mathematics | `ai-draft-unreviewed` | 2 | no |
| 28 | `MATH-G4-GE-03` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 29 | `MATH-G4-GE-04` | Mathematics | `ai-draft-unreviewed` | 4 | no |
| 30 | `MATH-G4-DA-01` | Mathematics | `ai-draft-unreviewed` | 4 | no |
| 31 | `MATH-G4-DA-02` | Mathematics | `ai-draft-unreviewed` | 3 | no |
| 32 | `URD-G4-RD-01` | Urdu | `ai-draft-unreviewed` | 3 | **yes** |
| 33 | `URD-G4-RD-02` | Urdu | `ai-draft-unreviewed` | 2 | **yes** |
| 34 | `URD-G4-VO-01` | Urdu | `ai-draft-unreviewed` | 3 | no |
| 35 | `URD-G4-RD-03` | Urdu | `ai-draft-unreviewed` | 2 | **yes** |
| 36 | `URD-G4-RD-04` | Urdu | `ai-draft-unreviewed` | 2 | **yes** |
| 37 | `URD-G4-RD-05` | Urdu | `ai-draft-unreviewed` | 3 | no |
| 38 | `URD-G4-VO-02` | Urdu | `ai-draft-unreviewed` | 2 | no |
| 39 | `URD-G4-VO-03` | Urdu | `ai-draft-unreviewed` | 2 | no |
| 40 | `URD-G4-GR-01` | Urdu | `ai-draft-unreviewed` | 3 | no |
| 41 | `URD-G4-GR-02` | Urdu | `ai-draft-unreviewed` | 2 | no |
| 42 | `URD-G4-GR-03` | Urdu | `ai-draft-unreviewed` | 2 | no |
| 43 | `URD-G4-GR-04` | Urdu | `ai-draft-unreviewed` | 3 | no |
| 44 | `URD-G4-GR-05` | Urdu | `ai-draft-unreviewed` | 2 | no |
| 45 | `URD-G4-WR-01` | Urdu | `ai-draft-unreviewed` | 2 | no |
| 46 | `URD-G4-WR-02` | Urdu | `ai-draft-unreviewed` | 2 | no |
| 47 | `URD-G4-WR-03` | Urdu | `ai-draft-unreviewed` | 3 | no |
| 48 | `URD-G4-WR-04` | Urdu | `ai-draft-unreviewed` | 3 | no |
| 49 | `URD-G4-LS-01` | Urdu | `ai-draft-unreviewed` | 2 | no |
| 50 | `URD-G4-LS-02` | Urdu | `ai-draft-unreviewed` | 2 | no |
| 51 | `URD-G4-LS-03` | Urdu | `ai-draft-unreviewed` | 2 | no |
| 52 | `ENG-G4-RD-01` | English | `ai-draft-unreviewed` | 3 | no |
| 53 | `ENG-G4-RD-02` | English | `ai-draft-unreviewed` | 2 | no |
| 54 | `ENG-G4-VO-01` | English | `ai-draft-unreviewed` | 2 | no |
| 55 | `ENG-G4-RD-03` | English | `ai-draft-unreviewed` | 2 | no |
| 56 | `ENG-G4-RD-04` | English | `ai-draft-unreviewed` | 2 | no |
| 57 | `ENG-G4-RD-05` | English | `ai-draft-unreviewed` | 3 | no |
| 58 | `ENG-G4-VO-02` | English | `ai-draft-unreviewed` | 2 | no |
| 59 | `ENG-G4-VO-03` | English | `ai-draft-unreviewed` | 3 | no |
| 60 | `ENG-G4-GR-01` | English | `ai-draft-unreviewed` | 1 | **yes** |
| 61 | `ENG-G4-GR-02` | English | `ai-draft-unreviewed` | 2 | **yes** |
| 62 | `ENG-G4-GR-03` | English | `ai-draft-unreviewed` | 3 | **yes** |
| 63 | `ENG-G4-GR-04` | English | `ai-draft-unreviewed` | 2 | **yes** |
| 64 | `ENG-G4-GR-05` | English | `ai-draft-unreviewed` | 2 | no |
| 65 | `ENG-G4-WR-01` | English | `ai-draft-unreviewed` | 2 | no |
| 66 | `ENG-G4-WR-02` | English | `ai-draft-unreviewed` | 2 | no |
| 67 | `ENG-G4-WR-03` | English | `ai-draft-unreviewed` | 5 | no |
| 68 | `ENG-G4-WR-04` | English | `ai-draft-unreviewed` | 3 | no |
| 69 | `ENG-G4-LS-01` | English | `ai-draft-unreviewed` | 3 | no |
| 70 | `ENG-G4-LS-02` | English | `ai-draft-unreviewed` | 2 | no |
| 71 | `ENG-G4-LS-03` | English | `ai-draft-unreviewed` | 2 | no |
| 72 | `SCI-G4-LIV-01` | General Science | `ai-draft-unreviewed` | 2 | **yes** |
| 73 | `SCI-G4-LIV-02` | General Science | `ai-draft-unreviewed` | 3 | **yes** |
| 74 | `SCI-G4-LIV-03` | General Science | `ai-draft-unreviewed` | 2 | **yes** |
| 75 | `SCI-G4-LIV-04` | General Science | `ai-draft-unreviewed` | 2 | **yes** |
| 76 | `SCI-G4-LIV-05` | General Science | `ai-draft-unreviewed` | 2 | **yes** |
| 77 | `SCI-G4-MAT-01` | General Science | `ai-draft-unreviewed` | 2 | no |
| 78 | `SCI-G4-MAT-02` | General Science | `ai-draft-unreviewed` | 2 | no |
| 79 | `SCI-G4-MAT-03` | General Science | `ai-draft-unreviewed` | 2 | no |
| 80 | `SCI-G4-MAT-04` | General Science | `ai-draft-unreviewed` | 2 | no |
| 81 | `SCI-G4-ENF-01` | General Science | `ai-draft-unreviewed` | 2 | no |
| 82 | `SCI-G4-ENF-02` | General Science | `ai-draft-unreviewed` | 2 | no |
| 83 | `SCI-G4-ENF-03` | General Science | `ai-draft-unreviewed` | 2 | no |
| 84 | `SCI-G4-ENF-04` | General Science | `ai-draft-unreviewed` | 2 | no |
| 85 | `SCI-G4-EAR-01` | General Science | `ai-draft-unreviewed` | 2 | no |
| 86 | `SCI-G4-EAR-02` | General Science | `ai-draft-unreviewed` | 2 | no |
| 87 | `SCI-G4-EAR-03` | General Science | `ai-draft-unreviewed` | 2 | no |
| 88 | `SCI-G4-EAR-04` | General Science | `ai-draft-unreviewed` | 2 | no |
| 89 | `SCI-G4-INQ-01` | General Science | `ai-draft-unreviewed` | 2 | no |
| 90 | `SCI-G4-INQ-02` | General Science | `ai-draft-unreviewed` | 3 | no |
| 91 | `SCI-G4-INQ-03` | General Science | `ai-draft-unreviewed` | 4 | no |
| 92 | `SOC-G4-CTY-01` | Social Studies | `ai-draft-unreviewed` | 4 | no |
| 93 | `SOC-G4-CTY-02` | Social Studies | `ai-draft-unreviewed` | 4 | no |
| 94 | `SOC-G4-CTY-03` | Social Studies | `ai-draft-unreviewed` | 4 | no |
| 95 | `SOC-G4-CTY-04` | Social Studies | `ai-draft-unreviewed` | 3 | no |
| 96 | `SOC-G4-GEO-01` | Social Studies | `ai-draft-unreviewed` | 3 | no |
| 97 | `SOC-G4-GEO-02` | Social Studies | `ai-draft-unreviewed` | 3 | no |
| 98 | `SOC-G4-GEO-03` | Social Studies | `ai-draft-unreviewed` | 3 | no |
| 99 | `SOC-G4-GEO-04` | Social Studies | `ai-draft-unreviewed` | 4 | no |
| 100 | `SOC-G4-CIV-01` | Social Studies | `ai-draft-unreviewed` | 3 | no |
| 101 | `SOC-G4-CIV-02` | Social Studies | `ai-draft-unreviewed` | 3 | no |
| 102 | `SOC-G4-CIV-03` | Social Studies | `ai-draft-unreviewed` | 3 | no |
| 103 | `SOC-G4-CIV-04` | Social Studies | `ai-draft-unreviewed` | 3 | no |
| 104 | `SOC-G4-ECO-01` | Social Studies | `ai-draft-unreviewed` | 3 | **yes** |
| 105 | `SOC-G4-ECO-02` | Social Studies | `ai-draft-unreviewed` | 2 | **yes** |
| 106 | `SOC-G4-ECO-03` | Social Studies | `ai-draft-unreviewed` | 4 | no |
| 107 | `SOC-G4-ECO-04` | Social Studies | `ai-draft-unreviewed` | 3 | no |
| 108 | `ISL-G4-AKH-01` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 109 | `ISL-G4-AKH-02` | Islamiat | `ai-draft-unreviewed` | 2 | no |
| 110 | `ISL-G4-AKH-03` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 111 | `ISL-G4-AKH-04` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 112 | `ISL-G4-IBA-01` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 113 | `ISL-G4-IBA-02` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 114 | `ISL-G4-IBA-03` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 115 | `ISL-G4-IBA-04` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 116 | `ISL-G4-SIR-01` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 117 | `ISL-G4-SIR-02` | Islamiat | `ai-draft-unreviewed` | 4 | no |
| 118 | `ISL-G4-SIR-03` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 119 | `ISL-G4-SIR-04` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 120 | `ISL-G4-QUR-01` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 121 | `ISL-G4-QUR-02` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 122 | `ISL-G4-QUR-03` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 123 | `ISL-G4-QUR-04` | Islamiat | `ai-draft-unreviewed` | 3 | no |
| 124 | `ETH-G4-HON-01` | Ethics | `ai-draft-unreviewed` | 3 | no |
| 125 | `ETH-G4-HON-02` | Ethics | `ai-draft-unreviewed` | 3 | no |
| 126 | `ETH-G4-HON-03` | Ethics | `ai-draft-unreviewed` | 3 | no |
| 127 | `ETH-G4-HON-04` | Ethics | `ai-draft-unreviewed` | 3 | no |
| 128 | `ETH-G4-KIN-01` | Ethics | `ai-draft-unreviewed` | 2 | no |
| 129 | `ETH-G4-KIN-02` | Ethics | `ai-draft-unreviewed` | 2 | no |
| 130 | `ETH-G4-KIN-03` | Ethics | `ai-draft-unreviewed` | 3 | no |
| 131 | `ETH-G4-KIN-04` | Ethics | `ai-draft-unreviewed` | 3 | no |
| 132 | `ETH-G4-RES-01` | Ethics | `ai-draft-unreviewed` | 2 | no |
| 133 | `ETH-G4-RES-02` | Ethics | `ai-draft-unreviewed` | 3 | no |
| 134 | `ETH-G4-RES-03` | Ethics | `ai-draft-unreviewed` | 3 | no |
| 135 | `ETH-G4-RES-04` | Ethics | `ai-draft-unreviewed` | 3 | no |
| 136 | `ETH-G4-REP-01` | Ethics | `ai-draft-unreviewed` | 3 | no |
| 137 | `ETH-G4-REP-02` | Ethics | `ai-draft-unreviewed` | 2 | no |
| 138 | `ETH-G4-REP-03` | Ethics | `ai-draft-unreviewed` | 2 | no |
| 139 | `ETH-G4-REP-04` | Ethics | `ai-draft-unreviewed` | 3 | no |

## 8. What this package could not determine

- **Flag total.** `review_flags.csv` and the [review tracker](REVIEW_TRACKER.md) count **364** open
  flags. The [reviewer guide](../ai-drafts/README.md), the [review plan](REVIEW_PLAN.md) §1 and the
  [master scope](../../../PROJECT_TALEEM_MASTER_SCOPE.md) §24 still say 361. This package uses 364,
  from the generated files. The older documents need updating by whoever owns them.
- **Real diagram counts.** The number of diagrams per lesson is read from prose in
  `accessibility_notes`, not from a structured field, because no lesson has `visual_concepts` yet.
- **Real audio segment counts.** No per-lesson Urdu audio script exists. The Urdu string counts in §5
  are a lower bound from the AI draft files only; human-authored fields imported from the design
  documents are not counted.
- **Reviewer time.** No measured review times exist (§6.3).
- **Pilot dates and cohort size.** No pilot date appears in the repository. The June–July 2027 window
  comes from the request for this package.

## Change log

| Date | Change | Author |
| --- | --- | --- |
| 2026-12-12 | First proposal: 20-lesson set, per-lesson flags and missing assets, all-139 status snapshot, reviewer roles and effort estimates. Nothing reviewed or approved. | Engineering (AI-assisted) |
