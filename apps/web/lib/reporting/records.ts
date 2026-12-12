// Academic records on top of report cards (ACADEMIC_RECORDS_CONTRACT.md): the guardian's signed
// report cards (reporting's own cards, signed by Taleem for a closed term / year of the pack
// calendar) and the signed cumulative transcript. The client, the defensive wire edge and the pure
// view model live here; the section that renders them is components/reporting/AcademicRecords.tsx.
//
// Honesty rules: every view carries the "not an accredited qualification" notice; "verified" is
// only what the server re-checked (signature + hash); a development-key signature is said so.

import { createApiClient } from "../apiClient";
import { formatDate } from "../guardian/format";
import type { Locale } from "../i18n/config";
import type { Translator } from "../i18n/translate";
import { API_BASE } from "../session/config";
import { currentAccessToken, withSession } from "../session/store";
import { ApiError } from "../student/types";

const client = createApiClient(API_BASE, () => currentAccessToken());
const seg = encodeURIComponent;

export const RECORDS_PATHS = {
  child: (studentRef: string) => `/v1/records/children/${seg(studentRef)}`,
  childCards: (studentRef: string) => `/v1/records/children/${seg(studentRef)}/report-cards`,
  childTranscripts: (studentRef: string) => `/v1/records/children/${seg(studentRef)}/transcripts`,
  verify: "/v1/records/verify",
} as const;

export interface ReportCardRequest {
  period_key: string;
  academic_year?: string;
}

export const guardianRecordsApi = {
  overview: (studentRef: string) => withSession(() => client.get<unknown>(RECORDS_PATHS.child(studentRef))),
  signReportCard: (studentRef: string, body: ReportCardRequest) =>
    withSession(() => client.post<unknown>(RECORDS_PATHS.childCards(studentRef), body)),
  issueTranscript: (studentRef: string) => withSession(() => client.post<unknown>(RECORDS_PATHS.childTranscripts(studentRef))),
};

// ------------------------------------------------------------------------------------ wire edge

export type DocumentKind = "report_card" | "transcript";
export type GradeStatus = "not_started" | "in_progress" | "completed";

export interface RecordPeriod {
  key: string;
  start: number;
  end: number;
  closed: boolean;
}

export interface RecordDocument {
  documentId: string;
  kind: DocumentKind;
  issuedAt: number;
  superseded: boolean;
  contentHash: string;
  verified: boolean;
  developmentKey: boolean;
  academicYear: string | null;
  periodKey: string | null;
  periodStart: number | null;
  periodEnd: number | null;
}

export interface RecordGrade {
  gradeKey: string;
  label: Record<string, string>;
  current: boolean;
  status: GradeStatus;
  subjectsRequired: number;
  subjectsCompleted: number;
  contentUnavailable: string[];
  promotedAt: number | null;
}

export interface RecordsOverview {
  academicYear: string;
  periods: RecordPeriod[];
  grades: RecordGrade[];
  documents: RecordDocument[];
  signingAvailable: boolean;
}

type Obj = Record<string, unknown>;
const obj = (v: unknown): Obj => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : {});
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const str = (v: unknown): string | null => (typeof v === "string" && v ? v : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const textMap = (v: unknown): Record<string, string> =>
  Object.fromEntries(Object.entries(obj(v)).filter((e): e is [string, string] => typeof e[1] === "string"));

const KINDS: readonly DocumentKind[] = ["report_card", "transcript"];
const STATUSES: readonly GradeStatus[] = ["not_started", "in_progress", "completed"];

export function recordDocument(raw: unknown): RecordDocument | null {
  const d = obj(raw);
  const id = str(d.document_id);
  const kind = KINDS.find((k) => k === d.kind);
  const issuedAt = num(d.issued_at);
  if (!id || !kind || issuedAt === null) return null;
  return {
    documentId: id,
    kind,
    issuedAt,
    superseded: d.status === "superseded",
    contentHash: str(d.content_hash) ?? "",
    // Only an explicit `true` from the server counts as verified.
    verified: d.verified === true,
    developmentKey: obj(d.signature).development_key !== false,
    academicYear: str(d.academic_year),
    periodKey: str(d.period_key),
    periodStart: num(d.period_start),
    periodEnd: num(d.period_end),
  };
}

export function recordsOverview(raw: unknown): RecordsOverview {
  const o = obj(raw);
  const periods = arr(o.periods).flatMap((p): RecordPeriod[] => {
    const x = obj(p);
    const key = str(x.key);
    const start = num(x.start);
    const end = num(x.end);
    return key && start !== null && end !== null ? [{ key, start, end, closed: x.closed === true }] : [];
  });
  const grades = arr(o.grades).flatMap((g): RecordGrade[] => {
    const x = obj(g);
    const gradeKey = str(x.grade_key);
    if (!gradeKey) return [];
    const c = obj(x.completion);
    const status = STATUSES.find((s) => s === c.status) ?? "not_started";
    return [
      {
        gradeKey,
        label: textMap(x.grade_label),
        current: x.current === true,
        // "completed" is shown only when the server says so.
        status,
        subjectsRequired: num(c.subjects_required) ?? 0,
        subjectsCompleted: num(c.subjects_completed) ?? 0,
        contentUnavailable: arr(c.content_unavailable).filter((s): s is string => typeof s === "string"),
        promotedAt: num(obj(x.promotion).promoted_at),
      },
    ];
  });
  return {
    academicYear: str(o.academic_year) ?? "",
    periods,
    grades,
    documents: arr(o.documents)
      .map(recordDocument)
      .filter((d): d is RecordDocument => d !== null)
      .sort((a, b) => b.issuedAt - a.issuedAt),
    signingAvailable: o.signing_available === true,
  };
}

// ------------------------------------------------------------------------------------ view model

export interface RecordsContext {
  t: Translator;
  locale: Locale;
  timeZone?: string;
}

const date = (s: number, c: RecordsContext) => formatDate(s, c.locale, c.timeZone ? { timeZone: c.timeZone } : {});

/** "term-1" → "Term 1"; "year" → "Academic year 2026-27". */
export function periodName(key: string, academicYear: string | null, c: RecordsContext): string {
  if (key === "year") return c.t("records.year", { year: academicYear ?? "" });
  const m = /^term-(\d+)$/.exec(key);
  return m ? c.t("records.term", { n: m[1] ?? "" }) : key;
}

export interface PeriodRow {
  key: string;
  name: string;
  dates: string;
  closed: boolean;
  state: string;
  action: string;
}

export function periodRows(o: RecordsOverview, c: RecordsContext): PeriodRow[] {
  return o.periods.map((p) => {
    const name = periodName(p.key, o.academicYear, c);
    return {
      key: p.key,
      name,
      dates: `${date(p.start, c)} – ${date(Math.max(p.start, p.end - 1), c)}`,
      closed: p.closed,
      state: c.t(p.closed ? "records.periodClosed" : "records.periodOpen"),
      action: c.t("records.getCard", { period: name }),
    };
  });
}

export interface GradeRow {
  gradeKey: string;
  label: string;
  current: boolean;
  status: string;
  subjects: string | null;
  unavailable: string | null;
  promoted: string | null;
}

export function gradeRows(o: RecordsOverview, c: RecordsContext): GradeRow[] {
  return o.grades
    .filter((g) => g.current || g.status !== "not_started")
    .map((g) => ({
      gradeKey: g.gradeKey,
      label: g.label[c.locale] ?? g.label.en ?? g.gradeKey,
      current: g.current,
      status: c.t(`records.gradeStatus.${g.status}`),
      subjects:
        g.subjectsRequired > 0
          ? c.t("records.gradeSubjects", { done: String(g.subjectsCompleted), required: String(g.subjectsRequired) })
          : null,
      unavailable: g.contentUnavailable.length ? c.t("records.contentUnavailable", { subjects: g.contentUnavailable.join(", ") }) : null,
      promoted: g.promotedAt !== null ? c.t("records.promoted", { date: date(g.promotedAt, c) }) : null,
    }));
}

export interface DocumentRow {
  documentId: string;
  title: string;
  issued: string;
  status: string;
  superseded: boolean;
  verified: boolean;
  verification: string;
  devKey: string | null;
  hash: string;
  cardHref: string | null;
}

export function documentRows(o: RecordsOverview, studentRef: string, c: RecordsContext): DocumentRow[] {
  return o.documents.map((d) => {
    const kind = c.t(`records.kind.${d.kind}`);
    const period = d.kind === "report_card" && d.periodKey ? periodName(d.periodKey, d.academicYear, c) : null;
    return {
      documentId: d.documentId,
      title: period ? `${kind} · ${period}` : kind,
      issued: c.t("records.issuedOn", { date: date(d.issuedAt, c) }),
      status: c.t(d.superseded ? "records.status.superseded" : "records.status.current"),
      superseded: d.superseded,
      verified: d.verified,
      verification: c.t(d.verified ? "records.verified" : "records.notVerified"),
      devKey: d.developmentKey ? c.t("records.devKey") : null,
      hash: d.contentHash,
      cardHref:
        d.kind === "report_card"
          ? `/guardian/children/${seg(studentRef)}/report-cards/${seg(d.documentId)}`
          : null,
    };
  });
}

/** The message key for a failed issue request. */
export function issueErrorKey(e: unknown): "records.consent" | "records.signingUnavailable" | "records.periodNotClosed" | "records.issueFailed" {
  if (e instanceof ApiError) {
    if (e.problem.code === "CONSENT_REQUIRED") return "records.consent";
    if (e.status === 503) return "records.signingUnavailable";
    if (e.problem.code === "PERIOD_NOT_CLOSED") return "records.periodNotClosed";
  }
  return "records.issueFailed";
}
