# Academic Structure: stages, grades and equivalence

| | |
|---|---|
| **Owner** | Engineering lead (model) · curriculum reviewers (pack content) |
| **Status** | Implemented, pack schema 2. Both shipped packs are `unvalidated` |
| **Last updated** | 2026-12-12 |
| **Code** | `services/core-api/src/taleem_core/contexts/curriculum_studio/domain/academic.py` (model and validation) · `domain/packs.py` (loader, schema 1 and 2) · `domain/equivalence.py` · `packs/pk-ncp.json` · `packs/gb-eng-nc.json` |
| **Tests** | `tests/test_academic_structure.py` · `tests/test_curriculum_packs.py` |
| **Related** | [Global product scope](../GLOBAL_PRODUCT_SCOPE.md) · [master scope §0](../../PROJECT_TALEEM_MASTER_SCOPE.md) · [Curriculum Studio contract](../../packages/contracts/curriculum-studio.openapi.yaml) |

## 1. Purpose

Taleem must take a child from early childhood to the end of senior secondary in any education system,
without the code knowing about "Grade 4", "KG" or Pakistan. The academic structure is therefore
**curriculum-pack data**. Each pack declares its own stages and grades, how they are labelled, the
typical age of each grade, where each grade sits on a platform-neutral scale, and which subjects
each grade studies, together with the sources for all of it. Core logic reads the pack and does not
hard-code any of these.

## 2. The model

A schema-2 pack (`PACK_SCHEMA_VERSION = 2`) adds these sections to the existing locale, readability
and publish rules:

| Section | Meaning |
| --- | --- |
| `stages` | Ordered stages. Each has a pack-chosen `key` and localized `label`, and one platform-default structural `kind` (§3). |
| `subjects` | The subject catalogue: key → localized official name. Every catalogue subject is used by at least one grade. |
| `grades` | Ordered grades (§2.1). |
| `assessment_conventions` | Descriptive: how each grade is assessed (`formative`, `school_based`, `national_check`, `national_test`, `external_examination`). Each entry cites a source. |
| `academic_calendar` | Year start month and terms, plus optional per-stage `variants` (Pakistan HSSC starts in August), `instructional_days` and `sources`. Descriptive only, never enforced. |
| `provenance` | `validation_status` (`unvalidated` or `validated`), cited `sources` (id, title, publisher, https URL, access date, licence as stated), and notes. |

### 2.1 A grade

| Field | Meaning |
| --- | --- |
| `key` | Pack-local key (`G4`, `KG`, `Y4`, `R`). |
| `level` | Pack-local enrolment level: the identity `gradeLevel`. Unique and increasing along the grade order. PK-NCP keeps `0 = KG` and `n = Gn`. |
| `label`, `name` | Localized short label and optional long name, with text in **every** pack locale. Locale-specific terminology ("جماعت 4", "Year 4") lives here, not in code. |
| `stage` | A stage key. Each stage's grades are contiguous. |
| `typical_age` | `{min, max}`: the age at the start and end of the year. Descriptive only, never used to admit or exclude a child. |
| `equivalence` | `{isced_level, school_year}` (§4). |
| `roster_status` | `sourced`, `source_required` or `qualification_led` (§5). |
| `subjects` | Entries `{key, requirement, streams, note}`, where `requirement` is `compulsory`, `elective`, `conditional` (a note says where or for whom) or `statutory_other` (required by law but outside the curriculum, for example England's RE). A bare string is a compulsory subject. |
| `streams` | Optional groups within a grade (Pakistan SSC Sciences / Humanities / Matric-Tech; HSSC Pre-Medical and so on), with an optional `elective_choice` count and a note pointing at a list in the source that the pack does not enumerate. |
| `sources`, `notes` | Source ids from `provenance.sources`, and free text. |

The flat roster that the rest of the platform uses (`subject_roster`, `subjects_for`,
`is_valid_grade_subject`, hierarchy and alignment checks) is **derived** from `grades[].subjects`. It
is the union of every subject a lesson may be placed in for that grade.

### 2.2 Backward compatibility

Schema-1 packs (a `grades` list of keys plus a `subject_roster` object) still load. Their grades get
`level` = position, `label` = key, no stage, no equivalence and `roster_status: unspecified`. A
schema-1 pack works everywhere except grade equivalence, which refuses it with an explicit error.
The former PK-NCP file is kept as `tests/fixtures/pk-ncp-schema1.json`, and a test proves it still
reproduces the former hard-coded rules exactly. Lesson content hashes are unchanged.

## 3. Stage defaults

A pack names its stages freely, but gives each one of these default structural kinds. Kinds may
repeat (England's key stages 1 and 2 are both `primary`), but never go backwards along the grade
order:

| Kind | Typical ISCED 2011 level | PK-NCP stage | GB-ENG-NC stage |
| --- | --- | --- | --- |
| `early_childhood` | 0 | Early Childhood Education (ECE, KG) | — |
| `kindergarten` | 0 | — | Early years foundation stage (Reception) |
| `primary` | 1 | Primary (Grades I-V) | Key stage 1 (Years 1-2), key stage 2 (Years 3-6) |
| `middle` | 2 | Middle (Grades VI-VIII) | Key stage 3 (Years 7-9) |
| `secondary` | 2-3 | SSC (Grades IX-X) | Key stage 4 (Years 10-11) |
| `senior_secondary` | 3 | HSSC (Grades XI-XII) | Key stage 5, 16 to 19 (Years 12-13), qualification-led |

## 4. Equivalence

Each grade declares `isced_level` (ISCED 2011, 0-3) and `school_year`, the number of years since the
start of ISCED 1: `1` is the first primary year, `0` the year before it, `-1` the year before that.
The loader enforces that `school_year` increases by exactly one per grade, that ISCED levels never
decrease, and that `school_year <= 0` exactly when the level is 0.

`equivalence.equivalent_grade(source, grade, target)` returns the target grade with the **same
school year**. It also reports whether the two grades share an ISCED level and whether their typical
ages overlap. No pair of packs is mapped by hand: a new pack is comparable with every other as soon
as it ships. Read it with `GET /v1/studio/grade-equivalence`.

| PK-NCP | GB-ENG-NC | Same ISCED level? |
| --- | --- | --- |
| ECE (school year -1) | none | — |
| KG (0) | Reception | yes (0) |
| Grades 1-5 | Years 1-5 | yes (1) |
| Grade 6 | Year 6 | no: lower secondary (2) vs primary (1) |
| Grades 7-8 | Years 7-8 | yes (2) |
| Grade 9 | Year 9 | no: SSC (3) vs key stage 3 (2) |
| Grades 10-12 | Years 10-12 | yes (3) |
| none | Year 13 | — |

Equivalence is **structural only**: where a child is in their schooling. It never says that content,
standards, assessments or qualifications are equivalent, and it must never be used to grant credit,
skip content or describe a learner's attainment.

## 5. What "a grade is complete" means

Three layers are independent, and each must be stated separately. Never merge them into one
"supported" claim.

1. **Structure.** The grade exists in a pack, with its stage, label, ages, equivalence and a roster
   whose `roster_status` is `sourced`. That status means every listed subject comes from a cited
   source. `source_required` means the grade exists, but its roster is not yet verified, so no
   subject is listed and the notes say why. `qualification_led` means there is no national programme
   by design (England after Year 11), so the roster is empty and the notes say so. Structure says
   nothing about lessons.
2. **Content.** Lessons exist for the grade's subjects, in the hierarchy (subjects, units, lessons),
   with items and answer keys. AI drafts are content, but they are not reviewed content.
3. **Reviewed content.** Lessons have passed the five-stage Curriculum Studio review and are
   published. Only published lessons reach learners.

On top of these, `validation_status: validated` on a pack means a qualified reviewer for that
education system has validated its structure. Both shipped packs are `unvalidated`. A learner-facing
"grade completed" label is about the learner's own evidence on published lessons. It is always
labelled as not an accredited certificate.

**Status at 2026-12-12.** PK-NCP's structure is complete from ECE to Grade 12, and every roster is
`sourced`. Content exists only for Grade 4 (AI drafts, none reviewed). GB-ENG-NC is structure only:
no content, no locale review, and not offered to learners.

## 6. Sources

| Pack | Source | What it supports |
| --- | --- | --- |
| PK-NCP | NCC, *Inclusive Scheme of Studies 2024, Revised Version-I* (`https://ncc.gov.pk/SiteImage/Misc/files/SoS%20notified%202025.pdf`) | Every roster from ECE to HSSC, the streams, the two terms, session start months, working days and assessment conventions |
| PK-NCP | UNESCO-UIS ISCED 2011 mapping for Pakistan (2023 reference) | ISCED levels, entrance ages, the two-year pre-primary (Katchi) duration |
| GB-ENG-NC | DfE, *National curriculum in England: framework for key stages 1 to 4* (2013, updated 2014), Figure 1 | Key stages, ages, year groups, core and foundation subjects; RE and RSE duties |
| GB-ENG-NC | GOV.UK *The national curriculum* and its key stage pages | Assessments by year, key stage 4 entitlement areas |
| GB-ENG-NC | DfE, *EYFS statutory framework* (September 2026) | The seven areas of learning, Reception assessments, term names |
| GB-ENG-NC | UNESCO-UIS ISCED 2011 mapping for the UK; GOV.UK *School leaving age*; Education Act 1996 s.579; SI 1999/3181 reg. 3 | ISCED levels, education or training until 18, school-year start, minimum sessions |

The DfE, GOV.UK and legislation.gov.uk sources state that they are published under the **Open
Government Licence v3.0** (checked 2026-12-12). The NCC Scheme of Studies states no licence, so
the pack records only structural facts from it (grades, subject names, ages and marks), never
curriculum text. The UIS licence was not checked.

## 7. Not yet done, and not claimed

- **ECE and Year 13 enrolment.** Identity accepts `gradeLevel` 0-12 only, so PK-NCP ECE (level -1)
  and England Year 13 (level 13) exist in the structure but cannot be enrolled. Widening the range
  for children under 4 is an owner and safeguarding decision.
- **Learners have no pack.** Progression uses the default pack (PK-NCP). Per-learner curriculum
  selection is future work.
- **Not enumerated.** Elective lists (Grades VI-VIII, SSC Humanities and Matric-Tech, HSSC
  Humanities), other HSSC groups (Commerce, Pre-Home-Economics, Media, Agriculture, Veterinary,
  Inter-Tech, Allied Health) and regional-language variants are described in notes, not listed.
- **Newer curricula.** The New National Curriculum of Pakistan (NNCP) 2026 listed on ncc.gov.pk is
  not modelled. A revised national curriculum for England would need a new pack version.
- **Translations.** The Urdu stage and subject labels are Taleem translations awaiting language
  review.
- **Taleem rules, not curriculum rules.** The readability limits for the new grades, and all of
  England's publish rules, mirror the PK-NCP bands by school year.
