// Study hub and learning-history panels, rendered to static HTML (react-dom/server; no jsdom):
// RTL rendering in Urdu with locale-aware numerals, honest empty states, "could not load" kept
// apart from "empty", and nothing invented when the API has no data.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ExamPrep, GuardianAssistHint, HistorySections, RevisionQueueList, StudyPlanner } from "@/components/student/StagePanels";

import type { Locale } from "../../i18n/config";
import { directionOf } from "../../i18n/config";
import { formatNumber, formatPercent, type DigitStyle } from "../../i18n/format";
import { createTranslator } from "../../i18n/translate";
import { academicRecord, pathView } from "../../progression/wire";
import { historyModel } from "../history";
import { examPrep, revisionQueue, studyPlan, titlesFrom, type StageViewContext } from "../studyTools";
import type { KnowledgeView, TodayView } from "../types";
import { G7_PATH, G11_PATH, KG_PATH } from "./stageFixtures";

const PREF = ["en", "ur"];

function ctxFor(locale: Locale, digits: DigitStyle = "western"): StageViewContext {
  return {
    t: createTranslator(locale, digits),
    locale,
    dir: directionOf(locale),
    formatNumber: (n) => formatNumber(n, locale, { digits }),
    formatPercent: (r) => formatPercent(r, locale, { digits }),
  };
}

const html = (el: Parameters<typeof renderToStaticMarkup>[0]) => renderToStaticMarkup(el);

/** Inline styles must use logical properties only, so RTL mirrors with no overrides. */
function physicalProperties(markup: string): string[] {
  const styles = [...markup.matchAll(/style="([^"]*)"/g)].map((m) => m[1]!);
  return styles.flatMap((s) => s.split(";").map((d) => d.split(":")[0]!.trim())).filter((p) => /(^|-)(left|right)$/.test(p) || p === "float");
}

const knowledge: KnowledgeView = {
  student_ref: "s",
  objectives: {
    "SCI-G7-1": { mastery: 0.9, uncertainty: 0.1, state: "mastered" },
    "MATH-G7-1": { mastery: 0.55, uncertainty: 0.2, state: "needs_review" },
    "SCI-G7-2": { mastery: 0.3, uncertainty: 0.3, state: "at_risk" },
  },
};
const today: TodayView = {
  next_action: { objective_code: null, reason: "next" },
  mastery_summary: { mastered: 1, in_progress: 2, total: 3 },
  revision_due_count: 3,
  objective_titles: {},
};

describe("revision queue", () => {
  it("orders at-risk before needs-review and counts what it cannot list yet", () => {
    const q = revisionQueue(knowledge, today);
    expect(q.entries.map((e) => e.code)).toEqual(["SCI-G7-2", "MATH-G7-1"]);
    expect(q.entries[0]!.href).toBe("/student/session?lesson=SCI-G7-2");
    expect(q).toMatchObject({ dueCount: 3, unlisted: 1 });
  });

  it("is empty — not invented — with nothing due", () => {
    expect(revisionQueue({ student_ref: "s", objectives: {} }, null)).toEqual({ entries: [], dueCount: 0, unlisted: 0 });
  });
});

describe("study planner and exam prep (G7)", () => {
  const g7 = pathView(G7_PATH, PREF);
  const q = revisionQueue(knowledge, today);

  it("suggests the next step, then revision, ready checks and lessons under way", () => {
    const plan = studyPlan(g7, q);
    expect(plan.map((s) => s.kind)).toEqual(["next", "review", "continue"]);
    expect(plan[0]!.href).toBe("/student/subjects/science.u1/check");
    // The ready science check is the same link as the next step, so it is not listed twice.
    expect(new Set(plan.map((s) => s.href)).size).toBe(plan.length);
  });

  it("lists every unit with lessons and its Taleem unit-check status", () => {
    const exam = examPrep(g7, ctxFor("en"));
    expect(exam.map((s) => s.key)).toEqual(["science", "math"]); // English has no lessons yet
    expect(exam[0]!.units[0]!.entry?.href).toBe("/student/subjects/science.u1/check");
    expect(exam[1]!.units[0]!.entry).toBeNull();
  });

  it("renders the hub in English, saying what is not available yet", () => {
    const ctx = ctxFor("en");
    const out = html(createElement(StudyPlanner, { steps: studyPlan(g7, q), titles: titlesFrom(today, g7), ctx }));
    expect(out).toContain("Study planner");
    expect(out).toContain("Saving your own plan is not available yet");
    const exam = html(createElement(ExamPrep, { subjects: examPrep(g7, ctx), ctx }));
    expect(exam).toContain("not board exams");
    expect(exam).toContain("Board exam papers and timetables are not available");
    expect(exam).toContain("Opens when you have practised every lesson");
  });
});

describe("RTL rendering (Urdu)", () => {
  const ur = ctxFor("ur", "native");
  const g11 = pathView(G11_PATH, ["ur", "en"]) // an Urdu interface prefers Urdu titles;
  const model = historyModel({
    path: g11,
    record: academicRecord({ lessons_mastered: 3 }, PREF),
    knowledge: { student_ref: "s", objectives: { "CHE-11-1": { mastery: 0.4, uncertainty: 0.2, state: "needs_review" } } },
    today: null,
    progress: null,
  });
  const out = html(createElement(HistorySections, { model, titles: titlesFrom(null, g11), ctx: ur }));

  it("marks the history right-to-left and uses Urdu copy", () => {
    expect(out).toMatch(/^<div dir="rtl"/);
    expect(out).toContain("مکمل کیے گئے اسباق");
    expect(out).toContain("مضمون وار عبور");
    expect(out).toContain("دہرائی باقی");
  });

  it("formats numbers with the locale helpers (Urdu digits when asked for)", () => {
    expect(out).toContain("عبور والے اسباق: ۳");
    expect(out).toContain("مزید ۲ آپ کے ریکارڈ میں");
    expect(out).not.toMatch(/عبور والے اسباق: 3/);
  });

  it("keeps lesson titles in their own language and direction inside the Urdu page", () => {
    expect(out).toContain('<span lang="en" dir="ltr">Vector addition</span>');
    expect(out).toContain('<span lang="ur" dir="rtl">طبیعیات</span>');
  });

  it("uses logical properties only", () => {
    expect(physicalProperties(out)).toEqual([]);
    const study = html(createElement(RevisionQueueList, { queue: revisionQueue(knowledge, today), titles: {}, ctx: ur }));
    expect(physicalProperties(study)).toEqual([]);
  });

  it("renders the early-years grown-up hint in Urdu", () => {
    const hint = html(createElement(GuardianAssistHint, { ctx: { t: ur.t } }));
    expect(hint).toContain("کسی بڑے کے ساتھ سیکھیں");
    expect(hint).toContain('aria-labelledby="grown-up-title"');
  });
});

describe("empty states", () => {
  const en = ctxFor("en");

  it("a learner with nothing yet sees empty states, not zeros or made-up rows", () => {
    const empty = pathView({ grade: 0, grade_key: "KG", subjects: [] } as never, PREF);
    const model = historyModel({ path: empty, record: academicRecord({}, PREF), knowledge: { student_ref: "s", objectives: {} }, today: null, progress: null });
    const out = html(createElement(HistorySections, { model, titles: {}, ctx: en }));
    expect(out).toContain("No lessons completed yet");
    expect(out).toContain("No subjects yet");
    expect(out).toContain("Nothing due to revise");
    expect(out).not.toContain("<li");
    expect(out).not.toContain("data-unavailable");
  });

  it("a source that could not load says so instead of looking empty", () => {
    const model = historyModel({ path: null, record: null, knowledge: null, today: null, progress: null });
    const out = html(createElement(HistorySections, { model, titles: {}, ctx: en }));
    expect(out.match(/data-unavailable/g)).toHaveLength(3);
    expect(out).toContain("This part could not load right now.");
    expect(out).not.toContain("No lessons completed yet");
  });

  it("study panels: empty planner, revision and exam prep", () => {
    const kgNothing = pathView({ ...KG_PATH, subjects: [], next_step: null }, PREF);
    const queue = revisionQueue({ student_ref: "s", objectives: {} }, null);
    expect(html(createElement(StudyPlanner, { steps: studyPlan(kgNothing, queue), titles: {}, ctx: en }))).toContain("Nothing to plan yet");
    expect(html(createElement(RevisionQueueList, { queue, titles: {}, ctx: en }))).toContain("Nothing to revise");
    expect(html(createElement(ExamPrep, { subjects: examPrep(kgNothing, en), ctx: en }))).toContain("No unit checks yet");
    expect(html(createElement(StudyPlanner, { steps: null, titles: {}, ctx: en }))).toContain("This part could not load right now.");
  });
});

describe("history model", () => {
  it("merges the record's mastered lessons with the path's, without duplicates", () => {
    const g7 = pathView(G7_PATH, PREF);
    const record = academicRecord({ lessons_mastered: [{ lesson_id: "S1", objective_code: "SCI-G7-1", title: { en: "Plant cells" } }] }, PREF);
    const model = historyModel({ path: g7, record, knowledge: null, today: null, progress: null });
    expect(model.lessons!.map((l) => l.objectiveCode)).toEqual(["SCI-G7-1"]);
    expect(model.lessons![0]!.subjectTitle?.text).toBe("General Science");
    expect(model.lessonsCount).toBe(1);
  });

  it("averages the engine's mastery per subject only where it has values", () => {
    const g7 = pathView(G7_PATH, PREF);
    const progress = {
      student_ref: "s",
      objectives_mastered: 1,
      objectives_in_progress: 1,
      total_attempts: 4,
      accuracy: 0.5,
      misconceptions_detected: 0,
      misconceptions_cleared: 0,
      reviews_scheduled: 0,
      events_by_type: {},
      objective_mastery: { "SCI-G7-1": 0.9, "SCI-G7-2": 0.5 },
    };
    const model = historyModel({ path: g7, record: null, knowledge: null, today: null, progress });
    const [science, math, english] = model.subjects!;
    expect(science).toMatchObject({ lessons: 2, mastered: 1, practised: 1, ratio: 0.5 });
    expect(science!.averageMastery).toBeCloseTo(0.7);
    expect(math!.averageMastery).toBeNull();
    expect(english).toMatchObject({ lessons: 0, ratio: 0 });
  });
});
