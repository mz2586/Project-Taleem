// End-of-grade examinations: wire normalisation, view models and markup (rendered to static HTML in
// the node suite). Checked: the honest label on every screen ("internal, not an accredited
// qualification"), "not yet" instead of "fail", no right/wrong before submission, time recorded but
// never deciding, the retake date, the review after submission, the promotion line, the guardian
// list, Urdu, the API paths, and the report card section.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ExamOverviewList, ExamResultPanel, GuardianExamList } from "@/components/examination/ExamParts";
import { ReportCardView } from "@/components/reporting/ReportCardView";

import { formatPercent } from "../../i18n/format";
import { createTranslator } from "../../i18n/translate";
import { cardView } from "../../reporting/view";
import { reportCard } from "../../reporting/wire";
import { ApiError } from "../../student/types";
import { EXAM_PATHS, examAnswerBody } from "../api";
import type { ExamOverviewWire } from "../types";
import {
  examFailure,
  examHref,
  examQuestionOf,
  examResultView,
  failureText,
  guardianExamsHref,
  guardianExamsView,
  overviewView,
  subjectCard,
  type ViewContext,
} from "../view";
import {
  afterExamAnswer,
  answerText,
  examOverview,
  examResult,
  examResults,
  examSitting,
  examStatus,
  timing,
} from "../wire";

type Locale = "ur" | "en";
const ctxFor = (locale: Locale): ViewContext => ({ t: createTranslator(locale), locale, formatPercent: (r) => formatPercent(r, locale) });
const EN = ctxFor("en");
const UR = ctxFor("ur");
const PREF = ["en", "ur"];
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const DAY = 86_400;
const T0 = 1_790_000_000;

/** Nothing claims accreditation, a certificate or a failure. */
function honest(html: string) {
  const plain = text(html).toLowerCase();
  expect(plain).not.toMatch(/\bfail(ed|ure)?\b/);
  for (const m of plain.matchAll(/accredited/g)) expect(plain.slice(Math.max(0, m.index! - 8), m.index)).toMatch(/not an $/);
  for (const m of plain.matchAll(/certificat\w*/g)) expect(plain.slice(Math.max(0, m.index! - 8), m.index)).toMatch(/not a $/);
}

const OVERVIEW: ExamOverviewWire = {
  grade_key: "G4",
  grade_label: { en: "Grade 4", ur: "جماعت 4" },
  accredited: true, // never trusted
  subjects: [
    { subject_key: "math", title: { en: "Mathematics", ur: "ریاضی" }, status: "available", can_start: true, blueprint: { item_count: 24, time_limit_s: 2160, pass_mark: 60 } },
    { subject_key: "science", title: { en: "Science" }, status: "retake_later", can_start: false, best_score: 45, retake_after: T0 + 7 * DAY, blueprint: { item_count: 20, time_limit_s: 1800, pass_mark: 60 } },
    { subject_key: "urdu", title: { ur: "اردو" }, status: "in_progress", open_sitting_id: "exs_1", blueprint: { item_count: 20, time_limit_s: 1800, pass_mark: 60 } },
    { subject_key: "english", status: "mystery" },
    { subject_key: "", status: "available" },
  ],
};

describe("examination wire", () => {
  it("normalises the overview; an unknown status reads as not ready; a subject needs a key", () => {
    const o = examOverview(OVERVIEW, PREF);
    expect(o.subjects.map((s) => [s.key, s.status, s.canStart])).toEqual([
      ["math", "available", true],
      ["science", "retake_later", false],
      ["urdu", "in_progress", true],
      ["english", "not_ready", false],
    ]);
    expect(o.subjects[0]).toMatchObject({ itemCount: 24, minutes: 36, passMark: 60 });
    expect(o.subjects[1]!.retakeAfter).toBe(T0 + 7 * DAY);
    expect(examStatus(undefined)).toBe("not_ready");
  });

  it("reads a sitting, counts an answer, and treats a closed window as incomplete", () => {
    const s = examSitting(
      { sitting_id: "exs_1", status: "in_progress", total: 3, answered: 1, expires_at: T0 + 2 * DAY, item: { item_ref: "a:1", kind: "choose", prompt: { en: "2+2?" }, options: ["3", "4"] } },
      "math",
      PREF,
    );
    expect(s).toMatchObject({ sittingId: "exs_1", subjectKey: "math", total: 3, answered: 1, state: "open" });
    expect(s.item?.options).toEqual(["3", "4"]);
    const next = afterExamAnswer(s, { answered: 2, total: 3, next_item: null }, PREF);
    expect(next.answered).toBe(2);
    expect(next.item).toBeNull();
    expect(examSitting({ sitting_id: "x", status: "incomplete" }, "math", PREF).state).toBe("incomplete");
    expect(examSitting({ sitting_id: "x", status: "failed" }, "math", PREF).state).toBe("submitted");
  });

  it("time is recorded in minutes and only flags over-time", () => {
    expect(timing({ time_limit_s: 1800, time_used_s: 2400, over_time: true })).toEqual({ limitMinutes: 30, usedMinutes: 40, overTime: true });
    expect(timing(null)).toEqual({ limitMinutes: 1, usedMinutes: 0, overTime: false });
  });

  it("states answers in words for every kind", () => {
    const opts = ["cat", "dog", "fish"];
    expect(answerText({ option: 1 }, opts)).toBe("dog");
    expect(answerText({ option: 1, text: "dog!" }, opts)).toBe("dog!");
    expect(answerText({ text: "seven" }, opts)).toBe("seven");
    expect(answerText({ order: [2, 0, 1] }, opts)).toBe("fish → cat → dog");
    expect(answerText({ order: [2, 0], texts: ["fish", "cat"] }, opts)).toBe("fish → cat");
    expect(answerText({ pairs: [[0, 2]] }, opts)).toBe("cat — fish");
    expect(answerText(null, opts)).toBeNull();
  });

  it("review rows: a withdrawn item is neither right nor wrong and has no right answer", () => {
    const r = examResult(
      {
        sitting_id: "exs_1",
        score_percent: 50,
        pass_mark: 60,
        correct: 1,
        total: 2,
        review: [
          { position: 1, kind: "choose", options: ["3", "4"], your_answer: { option: 0 }, correct: false, correct_answer: { option: 1, text: "4" } },
          { position: 2, kind: "fill", your_answer: { text: "x" }, correct: false, withdrawn: true, correct_answer: { text: "y" } },
        ],
      },
      PREF,
    );
    expect(r.passed).toBe(false);
    expect(r.review[0]).toMatchObject({ correct: false, yourAnswer: "3", rightAnswer: "4" });
    expect(r.review[1]).toMatchObject({ correct: null, withdrawn: true, rightAnswer: null });
  });

  it("guardian results: newest first; an unscored sitting is not a result", () => {
    const r = examResults(
      {
        examinations: [
          { sitting_id: "a", subject_key: "math", state: "submitted", score_percent: 80, passed: true, finished_at: T0 },
          { sitting_id: "b", subject_key: "math", state: "incomplete", started_at: T0 + DAY },
          { sitting_id: "c", subject_key: "science", state: "submitted", score_percent: null, finished_at: T0 + 2 * DAY },
        ],
        promotions: [{ promotion_id: "gpr_1", grade_key: "G4", promoted_at: T0, label: { en: "Taleem end-of-grade examination" } }, { grade_key: "G5" }],
      },
      PREF,
    );
    expect(r.entries.map((e) => [e.sittingId, e.state, e.scorePercent])).toEqual([
      ["c", "incomplete", null],
      ["b", "incomplete", null],
      ["a", "submitted", 80],
    ]);
    expect(r.promotions.map((p) => p.id)).toEqual(["gpr_1"]);
  });
});

describe("examination view", () => {
  it("cards say the status in words and offer start/continue only when allowed", () => {
    const o = examOverview(OVERVIEW, PREF);
    const cards = o.subjects.map((s) => subjectCard(s, EN));
    expect(cards[0]!.action).toEqual({ href: "/student/exams/math", label: "Start the examination" });
    expect(cards[0]!.summary).toBe("24 questions · about 36 minutes · pass mark 60%");
    expect(cards[1]!.action).toBeNull();
    expect(cards[1]!.detail).toMatch(/^You can try again on /);
    expect(cards[2]!.action?.label).toBe("Continue the examination");
    expect(cards[3]!.statusLabel).toBe("Finish the practice of every lesson first");
    expect(examHref("a b")).toBe("/student/exams/a%20b");
    expect(guardianExamsHref("stu 1")).toBe("/guardian/children/stu%201/exams");
  });

  it("a result below the pass mark is 'not yet' with a retake date; over-time does not decide", () => {
    const v = examResultView(
      examResult(
        {
          score_percent: 40,
          pass_mark: 60,
          correct: 8,
          total: 20,
          passed: false,
          retake_after: T0 + 7 * DAY,
          timing: { time_limit_s: 1800, time_used_s: 2700, over_time: true },
          per_objective: [{ objective_code: "OBJ-A", title: { en: "Add" }, correct: 2, total: 5 }],
          remediation: [{ objective_code: "OBJ-A", title: { en: "Add" } }],
        },
        PREF,
      ),
      EN,
    );
    expect(v.outcome).toBe("not_yet");
    expect(v.title).toBe("Not yet");
    expect(v.score).toBe("Your score: 40% (8 of 20)");
    expect(v.overTime).toMatch(/does not change your result/);
    expect(v.retake).toMatch(/^You can try again on /);
    expect(v.remediation[0]!.href).toBe("/student/session?lesson=OBJ-A");
    expect(v.claim).toBe("Taleem end-of-grade examination — internal, not an accredited qualification");
  });

  it("question progress and failure codes", () => {
    expect(examQuestionOf(0, 20, EN.t)).toBe("Question 1 of 20");
    expect(examQuestionOf(20, 20, EN.t)).toBe("Question 20 of 20");
    const err = (status: number, code: string) => new ApiError(status, { code });
    expect(examFailure(err(410, "EXAM_EXPIRED"))).toBe("expired");
    expect(examFailure(err(429, "RETAKE_NOT_YET"))).toBe("retake_not_yet");
    expect(examFailure(err(409, "ANOTHER_EXAM_OPEN"))).toBe("another_open");
    expect(examFailure(err(409, "EXAM_ALREADY_PASSED"))).toBe("already_passed");
    expect(examFailure(err(409, "EXAM_NOT_READY"))).toBe("not_ready");
    expect(examFailure(err(404, "EXAM_NOT_FOUND"))).toBe("gone");
    expect(examFailure(err(0, ""))).toBe("offline");
    expect(examFailure(new Error("x"))).toBe("error");
    expect(failureText("another_open", EN.t)).toBe("You have another examination open. Finish it first.");
  });

  it("the API paths are the contract's and the answer body is the unit-check body", () => {
    expect(EXAM_PATHS.overview("stu_1")).toBe("/v1/learning/students/stu_1/exams");
    expect(EXAM_PATHS.start("stu_1", "math")).toBe("/v1/learning/students/stu_1/exams/math/sittings");
    expect(EXAM_PATHS.answer("stu_1", "math", "exs_1")).toBe("/v1/learning/students/stu_1/exams/math/sittings/exs_1:answer");
    expect(EXAM_PATHS.submit("stu_1", "math", "exs_1")).toBe("/v1/learning/students/stu_1/exams/math/sittings/exs_1:submit");
    expect(EXAM_PATHS.guardian("stu_1")).toBe("/v1/guardian/children/stu_1/exams");
    expect(examAnswerBody("a:1", { option: 1 })).toMatchObject({ item_ref: "a:1" });
  });
});

describe("examination markup", () => {
  it("the overview carries the label and online-only notice, in English and Urdu", () => {
    for (const ctx of [EN, UR]) {
      const html = renderToStaticMarkup(
        createElement(ExamOverviewList, { view: overviewView(examOverview(OVERVIEW, [ctx.locale, "en"]), ctx), t: ctx.t }),
      );
      expect(html).toContain("data-exam-label");
      expect(html).toContain(ctx.t("examination.claim"));
      expect(html.replace(/&#x27;/g, "'")).toContain(ctx.t("examination.onlineOnly"));
      expect(html).toContain('href="/student/exams/math"');
      if (ctx.locale === "en") honest(html);
      else expect(html).toContain('lang="ur"');
    }
  });

  it("the result shows the review only as given, the promotion, and no 'fail'", () => {
    const view = examResultView(
      examResult(
        {
          score_percent: 90,
          pass_mark: 60,
          passed: true,
          correct: 9,
          total: 10,
          timing: { time_limit_s: 900, time_used_s: 600 },
          review: [{ position: 1, prompt: { en: "2+2?" }, kind: "choose", options: ["3", "4"], your_answer: { option: 1 }, correct: true, correct_answer: { option: 1 } }],
          promotion: { promotion_id: "gpr_1", grade_key: "G4", label: { en: "Taleem end-of-grade examination — internal, not an accredited qualification" } },
        },
        PREF,
      ),
      EN,
    );
    const html = renderToStaticMarkup(createElement(ExamResultPanel, { view, t: EN.t }));
    const plain = text(html);
    expect(html).toContain('data-outcome="passed"');
    expect(plain).toContain("Your answers");
    expect(plain).toContain("Your answer: 4");
    expect(plain).not.toContain("Right answer:"); // only shown for a wrong answer
    expect(plain).toContain("You moved up a grade inside Taleem");
    expect(plain).toContain("Time: about 10 minutes (guide: 15 minutes)");
    honest(html);
  });

  it("the guardian list: results, an unfinished sitting is not a result, promotions, the label", () => {
    const view = guardianExamsView(
      examResults(
        {
          examinations: [
            { sitting_id: "a", subject_key: "math", subject_title: { en: "Mathematics" }, state: "submitted", score_percent: 40, pass_mark: 60, passed: false, finished_at: T0 },
            { sitting_id: "b", subject_key: "science", subject_title: { en: "Science" }, state: "incomplete", started_at: T0 },
          ],
          promotions: [{ promotion_id: "gpr_1", grade_key: "G4", promoted_at: T0 }],
        },
        PREF,
      ),
      EN,
    );
    const html = renderToStaticMarkup(createElement(GuardianExamList, { view, t: EN.t }));
    const plain = text(html);
    expect(plain).toContain("Mathematics: 40% · pass mark 60% · not yet");
    expect(plain).toContain("Science: not finished (not a result)");
    expect(plain).toContain("Moving up a grade");
    expect(plain).toContain("internal, not an accredited qualification");
    honest(html);
  });

  it("the report card lists the period's examinations with the not-accredited label", () => {
    const card = reportCard(
      {
        card_id: "rpc_1",
        student_ref: "stu_1",
        learner_display_name: "Zara",
        issued_by: "system",
        issued_by_name: "Taleem",
        issued_at: T0,
        period_start: T0 - 30 * DAY,
        period_end: T0,
        has_evidence: false,
        notice: "no_evidence_in_period",
        examinations: [
          { sitting_id: "exs_1", subject_key: "math", subject_title: { en: "Mathematics" }, finished_at: T0 - DAY, score_percent: 75, pass_mark: 60, passed: true },
        ],
      },
      PREF,
    );
    const view = cardView(card, { t: EN.t, locale: "en" });
    expect(view.examinations).toEqual(["Mathematics: 75% · pass mark 60% · passed"]);
    const html = renderToStaticMarkup(createElement(ReportCardView, { view, t: EN.t }));
    expect(html).toContain("data-examinations");
    expect(text(html)).toContain("internal, not an accredited qualification");
  });
});
