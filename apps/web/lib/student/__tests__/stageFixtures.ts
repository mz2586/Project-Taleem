// Path responses for three grades far apart in the pack — KG, G7 and G11 — shaped as
// `GET /v1/learning/students/{ref}/path` returns them. Subject keys and titles are deliberately
// different per grade: nothing in the navigation may assume a subject list or a grade number.
import type { PackGradeWire } from "../packGrade";

export const KG_PATH: PackGradeWire = {
  grade: 0,
  grade_key: "KG",
  subjects: [
    {
      subject_key: "early-literacy",
      title: { ur: "حروف کی دنیا", en: "Letters and sounds" },
      units: [
        {
          unit_key: "early-literacy.u1",
          title: { ur: "آوازیں", en: "Sounds" },
          state: "in_progress",
          lessons: [
            { lesson_id: "KG-L1", objective_code: "KG-LIT-1", title: { ur: "الف سے انار", en: "A is for apple" }, state: "mastered" },
            { lesson_id: "KG-L2", objective_code: "KG-LIT-2", title: { en: "B is for ball" }, state: "in_progress" },
          ],
          check: { available: false },
        },
      ],
    },
    {
      subject_key: "early-numeracy",
      title: { ur: "گنتی", en: "Counting" },
      units: [
        {
          unit_key: "early-numeracy.u1",
          title: { en: "One to five" },
          state: "not_started",
          lessons: [{ lesson_id: "KG-N1", objective_code: "KG-NUM-1", title: { en: "Count to three" }, state: "not_started" }],
          check: { available: false },
        },
      ],
    },
  ],
  next_step: { kind: "lesson", objective_code: "KG-LIT-2", title: { en: "B is for ball" } },
};

export const G7_PATH: PackGradeWire = {
  grade: 7,
  grade_key: "G7",
  subjects: [
    {
      subject_key: "science",
      title: { en: "General Science", ur: "جنرل سائنس" },
      units: [
        {
          unit_key: "science.u1",
          title: { en: "Cells" },
          state: "ready_for_check",
          lessons: [
            { lesson_id: "S1", objective_code: "SCI-G7-1", title: { en: "Plant cells" }, state: "mastered" },
            { lesson_id: "S2", objective_code: "SCI-G7-2", title: { en: "Animal cells" }, state: "practised" },
          ],
          check: { available: true, best_score: null, pass_mark: 70 },
        },
      ],
    },
    {
      subject_key: "math",
      title: { en: "Mathematics", ur: "ریاضی" },
      units: [
        {
          unit_key: "math.u3",
          title: { en: "Algebraic expressions" },
          state: "in_progress",
          lessons: [
            { lesson_id: "M1", objective_code: "MATH-G7-1", title: { en: "Variables" }, state: "practised" },
            { lesson_id: "M2", objective_code: "MATH-G7-2", title: { en: "Like terms" }, state: "not_started" },
          ],
          check: { available: false },
        },
      ],
    },
    {
      subject_key: "english",
      title: { en: "English" },
      units: [{ unit_key: "english.u1", title: { en: "Reading" }, state: "not_started", lessons: [], check: { available: false } }],
    },
  ],
  next_step: { kind: "unit_check", unit_key: "science.u1", title: { en: "Cells check" } },
};

export const G11_PATH: PackGradeWire = {
  grade: 11,
  grade_key: "G11",
  subjects: [
    {
      subject_key: "physics",
      title: { en: "Physics", ur: "طبیعیات" },
      units: [
        {
          unit_key: "physics.u1",
          title: { en: "Vectors" },
          state: "completed",
          lessons: [{ lesson_id: "P1", objective_code: "PHY-11-1", title: { en: "Vector addition" }, state: "mastered" }],
          check: { available: true, best_score: 85, passed: true, pass_mark: 70 },
        },
      ],
    },
    {
      subject_key: "chemistry",
      title: { en: "Chemistry", ur: "کیمیا" },
      units: [
        {
          unit_key: "chemistry.u1",
          title: { en: "Moles" },
          state: "in_progress",
          lessons: [{ lesson_id: "C1", objective_code: "CHE-11-1", title: { en: "The mole" }, state: "in_progress" }],
          check: { available: false },
        },
      ],
    },
  ],
  next_step: null,
};
