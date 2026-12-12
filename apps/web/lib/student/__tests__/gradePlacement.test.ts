import { describe, expect, it } from "vitest";

import { directionOf } from "../../i18n/config";
import { CATALOGS } from "../../i18n/messages";
import { translate } from "../../i18n/translate";
import {
  CLEAR_CONFIDENCE,
  GRADE_PLACEMENT_HREF,
  gradePlacementScreen,
  localized,
  modeChoices,
  subjectName,
  subjectResults,
  type GradePlacementSeedWire,
  type GradePlacementSubjectWire,
  type GradePlacementWire,
} from "../gradePlacement";

function must<T>(value: T | undefined): T {
  if (value === undefined) throw new Error("missing");
  return value;
}

const base: GradePlacementWire = {
  student_ref: "s1",
  status: "not_started",
  pack_id: "PK-NCP",
  grade_order: ["KG", "G1", "G2", "G3", "G4", "G5"],
  modes_available: ["standard", "early_years"],
  subject_titles: { math: { en: "Mathematics", ur: "ریاضی" }, science: { en: "Science" } },
  placement_id: null,
  mode: null,
  assisted: false,
  current_subject: null,
  next_item: null,
  subjects: [],
  path_seed: [],
};

const question: GradePlacementWire = {
  ...base,
  status: "in_progress",
  placement_id: "gpl_1",
  mode: "standard",
  current_subject: "math",
  subjects: [{ subject_key: "math", done: false, items_used: 2, max_items: 14 }],
  next_item: {
    item_ref: "G3-q1",
    subject_key: "math",
    kind: "choose",
    left_count: 0,
    prompt: { ur: "کونسی کسر؟", en: "Which fraction?" },
    options: ["1/4", "4/1"],
    read_aloud: true,
    position: 3,
    max_items: 14,
  },
};

const mathSubject: GradePlacementSubjectWire = {
  subject_key: "math",
  done: true,
  items_used: 9,
  max_items: 14,
  grade_key: "G5",
  unit_key: "math.u2",
  confidence: 0.82,
};

const mathSeed: GradePlacementSeedWire = {
  subject_key: "math",
  grade_key: "G5",
  grade: 5,
  grade_title: { en: "Grade 5", ur: "جماعت 5" },
  start: {
    kind: "lesson",
    reason: "placement",
    grade_key: "G5",
    unit_key: "math.u2",
    lesson_id: "L-G5-B",
    objective_code: "MATH-G5-B",
    title: { en: "Decimals" },
  },
  placed_out: ["math.u1"],
  remediation: [
    {
      kind: "lesson",
      reason: "remediation",
      grade_key: "G3",
      unit_key: "math.u1",
      lesson_id: "L-G3-A",
      objective_code: "MATH-G3-A",
      title: { en: "Fractions", ur: "کسریں" },
    },
    { kind: "lesson", reason: "remediation", grade_key: "G2", unit_key: "math.u0", lesson_id: null, objective_code: null, title: {} },
  ],
};

const done: GradePlacementWire = {
  ...base,
  status: "completed",
  placement_id: "gpl_1",
  mode: "standard",
  subjects: [
    mathSubject,
    { subject_key: "science", done: true, items_used: 0, max_items: 14, grade_key: null, unit_key: null, confidence: 0 },
  ],
  path_seed: [mathSeed],
};

describe("gradePlacementScreen", () => {
  it("offers only the modes the server can run, early years always assisted", () => {
    const screen = gradePlacementScreen(base, "en");
    expect(screen.kind).toBe("choose");
    if (screen.kind !== "choose") return;
    expect(screen.choices.map((c) => c.mode)).toEqual(["standard", "early_years"]);
    expect(must(screen.choices[1]).body).toEqual({ mode: "early_years", assisted: true });
    expect(must(screen.choices[0]).body).toEqual({ mode: "standard", assisted: false });
    expect(modeChoices({ ...base, modes_available: ["early_years"] }).map((c) => c.mode)).toEqual(["early_years"]);
  });

  it("is unavailable when nothing can be asked (never a button into nothing)", () => {
    expect(gradePlacementScreen({ ...base, modes_available: [] }, "en").kind).toBe("unavailable");
    expect(gradePlacementScreen({ ...base, status: "unavailable", modes_available: [] }, "ur").kind).toBe("unavailable");
    expect(gradePlacementScreen({ ...question, next_item: null }, "en").kind).toBe("unavailable");
  });

  it("shows the question in the interface language with its subject and position", () => {
    const screen = gradePlacementScreen(question, "ur");
    expect(screen.kind).toBe("question");
    if (screen.kind !== "question") return;
    const q = screen.question;
    expect(q.prompt).toBe("کونسی کسر؟");
    expect(q.promptLocale).toBe("ur");
    expect(q.subject).toEqual({ text: "ریاضی", locale: "ur" });
    expect([q.number, q.max]).toEqual([3, 14]);
    expect(q.options).toEqual([
      { index: 0, label: "1/4" },
      { index: 1, label: "4/1" },
    ]);
    expect(q.interaction).toBeUndefined(); // choose items are tapped
    expect(q.readAloud).toBe(true);
    expect(q.assisted).toBe(false);
    // Never anything that says right or wrong, and no answer key on the wire type.
    expect(JSON.stringify(screen)).not.toMatch(/correct|answer_key/);
  });

  it("falls back to the authored language and marks early years as assisted", () => {
    const screen = gradePlacementScreen(
      { ...question, mode: "early_years", assisted: true, next_item: { ...must(question.next_item ?? undefined), prompt: { en: "Tap the cat" } } },
      "ur",
    );
    if (screen.kind !== "question") throw new Error(screen.kind);
    expect(screen.question.prompt).toBe("Tap the cat");
    expect(screen.question.promptLocale).toBe("en");
    expect(screen.question.assisted).toBe(true);
  });

  it("passes non-choose items to the interaction renderer", () => {
    const screen = gradePlacementScreen(
      { ...question, next_item: { ...must(question.next_item ?? undefined), kind: "order", options: ["b", "a"], left_count: 0 } },
      "en",
    );
    if (screen.kind !== "question") throw new Error(screen.kind);
    expect(screen.question.interaction).toEqual({ item_ref: "G3-q1", options: ["b", "a"], kind: "order", left_count: 0 });
  });
});

describe("subjectResults", () => {
  it("names the grade from the server label and links the start and the revisits", () => {
    const results = subjectResults(done, "en");
    const math = must(results[0]);
    const science = must(results[1]);
    expect(math.subject.text).toBe("Mathematics");
    expect(math.grade).toEqual({ text: "Grade 5", locale: "en" });
    expect(math.clear).toBe(0.82 >= CLEAR_CONFIDENCE);
    expect(math.startHref).toBe("/student/session?lesson=MATH-G5-B");
    expect(math.startTitle?.text).toBe("Decimals");
    expect(math.placedOut).toBe(1);
    // A remediation step without a published lesson is not offered as a link.
    expect(math.revisit).toEqual([{ title: { text: "Fractions", locale: "en" }, href: "/student/session?lesson=MATH-G3-A" }]);
    expect(science.grade).toBeNull();
    expect(science.startHref).toBeNull();
    expect(science.subject.text).toBe("Science");
  });

  it("uses Urdu labels when the interface is Urdu, and the bare key when no label exists", () => {
    const math = must(subjectResults(done, "ur")[0]);
    expect(math.grade).toEqual({ text: "جماعت 5", locale: "ur" });
    expect(must(math.revisit[0]).title).toEqual({ text: "کسریں", locale: "ur" });
    const bare = subjectResults({ ...done, path_seed: [{ ...mathSeed, grade_title: {} }] }, "en");
    expect(bare[0]?.grade).toEqual({ text: "G5", locale: null });
    expect(subjectName(done, "art", "en")).toEqual({ text: "art", locale: null });
  });

  it("never interprets grade keys: any pack's keys pass through", () => {
    const pack: GradePlacementWire = {
      ...done,
      grade_order: ["Reception", "Year 1"],
      subjects: [{ ...mathSubject, grade_key: "Year 1" }],
      path_seed: [{ ...mathSeed, grade_key: "Year 1", grade: "Year 1", grade_title: {} }],
    };
    expect(subjectResults(pack, "en")[0]?.grade?.text).toBe("Year 1");
  });

  it("localized prefers the interface language, then any authored text, then the fallback", () => {
    expect(localized({ en: "A", ur: "ب" }, "ur")).toEqual({ text: "ب", locale: "ur" });
    expect(localized({ fr: "Bonjour" }, "en")).toEqual({ text: "Bonjour", locale: null });
    expect(localized(null, "en", "x")).toEqual({ text: "x", locale: null });
  });
});

describe("gradePlacement copy", () => {
  it("has every key in both catalogs, and Urdu renders right-to-left", () => {
    expect(Object.keys(CATALOGS.ur.gradePlacement).sort()).toEqual(Object.keys(CATALOGS.en.gradePlacement).sort());
    expect(directionOf("ur")).toBe("rtl");
    expect(translate("ur", "gradePlacement.subjectPlaced", { subject: "ریاضی", grade: "جماعت 5" })).toContain("جماعت 5");
    expect(translate("en", "gradePlacement.questionOf", { current: 2, max: 8 })).toBe("Question 2 of up to 8");
  });

  it("never calls the placement a test result or a failure", () => {
    for (const catalog of [CATALOGS.en.gradePlacement]) {
      const text = Object.values(catalog).join(" ").toLowerCase();
      expect(text).not.toMatch(/\bfail|\bwrong\b|\bscore\b/);
    }
    expect(GRADE_PLACEMENT_HREF).toBe("/student/placement/grade");
  });
});
