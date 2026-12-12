// Academic records (ACADEMIC_RECORDS_CONTRACT.md): the wire edge (only a server `true` verifies;
// unknown kinds are dropped), the view model (grades from KG to senior secondary, periods, signed
// documents with the dev-key warning), the error mapping, the en/ur catalogs (the not-accredited
// notice in both) and the rendered section (RTL-safe hex, labelled sections, no accreditation claim).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { AcademicRecordsView } from "@/components/reporting/AcademicRecords";

import { createTranslator } from "../../i18n/translate";
import { ApiError } from "../../student/types";
import {
  documentRows,
  gradeRows,
  issueErrorKey,
  periodName,
  periodRows,
  RECORDS_PATHS,
  type DocumentRow,
  type GradeRow,
  type PeriodRow,
  recordDocument,
  recordsOverview,
} from "../records";

const en = { t: createTranslator("en"), locale: "en" as const, timeZone: "UTC" };
const ur = { t: createTranslator("ur"), locale: "ur" as const, timeZone: "UTC" };
const utc = (y: number, m: number, d: number) => Date.UTC(y, m - 1, d) / 1000;
const HASH = "ab".repeat(32);

function doc(over: Record<string, unknown> = {}) {
  return {
    document_id: "rpc_1",
    kind: "report_card",
    issued_at: utc(2026, 10, 2),
    status: "current",
    content_hash: HASH,
    verified: true,
    signature: { alg: "EdDSA", kid: "taleem-records-1", value: "00", development_key: false },
    academic_year: "2026-27",
    period_key: "term-1",
    period_start: utc(2026, 4, 1),
    period_end: utc(2026, 10, 1),
    ...over,
  };
}

const wire = {
  student_ref: "S1",
  academic_year: "2026-27",
  periods: [
    { key: "term-1", start: utc(2026, 4, 1), end: utc(2026, 10, 1), closed: true },
    { key: "term-2", start: utc(2026, 10, 1), end: utc(2027, 4, 1), closed: false },
    { key: "year", start: utc(2026, 4, 1), end: utc(2027, 4, 1), closed: false },
  ],
  grades: [
    {
      grade_key: "KG",
      grade_label: { en: "Kindergarten (early years)", ur: "کچی جماعت" },
      current: false,
      completion: { status: "completed", subjects_required: 3, subjects_completed: 3, content_unavailable: [] },
      promotion: { promoted_at: utc(2026, 3, 20) },
    },
    {
      grade_key: "G1",
      grade_label: { en: "Grade 1" },
      current: true,
      completion: { status: "in_progress", subjects_required: 5, subjects_completed: 2, content_unavailable: ["urdu"] },
      promotion: null,
    },
    { grade_key: "G11", grade_label: { en: "Grade 11" }, current: false, completion: { status: "not_started" } },
  ],
  documents: [
    doc(),
    doc({ document_id: "acr_2", kind: "transcript", issued_at: utc(2026, 11, 1), period_key: null, academic_year: null }),
    doc({ document_id: "acr_1", kind: "transcript", status: "superseded", verified: false, signature: { development_key: true } }),
    { document_id: "x_1", kind: "diploma", issued_at: 1 },
  ],
  signing_available: true,
  notice: { en: "Taleem internal record — not an accredited qualification" },
  accredited: false,
};

describe("records wire edge", () => {
  it("parses the overview, drops unknown kinds and orders documents newest first", () => {
    const o = recordsOverview(wire);
    expect(o.documents.map((d) => d.documentId)).toEqual(["acr_2", "rpc_1", "acr_1"]);
    expect(o.periods.map((p) => [p.key, p.closed])).toEqual([
      ["term-1", true],
      ["term-2", false],
      ["year", false],
    ]);
    expect(o.grades.map((g) => [g.gradeKey, g.status])).toEqual([
      ["KG", "completed"],
      ["G1", "in_progress"],
      ["G11", "not_started"],
    ]);
  });

  it("verifies only on an explicit server true and treats a missing key flag as development", () => {
    expect(recordDocument(doc({ verified: "true" }))?.verified).toBe(false);
    expect(recordDocument(doc({ signature: {} }))?.developmentKey).toBe(true);
    expect(recordDocument(doc())?.developmentKey).toBe(false);
    expect(recordDocument({ kind: "transcript" })).toBeNull();
    expect(recordsOverview(null).documents).toEqual([]);
  });

  it("spells the guardian paths with encoded refs", () => {
    expect(RECORDS_PATHS.child("a/b")).toBe("/v1/records/children/a%2Fb");
    expect(RECORDS_PATHS.childCards("S1")).toBe("/v1/records/children/S1/report-cards");
    expect(RECORDS_PATHS.childTranscripts("S1")).toBe("/v1/records/children/S1/transcripts");
  });
});

describe("records view model", () => {
  it("shows the journey from early years, never a not-started later grade", () => {
    const rows = gradeRows(recordsOverview(wire), en) as [GradeRow, GradeRow];
    expect(rows.map((r) => r.gradeKey)).toEqual(["KG", "G1"]);
    expect(rows[0]).toMatchObject({ label: "Kindergarten (early years)", status: "Completed in Taleem" });
    expect(rows[0].promoted).toContain("Moved up inside Taleem");
    expect(rows[1].subjects).toBe("2 of 5 required subjects completed");
    expect(rows[1].unavailable).toBe("Lessons not yet available: urdu");
    expect(gradeRows(recordsOverview(wire), ur)[0]?.label).toBe("کچی جماعت");
  });

  it("names periods and only offers closed ones", () => {
    expect(periodName("term-2", "2026-27", en)).toBe("Term 2");
    expect(periodName("year", "2026-27", en)).toBe("Academic year 2026-27");
    const rows = periodRows(recordsOverview(wire), en) as [PeriodRow, PeriodRow, PeriodRow];
    expect(rows[0]).toMatchObject({ name: "Term 1", closed: true, action: "Get the signed report card for Term 1" });
    expect(rows[0].dates).toContain("30 Sept 2026".slice(0, 2));
    expect(rows[1].state).toMatch(/Not ended yet/);
  });

  it("says what verified, what was replaced and what used a development key", () => {
    const rows = documentRows(recordsOverview(wire), "S1", en) as [DocumentRow, DocumentRow, DocumentRow];
    const [transcript, card, old] = rows;
    expect(card).toMatchObject({ title: "Report card · Term 1", verified: true, devKey: null });
    expect(card.cardHref).toBe("/guardian/children/S1/report-cards/rpc_1");
    expect(transcript).toMatchObject({ title: "Transcript", cardHref: null, status: "Current" });
    expect(old).toMatchObject({ superseded: true, verified: false, status: "Replaced by a newer one" });
    expect(old.verification).toMatch(/do not rely/);
    expect(old.devKey).toMatch(/development key/);
  });

  it("maps issue failures to plain messages", () => {
    const problem = (status: number, code: string) => new ApiError(status, { status, code, title: "x" });
    expect(issueErrorKey(problem(403, "CONSENT_REQUIRED"))).toBe("records.consent");
    expect(issueErrorKey(problem(503, "RECORDS_SIGNING_UNAVAILABLE"))).toBe("records.signingUnavailable");
    expect(issueErrorKey(problem(422, "PERIOD_NOT_CLOSED"))).toBe("records.periodNotClosed");
    expect(issueErrorKey(new Error("boom"))).toBe("records.issueFailed");
  });

  it("carries the not-accredited notice in both locales", () => {
    expect(en.t("records.notice")).toBe("Taleem internal record — not an accredited qualification");
    expect(ur.t("records.notice")).toContain("تسلیم شدہ سند نہیں");
    for (const t of [en.t, ur.t]) expect(t("records.gradeStatus.completed")).not.toMatch(/certif|accredited|سند/i);
  });
});

describe("records markup", () => {
  function render(c: typeof en | typeof ur, signingAvailable = true) {
    const o = recordsOverview(wire);
    return renderToStaticMarkup(
      createElement(AcademicRecordsView, {
        t: c.t,
        grades: gradeRows(o, c),
        periods: periodRows(o, c),
        documents: documentRows(o, "S1", c),
        academicYear: o.academicYear,
        signingAvailable,
        busy: null,
        message: null,
        onSignCard: () => undefined,
        onIssueTranscript: () => undefined,
      }),
    );
  }

  it("renders labelled sections, the notice, and isolates hex as LTR", () => {
    const html = render(en);
    expect(html).toContain('aria-labelledby="academic-records-title"');
    expect(html).toContain("Taleem internal record — not an accredited qualification");
    expect(html).toContain(`<bdi dir="ltr"`);
    expect(html).toContain(HASH);
    expect(html).toContain("Issue a signed transcript");
    // One sign button: only the closed term.
    expect(html).toContain("Get the signed report card for Term 1");
    expect(html).not.toContain("report card for Term 2");
  });

  it("renders in Urdu and hides the issue actions when signing is unavailable", () => {
    const html = render(ur, false);
    expect(html).toContain("تعلیم کا اندرونی ریکارڈ");
    expect(html).toContain("ابھی دستخط دستیاب نہیں");
    expect(html).not.toContain("دستخط شدہ ٹرانسکرپٹ جاری کریں");
  });
});
