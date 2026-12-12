"use client";
// The guardian's signed academic records (ACADEMIC_RECORDS_CONTRACT.md): grade standing against the
// curriculum pack, the term / year report cards Taleem signs (reporting's own cards — opened in the
// report-card view) and the signed transcript. Every block carries the "not an accredited
// qualification" notice. Hashes and ids are Latin hex, so they are isolated as LTR inside RTL text.
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Button } from "@/design-system/Button";
import type { Translator } from "@/lib/i18n/translate";
import { useLocale } from "@/lib/i18n/useLocale";
import {
  documentRows,
  gradeRows,
  guardianRecordsApi,
  issueErrorKey,
  periodRows,
  recordsOverview,
  type DocumentRow,
  type GradeRow,
  type PeriodRow,
  type RecordsOverview,
} from "@/lib/reporting/records";
import { ApiError } from "@/lib/student/types";

const box = {
  display: "grid",
  gap: "var(--space-2)",
  padding: "var(--space-3)",
  border: "1px solid var(--color-focus-ring)",
  borderRadius: "var(--radius-md)",
  minWidth: 0,
} as const;
const small = { fontSize: "var(--font-size-body-min)" } as const;
const list = { listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-2)" } as const;

export interface AcademicRecordsViewProps {
  t: Translator;
  grades: GradeRow[];
  periods: PeriodRow[];
  documents: DocumentRow[];
  academicYear: string;
  signingAvailable: boolean;
  busy: string | null;
  message: string | null;
  onSignCard: (periodKey: string) => void;
  onIssueTranscript: () => void;
}

/** Presentational: every string arrives translated. */
export function AcademicRecordsView(p: AcademicRecordsViewProps) {
  const { t } = p;
  return (
    <section aria-labelledby="academic-records-title" data-academic-records="" style={{ display: "grid", gap: "var(--space-4)", minWidth: 0 }}>
      <h2 id="academic-records-title" style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
        {t("records.title")}
      </h2>
      <p data-not-accredited="" style={{ margin: 0, fontWeight: 700 }}>
        {t("records.notice")}
      </p>
      <p style={{ margin: 0 }}>{t("records.intro")}</p>
      {!p.signingAvailable ? (
        <p role="note" style={{ margin: 0 }}>
          {t("records.signingUnavailable")}
        </p>
      ) : null}
      <div aria-live="polite" style={small}>
        {p.message}
      </div>

      {p.grades.length ? (
        <section aria-labelledby="records-grades" style={box}>
          <h3 id="records-grades" style={{ margin: 0 }}>
            {t("records.gradesTitle")}
          </h3>
          <ul style={list}>
            {p.grades.map((g) => (
              <li key={g.gradeKey} data-grade-key={g.gradeKey} style={{ display: "grid", gap: "var(--space-1)" }}>
                <span style={{ fontWeight: 700 }}>
                  {g.label} — {g.status}
                </span>
                {g.subjects ? <span style={small}>{g.subjects}</span> : null}
                {g.unavailable ? <span style={small}>{g.unavailable}</span> : null}
                {g.promoted ? <span style={small}>{g.promoted}</span> : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section aria-labelledby="records-periods" style={box}>
        <h3 id="records-periods" style={{ margin: 0 }}>
          {t("records.periodsTitle", { year: p.academicYear })}
        </h3>
        <ul style={list}>
          {p.periods.map((period) => (
            <li key={period.key} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "var(--space-2)" }}>
              <span style={{ fontWeight: 700 }}>{period.name}</span>
              <span style={small}>{period.dates}</span>
              <span style={small}>{period.state}</span>
              {period.closed && p.signingAvailable ? (
                <Button
                  variant="ghost"
                  label={p.busy === period.key ? t("records.issuing") : period.action}
                  loading={p.busy === period.key}
                  disabled={p.busy !== null}
                  onClick={() => p.onSignCard(period.key)}
                />
              ) : null}
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="records-documents" style={box}>
        <h3 id="records-documents" style={{ margin: 0 }}>
          {t("records.documentsTitle")}
        </h3>
        {p.documents.length === 0 ? <p style={{ margin: 0 }}>{t("records.documentsEmpty")}</p> : null}
        <ul style={list}>
          {p.documents.map((d) => (
            <li
              key={d.documentId}
              data-document-id={d.documentId}
              data-superseded={d.superseded ? "" : undefined}
              style={{ ...box, borderStyle: d.superseded ? "dashed" : "solid" }}
            >
              <span style={{ fontWeight: 700, textDecoration: d.superseded ? "line-through" : "none" }}>{d.title}</span>
              <span style={small}>
                {d.issued} · {d.status}
              </span>
              <span data-verified={d.verified ? "true" : "false"} style={small}>
                <span aria-hidden="true">{d.verified ? "✓ " : "⚠ "}</span>
                {d.verification}
              </span>
              {d.devKey ? <span style={small}>{d.devKey}</span> : null}
              <span style={small}>
                {t("records.idLabel")}:{" "}
                <bdi dir="ltr" style={{ fontFamily: "monospace", overflowWrap: "anywhere" }}>
                  {d.documentId}
                </bdi>
              </span>
              <span style={small}>
                {t("records.hashLabel")}:{" "}
                <bdi dir="ltr" style={{ fontFamily: "monospace", overflowWrap: "anywhere" }}>
                  {d.hash}
                </bdi>
              </span>
              {d.cardHref ? (
                <Link href={d.cardHref} style={{ color: "var(--color-action-primary)", minHeight: "var(--size-touch-min)", display: "inline-flex", alignItems: "center" }}>
                  {t("records.openCard")}
                </Link>
              ) : null}
            </li>
          ))}
        </ul>
        {p.signingAvailable ? (
          <div>
            <Button
              variant="primary"
              label={p.busy === "transcript" ? t("records.issuing") : t("records.issueTranscript")}
              loading={p.busy === "transcript"}
              disabled={p.busy !== null}
              onClick={p.onIssueTranscript}
            />
          </div>
        ) : null}
      </section>
    </section>
  );
}

type Status = "loading" | "ready" | "consent" | "error";

/** Loads the records for the guardian's own child and runs the two issue actions. */
export function AcademicRecords({ studentRef }: { studentRef: string }) {
  const { t, locale } = useLocale();
  const [overview, setOverview] = useState<RecordsOverview | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setOverview(recordsOverview(await guardianRecordsApi.overview(studentRef)));
      setStatus("ready");
    } catch (e) {
      setStatus(e instanceof ApiError && e.problem.code === "CONSENT_REQUIRED" ? "consent" : "error");
    }
  }, [studentRef]);

  useEffect(() => {
    void load();
  }, [load]);

  const run = useCallback(
    async (key: string, action: () => Promise<unknown>, done: string | null) => {
      setBusy(key);
      setMessage(null);
      try {
        await action();
        setMessage(done);
        await load();
      } catch (e) {
        setMessage(t(issueErrorKey(e)));
      } finally {
        setBusy(null);
      }
    },
    [load, t],
  );

  const c = useMemo(() => ({ t, locale }), [t, locale]);
  if (status === "loading") return <p aria-live="polite">{t("records.loading")}</p>;
  if (status === "consent") return <p role="note">{t("records.consent")}</p>;
  if (status === "error" || !overview) return <p role="alert">{t("records.error")}</p>;
  return (
    <AcademicRecordsView
      t={t}
      grades={gradeRows(overview, c)}
      periods={periodRows(overview, c)}
      documents={documentRows(overview, studentRef, c)}
      academicYear={overview.academicYear}
      signingAvailable={overview.signingAvailable}
      busy={busy}
      message={message}
      onSignCard={(periodKey) =>
        void run(periodKey, () => guardianRecordsApi.signReportCard(studentRef, { period_key: periodKey, academic_year: overview.academicYear }), null)
      }
      onIssueTranscript={() => void run("transcript", () => guardianRecordsApi.issueTranscript(studentRef), t("records.transcriptIssued"))}
    />
  );
}
