// Study tools for middle, secondary and senior-secondary learners: a study planner, a revision queue
// and an exam-preparation view. Pure, no React — and built ONLY from data the API already returns:
//
//  - revision queue  <- knowledge states (`needs_review` / `at_risk`) + Today's `revision_due_count`
//  - study planner   <- the path's next step, due revision, units ready for their check, lessons
//                       already under way. Suggested, not saved: there is no plan-saving API yet.
//  - exam prep       <- the path's Taleem unit checks (availability, best score, pass mark). Board
//                       exam papers and timetables are not exposed by any API, so the view says so
//                       instead of inventing them.
import type { LocalizedText } from "../i18n/content";
import type { Direction, Locale } from "../i18n/config";
import type { Translator } from "../i18n/translate";
import { checkEntry, checkHref, type CheckEntry } from "../progression/view";
import type { UnitState } from "../progression/types";
import type { PathView } from "../progression/wire";
import { lessonHref } from "./chosenLesson";
import type { ObjectiveTitles } from "./objectiveName";
import type { KnowledgeView, TodayView } from "./types";

/** What the stage screens need from the interface locale (the page passes `useLocale()`'s values). */
export interface StageViewContext {
  t: Translator;
  locale: Locale;
  dir: Direction;
  formatNumber: (value: number) => string;
  formatPercent: (ratio: number) => string;
}

// ---- revision queue --------------------------------------------------------------------------------

export type RevisionState = "at_risk" | "needs_review";

export interface RevisionEntry {
  code: string;
  state: RevisionState;
  /** 0..1 */
  mastery: number;
  href: string;
}

export interface RevisionQueue {
  entries: RevisionEntry[];
  /** The server's due count can exceed the states we can list (it schedules ahead of the states). */
  dueCount: number;
  /** Due items the client cannot name yet. */
  unlisted: number;
}

function isRevisionState(state: string): state is RevisionState {
  return state === "at_risk" || state === "needs_review";
}

/** Most urgent first: at risk before needs review, then lowest mastery, then code (stable). */
export function revisionQueue(knowledge: KnowledgeView | null, today: TodayView | null): RevisionQueue {
  const entries: RevisionEntry[] = Object.entries(knowledge?.objectives ?? {})
    .filter(([, o]) => isRevisionState(o.state))
    .map(([code, o]) => ({
      code,
      state: o.state as RevisionState,
      mastery: Number.isFinite(o.mastery) ? Math.max(0, Math.min(1, o.mastery)) : 0,
      href: lessonHref(code),
    }))
    .sort(
      (a, b) =>
        (a.state === "at_risk" ? 0 : 1) - (b.state === "at_risk" ? 0 : 1) ||
        a.mastery - b.mastery ||
        (a.code < b.code ? -1 : a.code > b.code ? 1 : 0),
    );
  const dueCount = Math.max(entries.length, today?.revision_due_count ?? 0);
  return { entries, dueCount, unlisted: dueCount - entries.length };
}

// ---- titles ------------------------------------------------------------------------------------------

/** Objective titles from Today's read model plus every lesson on the path (path titles win). */
export function titlesFrom(today: TodayView | null, path: PathView | null): ObjectiveTitles {
  const out: Record<string, Record<string, string>> = { ...(today?.objective_titles ?? {}) };
  for (const s of path?.subjects ?? []) {
    for (const u of s.units) {
      for (const l of u.lessons) {
        if (l.objectiveCode && l.title) out[l.objectiveCode] = { [l.title.locale || "und"]: l.title.text };
      }
    }
  }
  return out;
}

// ---- study planner -------------------------------------------------------------------------------

export type PlanStepKind = "next" | "review" | "check" | "continue";

export interface PlanStep {
  kind: PlanStepKind;
  href: string;
  /** A lesson/unit title from the path, when there is one. */
  title: LocalizedText | null;
  /** The objective, when the step is a lesson (the view names it through `objectiveName`). */
  objectiveCode: string | null;
  subjectTitle: LocalizedText | null;
}

export const PLAN_LIMIT = 5;

export function studyPlan(path: PathView | null, revision: RevisionQueue, limit = PLAN_LIMIT): PlanStep[] {
  const steps: PlanStep[] = [];
  const seen = new Set<string>();
  const push = (step: PlanStep) => {
    if (steps.length >= limit || seen.has(step.href)) return;
    seen.add(step.href);
    steps.push(step);
  };
  const subjectOfUnit = new Map<string, LocalizedText | null>();
  for (const s of path?.subjects ?? []) for (const u of s.units) subjectOfUnit.set(u.key, s.title);

  const next = path?.nextStep;
  if (next) {
    const href = next.kind === "unit_check" && next.unitKey ? checkHref(next.unitKey) : "/student/session";
    push({ kind: "next", href, title: next.title, objectiveCode: null, subjectTitle: next.unitKey ? (subjectOfUnit.get(next.unitKey) ?? null) : null });
  }
  const firstReview = revision.entries[0];
  if (firstReview) push({ kind: "review", href: firstReview.href, title: null, objectiveCode: firstReview.code, subjectTitle: null });
  for (const s of path?.subjects ?? []) {
    for (const u of s.units) {
      if (u.state === "ready_for_check" && u.check.available) {
        push({ kind: "check", href: checkHref(u.key), title: u.title, objectiveCode: null, subjectTitle: s.title });
      }
    }
  }
  for (const s of path?.subjects ?? []) {
    for (const u of s.units) {
      if (u.state !== "in_progress") continue;
      for (const l of u.lessons) {
        if ((l.state === "in_progress" || l.state === "practised") && l.objectiveCode) {
          push({ kind: "continue", href: lessonHref(l.objectiveCode), title: l.title, objectiveCode: l.objectiveCode, subjectTitle: s.title });
        }
      }
    }
  }
  return steps;
}

// ---- exam preparation ----------------------------------------------------------------------------

export interface ExamUnit {
  key: string;
  title: LocalizedText | null;
  state: UnitState;
  lessons: number;
  lessonsMastered: number;
  /** The unit-check entry (start / continue / retake), or null while the check is not open yet. */
  entry: CheckEntry | null;
}

export interface ExamSubject {
  key: string;
  title: LocalizedText | null;
  units: ExamUnit[];
}

/** Every unit that has lessons, grouped by subject, with its Taleem unit-check status. */
export function examPrep(path: PathView | null, ctx: Pick<StageViewContext, "t" | "locale" | "formatPercent">, storedSittings?: ReadonlySet<string>): ExamSubject[] {
  return (path?.subjects ?? [])
    .map((s) => ({
      key: s.key,
      title: s.title,
      units: s.units
        .filter((u) => u.lessons.length > 0)
        .map((u) => ({
          key: u.key,
          title: u.title,
          state: u.state,
          lessons: u.lessons.length,
          lessonsMastered: u.lessons.filter((l) => l.state === "mastered").length,
          entry: checkEntry(u, ctx, storedSittings?.has(u.key) ?? false),
        })),
    }))
    .filter((s) => s.units.length > 0);
}
