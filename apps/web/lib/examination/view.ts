// View models for the examination screens. Pure: every string the screens show is decided here (from
// the catalog), so the honesty rules are unit-tested without a browser:
// - every examination screen carries "Taleem end-of-grade examination — internal, not an accredited
//   qualification"; nothing claims accreditation, a board result or a certificate;
// - a result below the pass mark is "not yet", with what to practise and when to try again — never
//   "fail"; an unfinished sitting is "not finished", never a result;
// - time is recorded and shown, and never changes the outcome;
// - right/wrong is shown only for a submitted sitting (the review).
import { formatDate } from "../guardian/format";
import type { Locale } from "../i18n/config";
import type { LocalizedText } from "../i18n/content";
import type { Translator } from "../i18n/translate";
import { pct, titleOr, type ViewContext } from "../progression/view";
import { lessonHref } from "../student/chosenLesson";
import { ApiError } from "../student/types";
import type { ExamStatus } from "./types";
import type { ExamOverview, ExamResult, ExamResults, ExamSubject, Promotion } from "./wire";

export type { ViewContext };

export const EXAMS_HREF = "/student/exams";

export function examHref(subjectKey: string): string {
  return `${EXAMS_HREF}/${encodeURIComponent(subjectKey)}`;
}

export function guardianExamsHref(studentRef: string): string {
  return `/guardian/children/${encodeURIComponent(studentRef)}/exams`;
}

const STATUS_SYMBOL: Record<ExamStatus, string> = {
  not_examinable: "–",
  not_ready: "○",
  available: "⚑",
  in_progress: "◐",
  passed: "★",
  retake_later: "🌱",
  busy: "⏸",
};

// ---- overview -------------------------------------------------------------------------------------

export interface SubjectCard {
  key: string;
  title: LocalizedText;
  status: ExamStatus;
  symbol: string;
  statusLabel: string;
  summary: string | null;
  detail: string | null;
  action: { href: string; label: string } | null;
}

export function subjectCard(s: ExamSubject, ctx: ViewContext): SubjectCard {
  const { t } = ctx;
  let detail: string | null = null;
  if (s.status === "retake_later" && s.retakeAfter !== null) detail = t("examination.retakeOn", { date: formatDate(s.retakeAfter, ctx.locale) });
  else if (s.bestScore !== null && s.status !== "in_progress") detail = t("examination.bestScore", { score: pct(ctx, s.bestScore) });
  const action =
    s.status === "in_progress"
      ? { href: examHref(s.key), label: t("examination.continue") }
      : s.canStart && s.status === "available"
        ? { href: examHref(s.key), label: t("examination.start") }
        : null;
  return {
    key: s.key,
    title: titleOr(s.title, s.key),
    status: s.status,
    symbol: STATUS_SYMBOL[s.status],
    statusLabel: t(`examination.status.${s.status}`),
    summary:
      s.itemCount > 0 && s.status !== "not_examinable"
        ? t("examination.summary", { items: s.itemCount, minutes: s.minutes, mark: pct(ctx, s.passMark) })
        : null,
    detail,
    action,
  };
}

export interface OverviewView {
  intro: string | null;
  cards: SubjectCard[];
  promotion: { title: string; body: string } | null;
  claim: string;
  notice: string;
  onlineOnly: string;
}

export function promotionLine(p: Promotion, t: Translator): { title: string; body: string } {
  return { title: t("examination.result.promotedTitle"), body: t("examination.result.promotedBody", { label: p.label?.text ?? t("examination.claim") }) };
}

export function overviewView(o: ExamOverview, ctx: ViewContext): OverviewView {
  const { t } = ctx;
  return {
    intro: o.gradeLabel ? t("examination.gradeIntro", { grade: o.gradeLabel.text }) : null,
    cards: o.subjects.map((s) => subjectCard(s, ctx)),
    promotion: o.promotion ? promotionLine(o.promotion, t) : null,
    claim: t("examination.claim"),
    notice: t("examination.notice"),
    onlineOnly: t("examination.onlineOnly"),
  };
}

// ---- sitting --------------------------------------------------------------------------------------

export function examQuestionOf(answered: number, total: number, t: Translator): string {
  const n = total > 0 ? Math.min(answered + 1, total) : answered + 1;
  return t("examination.questionOf", { current: n, total: Math.max(total, n) });
}

export function offlineMessage(inSitting: boolean, t: Translator): { title: string; body: string } {
  return { title: t("examination.offlineTitle"), body: t(inSitting ? "examination.offlineBodySitting" : "examination.offlineBody") };
}

export function windowNote(expiresAt: number | null, locale: Locale, t: Translator): string | null {
  return expiresAt === null ? null : t("examination.windowNote", { date: formatDate(expiresAt, locale) });
}

// ---- result ---------------------------------------------------------------------------------------

export interface ExamResultView {
  outcome: "passed" | "not_yet";
  title: string;
  body: string;
  score: string;
  passMark: string;
  time: string;
  overTime: string | null;
  breakdown: Array<{ code: string; title: LocalizedText; line: string; allRight: boolean }>;
  remediation: Array<{ code: string; title: LocalizedText; href: string; action: string }>;
  review: Array<{
    position: number;
    prompt: LocalizedText | null;
    mark: { symbol: string; label: string } | null;
    yourAnswer: string;
    rightAnswer: string | null;
    note: string | null;
  }>;
  retake: string | null;
  promotion: { title: string; body: string } | null;
  claim: string;
  notice: string;
}

export function examResultView(r: ExamResult, ctx: ViewContext): ExamResultView {
  const { t } = ctx;
  const untitled = (code: string) => t("progression.path.untitledLesson", { code: code || "—" });
  return {
    outcome: r.passed ? "passed" : "not_yet",
    title: t(r.passed ? "examination.result.passedTitle" : "examination.result.notYetTitle"),
    body: t(r.passed ? "examination.result.passedBody" : "examination.result.notYetBody"),
    score: t("examination.result.score", { score: pct(ctx, r.scorePercent), correct: r.correct, total: r.total }),
    passMark: t("examination.result.passMark", { mark: pct(ctx, r.passMark) }),
    time: t("examination.result.time", { used: r.timing.usedMinutes, limit: r.timing.limitMinutes }),
    overTime: r.timing.overTime ? t("examination.result.overTime") : null,
    breakdown: r.perObjective.map((o) => ({
      code: o.code,
      title: titleOr(o.title, untitled(o.code)),
      line: t("examination.result.objectiveLine", { correct: o.correct, total: o.total }),
      allRight: o.total > 0 && o.correct === o.total,
    })),
    remediation: r.remediation.map((x) => ({
      code: x.code,
      title: titleOr(x.title, untitled(x.code)),
      href: lessonHref(x.code),
      action: t("examination.result.practise"),
    })),
    review: r.review.map((row) => ({
      position: row.position,
      prompt: row.prompt,
      mark:
        row.correct === null
          ? null
          : row.correct
            ? { symbol: "✓", label: t("examination.result.right") }
            : { symbol: "○", label: t("examination.result.notRight") },
      yourAnswer: t("examination.result.yourAnswer", { answer: row.yourAnswer ?? t("examination.result.noAnswer") }),
      rightAnswer: row.rightAnswer !== null && row.correct === false ? t("examination.result.rightAnswer", { answer: row.rightAnswer }) : null,
      note: row.withdrawn ? t("examination.result.withdrawn") : null,
    })),
    retake: r.passed ? null : r.retakeAfter !== null ? t("examination.retakeOn", { date: formatDate(r.retakeAfter, ctx.locale) }) : null,
    promotion: r.promotion ? promotionLine(r.promotion, t) : null,
    claim: t("examination.claim"),
    notice: t("examination.notice"),
  };
}

// ---- guardian -------------------------------------------------------------------------------------

export interface GuardianExamsView {
  lines: Array<{ key: string; text: string; when: string | null; passed: boolean; finished: boolean }>;
  promotions: Array<{ key: string; title: string; body: string; when: string | null }>;
  claim: string;
}

export function guardianExamsView(r: ExamResults, ctx: ViewContext): GuardianExamsView {
  const { t } = ctx;
  return {
    lines: r.entries.map((e, i) => {
      const subject = (e.subjectTitle ?? { text: e.subjectKey || "—" }).text;
      const when = e.at !== null ? t("examination.guardian.on", { date: formatDate(e.at, ctx.locale) }) : null;
      return {
        key: e.sittingId || `exam-${i}`,
        finished: e.state === "submitted",
        passed: e.passed,
        when,
        text:
          e.state === "submitted" && e.scorePercent !== null
            ? t("examination.guardian.line", {
                subject,
                score: pct(ctx, e.scorePercent),
                mark: pct(ctx, e.passMark),
                outcome: t(e.passed ? "examination.guardian.outcomePassed" : "examination.guardian.outcomeNotYet"),
              })
            : t("examination.guardian.notFinished", { subject }),
      };
    }),
    promotions: r.promotions.map((p) => ({
      key: p.id,
      ...promotionLine(p, t),
      when: p.at !== null ? t("examination.guardian.on", { date: formatDate(p.at, ctx.locale) }) : null,
    })),
    claim: t("examination.claim"),
  };
}

// ---- failures -------------------------------------------------------------------------------------

export type ExamFailure =
  | "offline"
  | "signed-out"
  | "expired"
  | "retake_not_yet"
  | "not_ready"
  | "already_passed"
  | "another_open"
  | "gone"
  | "error";

export function examFailure(error: unknown): ExamFailure {
  if (!(error instanceof ApiError)) return "error";
  const code = String(error.problem.code ?? "").toUpperCase();
  if (error.status === 0) return "offline";
  if (error.status === 401) return "signed-out";
  if (error.status === 410 || code === "EXAM_EXPIRED") return "expired";
  if (error.status === 429 || code === "RETAKE_NOT_YET") return "retake_not_yet";
  if (code === "EXAM_ALREADY_PASSED") return "already_passed";
  if (code === "ANOTHER_EXAM_OPEN") return "another_open";
  if (code === "EXAM_NOT_READY" || code === "EXAM_UNAVAILABLE") return "not_ready";
  if (error.status === 404) return "gone";
  return "error";
}

export function failureText(f: ExamFailure, t: Translator): string {
  switch (f) {
    case "offline":
      return t("examination.offlineBody");
    case "signed-out":
      return t("common.signedOut");
    case "already_passed":
      return t("examination.alreadyPassed");
    case "another_open":
      return t("examination.anotherOpen");
    case "retake_not_yet":
      return t("examination.status.retake_later");
    case "not_ready":
    case "gone":
      return t("examination.notAvailable");
    case "expired":
      return t("examination.expiredTitle");
    default:
      return t("examination.startError");
  }
}
