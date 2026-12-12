// Normalising the examination wire into plain values. Pure.
//
// Honesty rules applied at the edge:
// - `accredited` is never read as true: an examination is internal to Taleem, whatever a field says;
// - an unknown subject status reads as "not ready" — never as available or passed;
// - an expired unfinished sitting is `incomplete`, never a failure;
// - "passed" comes from the server; it is derived from the pass mark only when the flag is absent;
// - a review row's right/wrong exists only for a submitted sitting (the server sends none before).
import type { LocalizedText } from "../i18n/content";
import type { AnswerResultWire } from "../progression/types";
import { checkItem, localized, toSeconds, type CheckItemView } from "../progression/wire";
import type {
  ExamOverviewWire,
  ExamPromotionWire,
  ExamRecordEntryWire,
  ExamResultsWire,
  ExamResultWire,
  ExamReviewWire,
  ExamSittingWire,
  ExamStatus,
  ExamTimingWire,
} from "./types";

export const DEFAULT_EXAM_PASS_MARK = 60;

function count(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0;
}

function pct(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return Math.max(0, Math.min(100, Math.round(value)));
}

function str(value: unknown): string {
  return typeof value === "string" ? value : "";
}

const STATUSES: readonly ExamStatus[] = ["not_examinable", "not_ready", "available", "in_progress", "passed", "retake_later", "busy"];

export function examStatus(raw: string | null | undefined): ExamStatus {
  return STATUSES.includes(raw as ExamStatus) ? (raw as ExamStatus) : "not_ready";
}

// ---- timing ---------------------------------------------------------------------------------------

export interface Timing {
  limitMinutes: number;
  usedMinutes: number;
  overTime: boolean;
}

export function timing(wire: ExamTimingWire | null | undefined): Timing {
  const w = wire ?? {};
  const limit = count(w.time_limit_s);
  const used = typeof w.time_used_s === "number" && w.time_used_s > 0 ? w.time_used_s : 0;
  return {
    limitMinutes: Math.max(1, Math.round(limit / 60)),
    usedMinutes: Math.max(used > 0 ? 1 : 0, Math.round(used / 60)),
    overTime: w.over_time === true,
  };
}

// ---- promotion ------------------------------------------------------------------------------------

export interface Promotion {
  id: string;
  gradeKey: string;
  at: number | null;
  label: LocalizedText | null;
}

export function promotion(wire: ExamPromotionWire | null | undefined, preference: readonly string[]): Promotion | null {
  if (!wire || !str(wire.promotion_id)) return null;
  return { id: str(wire.promotion_id), gradeKey: str(wire.grade_key), at: toSeconds(wire.promoted_at), label: localized(wire.label, preference) };
}

// ---- overview -------------------------------------------------------------------------------------

export interface ExamSubject {
  key: string;
  title: LocalizedText | null;
  status: ExamStatus;
  canStart: boolean;
  openSittingId: string | null;
  bestScore: number | null;
  passed: boolean;
  retakeAfter: number | null;
  itemCount: number;
  minutes: number;
  passMark: number;
}

export interface ExamOverview {
  gradeLabel: LocalizedText | null;
  openSittingId: string | null;
  openSubjectKey: string | null;
  subjects: ExamSubject[];
  promotion: Promotion | null;
}

export function examOverview(wire: ExamOverviewWire | null | undefined, preference: readonly string[]): ExamOverview {
  const w = wire ?? {};
  return {
    gradeLabel: localized(w.grade_label, preference),
    openSittingId: str(w.open_sitting_id) || null,
    openSubjectKey: str(w.open_subject_key) || null,
    subjects: (w.subjects ?? [])
      .filter((s) => str(s.subject_key))
      .map((s) => {
        const bp = s.blueprint ?? {};
        const status = examStatus(s.status);
        return {
          key: str(s.subject_key),
          title: localized(s.title, preference),
          status,
          // Start only when the server says so; continuing an open sitting is always allowed.
          canStart: s.can_start === true || status === "in_progress",
          openSittingId: str(s.open_sitting_id) || null,
          bestScore: pct(s.best_score),
          passed: s.passed === true,
          retakeAfter: toSeconds(s.retake_after),
          itemCount: count(bp.item_count),
          minutes: Math.max(1, Math.round(count(bp.time_limit_s) / 60)),
          passMark: pct(bp.pass_mark) ?? DEFAULT_EXAM_PASS_MARK,
        };
      }),
    promotion: promotion(w.promotion, preference),
  };
}

// ---- sitting --------------------------------------------------------------------------------------

export type ExamSittingState = "open" | "submitted" | "incomplete";

export interface ExamSittingView {
  sittingId: string;
  subjectKey: string;
  expiresAt: number | null;
  total: number;
  answered: number;
  passMark: number;
  timing: Timing;
  item: CheckItemView | null;
  state: ExamSittingState;
}

export function examSittingState(raw: string | null | undefined): ExamSittingState {
  if (raw === "passed" || raw === "failed") return "submitted";
  if (raw === "incomplete") return "incomplete";
  return "open";
}

export function examSitting(wire: ExamSittingWire, subjectKey: string, preference: readonly string[]): ExamSittingView {
  const total = count(wire.total);
  return {
    sittingId: wire.sitting_id,
    subjectKey: str(wire.subject_key) || subjectKey,
    expiresAt: toSeconds(wire.expires_at),
    total,
    answered: Math.min(count(wire.answered), total || Number.MAX_SAFE_INTEGER),
    passMark: pct(wire.pass_mark) ?? DEFAULT_EXAM_PASS_MARK,
    timing: timing(wire.timing),
    item: checkItem(wire.item, preference),
    state: examSittingState(wire.status),
  };
}

export function afterExamAnswer(s: ExamSittingView, wire: AnswerResultWire | null | undefined, preference: readonly string[]): ExamSittingView {
  const w = wire ?? {};
  const total = count(w.total) || s.total;
  const answered = Math.min(typeof w.answered === "number" ? count(w.answered) : s.answered + 1, total);
  return { ...s, total, answered, item: checkItem(w.next_item, preference) };
}

// ---- result ---------------------------------------------------------------------------------------

export interface ReviewRow {
  position: number;
  prompt: LocalizedText | null;
  kind: string;
  options: string[];
  leftCount: number;
  /** null: withdrawn or unanswered (never shown as right or wrong). */
  correct: boolean | null;
  withdrawn: boolean;
  yourAnswer: string | null;
  rightAnswer: string | null;
}

export interface ExamResult {
  sittingId: string;
  subjectKey: string;
  subjectTitle: LocalizedText | null;
  scorePercent: number;
  passed: boolean;
  passMark: number;
  correct: number;
  total: number;
  timing: Timing;
  perObjective: Array<{ code: string; title: LocalizedText | null; correct: number; total: number }>;
  remediation: Array<{ code: string; title: LocalizedText | null }>;
  review: ReviewRow[];
  canRetake: boolean;
  retakeAfter: number | null;
  promotion: Promotion | null;
}

/** An answer as words: a chosen option's text, typed text, an order of option texts, or pairs
 * (both sides of a pair are option indices, as in the item interaction contract). */
export function answerText(
  answer: { option?: number; text?: string; order?: number[]; texts?: string[]; pairs?: number[][] } | null | undefined,
  options: readonly string[],
): string | null {
  if (!answer) return null;
  const opt = (i: number) => options[i] ?? `#${i + 1}`;
  if (typeof answer.text === "string" && answer.text && typeof answer.option !== "number") return answer.text;
  if (typeof answer.option === "number") return typeof answer.text === "string" && answer.text ? answer.text : opt(answer.option);
  if (Array.isArray(answer.texts) && answer.texts.length) return answer.texts.join(" → ");
  if (Array.isArray(answer.order)) return answer.order.map(opt).join(" → ");
  if (Array.isArray(answer.pairs)) {
    return answer.pairs
      .filter((p) => Array.isArray(p) && p.length === 2)
      .map(([l, r]) => `${opt(l ?? 0)} — ${opt(r ?? 0)}`)
      .join("; ");
  }
  return null;
}

function reviewRow(r: ExamReviewWire, i: number, preference: readonly string[]): ReviewRow {
  const options = Array.isArray(r.options) ? r.options.map(String) : [];
  const leftCount = count(r.left_count);
  const withdrawn = r.withdrawn === true;
  return {
    position: count(r.position) || i + 1,
    prompt: localized(r.prompt, preference),
    kind: str(r.kind),
    options,
    leftCount,
    correct: withdrawn || typeof r.correct !== "boolean" ? null : r.correct,
    withdrawn,
    yourAnswer: answerText(r.your_answer, options),
    rightAnswer: withdrawn ? null : answerText(r.correct_answer, options),
  };
}

export function examResult(wire: ExamResultWire | null | undefined, preference: readonly string[]): ExamResult {
  const w = wire ?? {};
  const perObjective = (w.per_objective ?? []).map((o) => {
    const total = count(o.total);
    return { code: str(o.objective_code), title: localized(o.title, preference), correct: Math.min(count(o.correct), total), total };
  });
  const passMark = pct(w.pass_mark) ?? DEFAULT_EXAM_PASS_MARK;
  const scorePercent = pct(w.score_percent) ?? 0;
  return {
    sittingId: str(w.sitting_id),
    subjectKey: str(w.subject_key),
    subjectTitle: localized(w.subject_title, preference),
    scorePercent,
    passed: typeof w.passed === "boolean" ? w.passed : scorePercent >= passMark,
    passMark,
    correct: count(w.correct),
    total: count(w.total),
    timing: timing(w.timing),
    perObjective,
    remediation: (w.remediation ?? []).map((r) => ({ code: str(r.objective_code), title: localized(r.title, preference) })),
    review: (w.review ?? []).map((r, i) => reviewRow(r, i, preference)),
    canRetake: w.can_retake === true,
    retakeAfter: toSeconds(w.retake_after),
    promotion: promotion(w.promotion, preference),
  };
}

// ---- results (guardian / record) ------------------------------------------------------------------

export interface ExamRecordEntry {
  sittingId: string;
  subjectKey: string;
  subjectTitle: LocalizedText | null;
  at: number | null;
  state: "submitted" | "incomplete";
  scorePercent: number | null;
  passed: boolean;
  passMark: number;
}

export interface ExamResults {
  entries: ExamRecordEntry[];
  promotions: Promotion[];
}

function entry(e: ExamRecordEntryWire, preference: readonly string[]): ExamRecordEntry {
  const scored = typeof e.score_percent === "number";
  const state = str(e.state) === "submitted" && scored ? "submitted" : "incomplete";
  return {
    sittingId: str(e.sitting_id),
    subjectKey: str(e.subject_key),
    subjectTitle: localized(e.subject_title, preference),
    at: toSeconds(e.finished_at) ?? toSeconds(e.started_at),
    state,
    scorePercent: state === "submitted" ? pct(e.score_percent) : null,
    passed: state === "submitted" && e.passed === true,
    passMark: pct(e.pass_mark) ?? DEFAULT_EXAM_PASS_MARK,
  };
}

/** Newest first. */
export function examResults(wire: ExamResultsWire | null | undefined, preference: readonly string[]): ExamResults {
  const w = wire ?? {};
  const entries = (w.examinations ?? []).map((e) => entry(e, preference));
  entries.sort((a, b) => (b.at ?? 0) - (a.at ?? 0));
  return {
    entries,
    promotions: (w.promotions ?? []).map((p) => promotion(p, preference)).filter((p): p is Promotion => p !== null),
  };
}
