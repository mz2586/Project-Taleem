import { describe, expect, it } from "vitest";

import type { AssessmentItemView, LessonView } from "../../studio-api";
import {
  bytesToBase64,
  clean,
  detailsOf,
  detailsPatch,
  emptyItemDraft,
  entryLabel,
  itemDraftErrors,
  itemWording,
  mediaKindFor,
  parseLines,
  parseList,
  prefilledDetails,
  rewordErrors,
  rewordedItemIn,
  rotate,
  simpleDraftErrors,
  simpleDraftOf,
  toItemIn,
  toSimpleIn,
  type ItemDraft,
} from "../sections";

const L = ["ur", "en"];
const both = (ur: string, en: string) => ({ ur, en });

function draft(over: Partial<ItemDraft>): ItemDraft {
  return { ...emptyItemDraft(over.kind ?? "mcq", "MATH-G4-NB-01"), stem: both("سوال", "Question"), ...over };
}

/** The canonical answer-key rules of ITEM_INTERACTION_CONTRACT §1, as the server checks them. */
function canonical(item: ReturnType<typeof toItemIn>): boolean {
  const k = item.answer_key ?? {};
  const n = item.options?.length ?? 0;
  const isPerm = (xs: unknown) => Array.isArray(xs) && [...xs].sort((a, b) => a - b).every((v, i) => v === i) && xs.length === n;
  switch (item.type) {
    case "mcq":
    case "true_false":
      return Number.isInteger(k.correct_option) && (k.correct_option as number) >= 0 && (k.correct_option as number) < n;
    case "fill_blank":
      return typeof k.answer === "string" && k.answer.trim() !== "";
    case "ordering":
      return n >= 2 && isPerm(k.order);
    default: {
      const left = k.left_count as number;
      const pairs = k.pairs as [number, number][];
      const lefts = pairs.map((p) => p[0]).sort((a, b) => a - b);
      const rights = pairs.map((p) => p[1]);
      const ok = left > 0 && left < n && lefts.every((v, i) => v === i) && lefts.length === left && rights.every((r) => r >= left && r < n);
      return item.type === "matching" ? ok && new Set(rights).size === rights.length : ok && k.mode === "sort";
    }
  }
}

describe("item drafts → ItemIn (every kind the scorer supports)", () => {
  it("multiple choice and true/false carry correct_option", () => {
    const mcq = draft({ kind: "mcq", entries: [both("ا", "a"), both("ب", "b"), both("ج", "c")], correct: 2 });
    expect(itemDraftErrors(mcq, L)).toBeNull();
    const body = toItemIn(mcq);
    expect(body).toMatchObject({ type: "mcq", objective_ref: "MATH-G4-NB-01", answer_key: { correct_option: 2 } });
    expect(canonical(body)).toBe(true);
    const tf = draft({ kind: "true_false", entries: [both("درست", "True"), both("غلط", "False")], correct: 1 });
    expect(toItemIn(tf)).toMatchObject({ type: "true_false", answer_key: { correct_option: 1 } });
  });

  it("fill keeps the answer and accepted variants, with no options", () => {
    const fill = draft({ kind: "fill", answer: " 41 ", variants: "forty-one, ۴۱\nforty one" });
    expect(itemDraftErrors(fill, L)).toBeNull();
    const body = toItemIn(fill);
    expect(body).toMatchObject({ type: "fill_blank", options: [], answer_key: { answer: "41" } });
    expect(body.accepted_variants).toEqual(["forty-one", "۴۱", "forty one"]);
  });

  it("order is typed correct and shown rotated, with the order key pointing back", () => {
    const steps = [both("ا", "first"), both("ب", "second"), both("ج", "third")];
    const body = toItemIn(draft({ kind: "order", entries: steps }));
    expect(body.options?.map((o) => o.en)).toEqual(["second", "third", "first"]);
    expect(body.answer_key).toEqual({ order: [2, 0, 1] });
    const order = body.answer_key!.order as number[];
    expect(order.map((i) => body.options![i]!.en)).toEqual(["first", "second", "third"]);
    expect(canonical(body)).toBe(true);
  });

  it("match puts lefts then rotated rights, pairing each left with its own partner", () => {
    const body = toItemIn(
      draft({ kind: "match", entries: [both("دس", "ten"), both("بیس", "twenty")], partners: [both("۱۰", "10"), both("۲۰", "20")] }),
    );
    expect(body.options?.map((o) => o.en)).toEqual(["ten", "twenty", "20", "10"]);
    const pairs = body.answer_key!.pairs as [number, number][];
    expect(pairs.map(([l, r]) => [body.options![l]!.en, body.options![r]!.en])).toEqual([
      ["ten", "10"],
      ["twenty", "20"],
    ]);
    expect(canonical(body)).toBe(true);
  });

  it("sort is an interactive item with mode sort and one group per card", () => {
    const body = toItemIn(
      draft({
        kind: "sort",
        entries: [both("۲", "2"), both("۳", "3"), both("۴", "4")],
        groups: [both("جفت", "even"), both("طاق", "odd")],
        groupOf: [0, 1, 0],
      }),
    );
    expect(body.type).toBe("interactive");
    expect(body.answer_key).toEqual({ mode: "sort", left_count: 3, pairs: [[0, 3], [1, 4], [2, 3]] });
    expect(canonical(body)).toBe(true);
  });

  it("refuses incomplete drafts before any request", () => {
    expect(itemDraftErrors(draft({ objective: "" }), L)).toBe("studio.items.errors.objective");
    expect(itemDraftErrors(draft({ stem: { en: "Only English" } }), L)).toBe("studio.items.errors.text");
    expect(itemDraftErrors(draft({ kind: "mcq", entries: [both("ا", "a")] }), L)).toBe("studio.items.errors.options");
    expect(itemDraftErrors(draft({ kind: "fill", answer: " " }), L)).toBe("studio.items.errors.answer");
    const sort = draft({ kind: "sort", entries: [both("۲", "2"), both("۳", "3")], groups: [both("ا", "a"), both("ب", "b")], groupOf: [0, 5] });
    expect(itemDraftErrors(sort, L)).toBe("studio.items.errors.groups");
  });

  it("adds an optional hint and explanation only when written", () => {
    const plain = toItemIn(draft({ kind: "fill", answer: "4" }));
    expect(plain.hints).toBeUndefined();
    expect(plain.explanation).toBeUndefined();
    const helped = toItemIn(draft({ kind: "fill", answer: "4", hint: { en: " Count " }, explanation: { ur: "گنیں" } }));
    expect(helped.hints).toEqual([{ trigger: "first_wrong_attempt", hint: { en: "Count" } }]);
    expect(helped.explanation).toEqual({ ur: "گنیں" });
  });
});

describe("rewording an existing item", () => {
  const item: AssessmentItemView = {
    item_id: "pq-1",
    type: "ordering",
    objective_ref: "SLO-1",
    competency: "application",
    stem: { text: both("پرانا", "old") },
    options: [{ text: both("ا", "a") }, { text: both("ب", "b") }],
    hints: [
      { trigger: "first_wrong", hint: { text: both("ا", "one") } },
      { trigger: "second_wrong", hint: { text: both("ب", "two") } },
    ],
  };

  it("sends no answer key, so the server keeps the stored one", () => {
    const w = itemWording(item);
    w.stem = both("نیا", "new");
    expect(rewordErrors(w, L)).toBeNull();
    const body = rewordedItemIn(item, w);
    expect(body).not.toHaveProperty("answer_key");
    expect(body).toMatchObject({ item_id: "pq-1", type: "ordering", objective_ref: "SLO-1", stem: both("نیا", "new") });
    expect(body.hints?.map((h) => h.trigger)).toEqual(["first_wrong", "second_wrong"]);
    expect(rewordErrors({ ...w, options: [{ en: "a" }, both("ب", "b")] }, L)).toBe("studio.items.errors.text");
  });
});

describe("simple sections", () => {
  it("round-trips each section through its form", () => {
    const visual = { media_id: "a1b2", kind: "diagram", alt_text: { text: both("دائرہ", "circle") } };
    const v = simpleDraftOf("visual_concepts", visual);
    expect(toSimpleIn("visual_concepts", v)).toEqual({ media_id: "a1b2", alt_text: both("دائرہ", "circle") });
    expect(toSimpleIn("hints", { ...simpleDraftOf("hints", {}), a: both("سوچیں", "Think") })).toEqual({
      trigger: "on_request",
      hint: both("سوچیں", "Think"),
    });
    const remediation = simpleDraftOf("adaptive_remediation", { signal: "miss:x", remediation_ref: "SLO-0" });
    expect(toSimpleIn("adaptive_remediation", remediation)).toEqual({ signal: "miss:x", remediation_ref: "SLO-0" });
    const example = { prompt: { text: both("مثال", "Example") }, steps: [{ text: both("ایک", "one") }] };
    expect(toSimpleIn("worked_examples", simpleDraftOf("worked_examples", example))).toEqual({
      prompt: both("مثال", "Example"),
      steps: [both("ایک", "one")],
    });
  });

  it("asks for every language and the required ids", () => {
    const empty = simpleDraftOf("visual_concepts", {});
    expect(simpleDraftErrors("visual_concepts", empty, L)).toBe("studio.sections.errors.asset");
    expect(simpleDraftErrors("visual_concepts", { ...empty, key: "x", a: { en: "circle" } }, L)).toBe("studio.sections.errors.altText");
    expect(simpleDraftErrors("adaptive_remediation", { ...empty, key: "s" }, L)).toBe("studio.sections.errors.remediation");
    const mis = { ...empty, a: both("ا", "a"), b: { ur: "ب" } };
    expect(simpleDraftErrors("common_misconceptions", mis, L)).toBe("studio.items.errors.text");
  });

  it("labels entries in the chosen locale, falling back to any", () => {
    expect(entryLabel("hints", { hint: { text: both("سوچیں", "Think") } }, "ur")).toBe("سوچیں");
    expect(entryLabel("practice_questions", { item_id: "pq-1", stem: { text: { en: "Q" } } }, "ur")).toBe("Q");
    expect(entryLabel("visual_concepts", { media_id: "m1", alt_text: { text: {} } }, "ur")).toBe("m1");
  });
});

describe("details and helpers", () => {
  const lesson = {
    lesson_id: "D1",
    title: { en: "x" },
    grade: "G4",
    subject: "math",
    state: "draft",
    version: 0,
    learning_outcomes: ["SLO-1"],
    gates: [],
  } as LessonView;

  it("suggests the AI learning goals from the outcomes, and sends them because they are not stored", () => {
    const stored = detailsOf(lesson);
    expect(stored.learningGoals).toBe("");
    const start = prefilledDetails(lesson);
    expect(start.learningGoals).toBe("SLO-1");
    expect(detailsPatch(stored, start)).toEqual({ ai_teaching: { learning_goals: ["SLO-1"] } });
    const saved = { ...lesson, ai_teaching_object: { learning_goals: ["SLO-9"] } } as LessonView;
    expect(prefilledDetails(saved).learningGoals).toBe("SLO-9");
  });

  it("patches only what changed", () => {
    const before = detailsOf(lesson);
    expect(detailsPatch(before, before)).toBeNull();
    const after = { ...before, keywords: "numbers, place value", escalationRules: "distress, upset -> mentor\n\n", hintPolicy: " graduated " };
    expect(detailsPatch(before, after)).toEqual({
      keywords: ["numbers", "place value"],
      ai_teaching: { hint_policy: "graduated", escalation_rules: ["distress, upset -> mentor"] },
    });
  });

  it("parses lists, lines, media kinds and base64", () => {
    expect(parseList("a, b\nb,,c ")).toEqual(["a", "b", "c"]);
    expect(parseLines(" a, b \n\n c")).toEqual(["a, b", "c"]);
    expect(mediaKindFor("image/svg+xml", "visual")).toBe("diagram");
    expect(mediaKindFor("image/jpeg", "visual")).toBe("image");
    expect(mediaKindFor("image/gif", "visual")).toBeNull();
    expect(mediaKindFor("audio/mpeg", "audio")).toBe("audio");
    expect(mediaKindFor("image/png", "audio")).toBeNull();
    expect(bytesToBase64(new TextEncoder().encode("ID3 ok"))).toBe(btoa("ID3 ok"));
    expect(clean({ ur: " ا ", en: "  " })).toEqual({ ur: "ا" });
    expect(rotate([1, 2, 3])).toEqual([2, 3, 1]);
  });
});
