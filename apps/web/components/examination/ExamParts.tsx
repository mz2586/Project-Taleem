// Presentational pieces of the examination screens (EXAMINATION_CONTRACT.md). No hooks: server-safe,
// so the node suite renders them with react-dom/server. Every word comes from lib/examination/view.ts.
import { ClaimLine, LocalText } from "@/components/progression/parts";
import { ButtonLink } from "@/design-system/ButtonLink";
import type { ExamResultView, GuardianExamsView, OverviewView } from "@/lib/examination/view";
import { EXAMS_HREF } from "@/lib/examination/view";
import type { Translator } from "@/lib/i18n/translate";

/** The honest label block: claim, notice and "online only". Shown on every examination screen. */
export function ExamLabel({ claim, notice, onlineOnly }: { claim: string; notice: string; onlineOnly?: string }) {
  return (
    <div data-exam-label="" style={{ display: "grid", gap: "var(--space-1)" }}>
      <ClaimLine text={claim} />
      <p style={{ margin: 0, fontSize: "var(--font-size-body-min)" }}>{notice}</p>
      {onlineOnly ? <p style={{ margin: 0, fontSize: "var(--font-size-body-min)" }}>{onlineOnly}</p> : null}
    </div>
  );
}

export function ExamOverviewList({ view, t }: { view: OverviewView; t: Translator }) {
  return (
    <section aria-labelledby="exam-subjects" style={{ display: "grid", gap: "var(--space-3)", minWidth: 0 }}>
      <h2 id="exam-subjects" style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
        {view.intro ?? t("examination.title")}
      </h2>
      {view.promotion ? (
        <p role="status" style={{ margin: 0, padding: "var(--space-3)", border: "3px solid var(--color-brand)", borderRadius: "var(--radius-md)" }}>
          <span aria-hidden="true">★ </span>
          <strong>{view.promotion.title}</strong> {view.promotion.body}
        </p>
      ) : null}
      <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-3)" }}>
        {view.cards.map((c) => (
          <li
            key={c.key}
            data-status={c.status}
            style={{
              display: "grid",
              gap: "var(--space-1)",
              justifyItems: "start",
              padding: "var(--space-3)",
              border: "1px solid var(--color-focus-ring)",
              borderRadius: "var(--radius-md)",
            }}
          >
            <h3 style={{ margin: 0 }}>
              <LocalText value={c.title} />
            </h3>
            <p style={{ margin: 0 }}>
              <span aria-hidden="true">{c.symbol} </span>
              {c.statusLabel}
            </p>
            {c.summary ? <p style={{ margin: 0 }}>{c.summary}</p> : null}
            {c.detail ? <p style={{ margin: 0 }}>{c.detail}</p> : null}
            {c.action ? <ButtonLink href={c.action.href} variant="brand" label={c.action.label} icon={<span aria-hidden="true">▶</span>} /> : null}
          </li>
        ))}
      </ul>
      <ExamLabel claim={view.claim} notice={view.notice} onlineOnly={view.onlineOnly} />
    </section>
  );
}

export function ExamResultPanel({ view, t }: { view: ExamResultView; t: Translator }) {
  return (
    <section aria-labelledby="exam-result" data-outcome={view.outcome} style={{ display: "grid", gap: "var(--space-4)", minWidth: 0 }}>
      <div
        style={{
          display: "grid",
          gap: "var(--space-2)",
          padding: "var(--space-4)",
          border: view.outcome === "passed" ? "3px solid var(--color-brand)" : "2px solid var(--color-action-primary)",
          borderRadius: "var(--radius-md)",
          textAlign: "center",
          justifyItems: "center",
        }}
      >
        <h2 id="exam-result" style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
          <span aria-hidden="true">{view.outcome === "passed" ? "★ " : "🌱 "}</span>
          {view.title}
        </h2>
        <p style={{ margin: 0, fontWeight: 700 }}>{view.score}</p>
        <p style={{ margin: 0 }}>{view.passMark}</p>
        <p style={{ margin: 0 }}>{view.body}</p>
        <p style={{ margin: 0 }}>{view.time}</p>
        {view.overTime ? <p style={{ margin: 0 }}>{view.overTime}</p> : null}
      </div>

      {view.promotion ? (
        <p role="status" style={{ margin: 0, padding: "var(--space-3)", border: "3px solid var(--color-brand)", borderRadius: "var(--radius-md)" }}>
          <span aria-hidden="true">★ </span>
          <strong>{view.promotion.title}</strong> {view.promotion.body}
        </p>
      ) : null}

      {view.breakdown.length > 0 ? (
        <section aria-labelledby="exam-breakdown" style={{ display: "grid", gap: "var(--space-2)" }}>
          <h3 id="exam-breakdown" style={{ margin: 0 }}>
            {t("examination.result.breakdownTitle")}
          </h3>
          <ul style={{ margin: 0, paddingInlineStart: "var(--space-4)", display: "grid", gap: "var(--space-1)" }}>
            {view.breakdown.map((row, i) => (
              <li key={row.code || i}>
                <LocalText value={row.title} />
                {" — "}
                <span>
                  <span aria-hidden="true">{row.allRight ? "✓ " : "◐ "}</span>
                  {row.line}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {view.remediation.length > 0 ? (
        <section aria-labelledby="exam-remediation" style={{ display: "grid", gap: "var(--space-2)" }}>
          <h3 id="exam-remediation" style={{ margin: 0 }}>
            {t("examination.result.remediationTitle")}
          </h3>
          <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-2)" }}>
            {view.remediation.map((r, i) => (
              <li key={r.code || i} style={{ display: "grid", gap: "var(--space-1)", justifyItems: "start" }}>
                <strong>
                  <LocalText value={r.title} />
                </strong>
                <ButtonLink href={r.href} variant="primary" label={r.action} icon={<span aria-hidden="true">▶</span>} />
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {view.retake ? <p style={{ margin: 0 }}>{view.retake}</p> : null}

      {view.review.length > 0 ? (
        <section aria-labelledby="exam-review" style={{ display: "grid", gap: "var(--space-2)" }}>
          <h3 id="exam-review" style={{ margin: 0 }}>
            {t("examination.result.reviewTitle")}
          </h3>
          <ol style={{ margin: 0, paddingInlineStart: "var(--space-4)", display: "grid", gap: "var(--space-2)" }}>
            {view.review.map((row) => (
              <li key={row.position} style={{ display: "grid", gap: "var(--space-1)" }}>
                {row.prompt ? <LocalText value={row.prompt} /> : null}
                {row.mark ? (
                  <span>
                    <span aria-hidden="true">{row.mark.symbol} </span>
                    {row.mark.label}
                  </span>
                ) : null}
                <span>{row.yourAnswer}</span>
                {row.rightAnswer ? <span>{row.rightAnswer}</span> : null}
                {row.note ? <span>{row.note}</span> : null}
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      <ExamLabel claim={view.claim} notice={view.notice} />
      <div>
        <ButtonLink href={EXAMS_HREF} variant="ghost" label={t("examination.result.viewAll")} />
      </div>
    </section>
  );
}

export function GuardianExamList({ view, t }: { view: GuardianExamsView; t: Translator }) {
  return (
    <div style={{ display: "grid", gap: "var(--space-4)", minWidth: 0 }}>
      {view.promotions.length > 0 ? (
        <section aria-labelledby="guardian-promotions" style={{ display: "grid", gap: "var(--space-2)" }}>
          <h2 id="guardian-promotions" style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
            {t("examination.guardian.promotionsTitle")}
          </h2>
          <ul style={{ margin: 0, paddingInlineStart: "var(--space-4)" }}>
            {view.promotions.map((p) => (
              <li key={p.key}>
                <span aria-hidden="true">★ </span>
                <strong>{p.title}</strong> {p.body}
                {p.when ? ` · ${p.when}` : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <section aria-labelledby="guardian-exam-results" style={{ display: "grid", gap: "var(--space-2)" }}>
        <h2 id="guardian-exam-results" style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
          {t("examination.guardian.resultsTitle")}
        </h2>
        <ul style={{ margin: 0, paddingInlineStart: "var(--space-4)", display: "grid", gap: "var(--space-1)" }}>
          {view.lines.map((l) => (
            <li key={l.key} data-passed={l.passed ? "" : undefined} data-finished={l.finished ? "" : undefined}>
              <span aria-hidden="true">{!l.finished ? "◌ " : l.passed ? "★ " : "🌱 "}</span>
              {l.text}
              {l.when ? ` · ${l.when}` : null}
            </li>
          ))}
        </ul>
      </section>
      <ClaimLine text={view.claim} />
    </div>
  );
}
