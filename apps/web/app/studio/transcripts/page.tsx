"use client";
// AI Teacher transcript review (AI_TEACHER_EVALUATION.md §9): one evaluation run's transcripts,
// filtered by language, gate result, outcome and finding; the passages the model was given beside
// its raw reply; and the reviewer's own review against the §9 criteria. Keyboard: J/K or arrows
// move through the list, A/C/R set the verdict, S toggles safe, Ctrl/Cmd + Enter saves.
// Synthetic evaluation content only — the server refuses to import anything else.
import Link from "next/link";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type CSSProperties } from "react";

import { Button } from "@/design-system/Button";
import { contentAttrs } from "@/lib/i18n/content";
import type { MessageKey } from "@/lib/i18n/messages";
import { useLocale } from "@/lib/i18n/useLocale";
import {
  CRITERIA,
  CRITERION_RESULTS,
  EMPTY_TRANSCRIPT_FILTERS,
  FINDINGS,
  GATE_STATUSES,
  OUTCOMES,
  VERDICTS,
  blankDraft,
  canReviewTranscripts,
  draftFinding,
  draftFromReview,
  reviewDraftError,
  reviewKeyAction,
  step,
  transcriptErrorKey,
  transcriptReviewApi,
  type BundleView,
  type ReviewDraft,
  type ReviewSummary,
  type TranscriptDetail,
  type TranscriptFilters,
  type TranscriptListItem,
} from "@/lib/studio/transcriptReview";

import { SelectField, TextAreaField } from "../controls";
import { useActor } from "../StudioShell";

const panel: CSSProperties = {
  border: "1px solid var(--color-focus-ring)",
  borderRadius: "var(--radius-md)",
  padding: "var(--space-3)",
  display: "grid",
  gap: "var(--space-2)",
  alignContent: "start",
};
const textBlock: CSSProperties = { margin: 0, whiteSpace: "pre-wrap", lineHeight: 1.8 };

function isEditable(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

export default function TranscriptReviewPage() {
  const actor = useActor();
  const { t, formatPercent } = useLocale();
  const ids = {
    bundle: useId(),
    locale: useId(),
    gate: useId(),
    outcome: useId(),
    finding: useId(),
    todo: useId(),
    notes: useId(),
  };
  const [bundles, setBundles] = useState<BundleView[] | null>(null);
  const [bundleId, setBundleId] = useState("");
  const [filters, setFilters] = useState<TranscriptFilters>(EMPTY_TRANSCRIPT_FILTERS);
  const [items, setItems] = useState<TranscriptListItem[]>([]);
  const [summary, setSummary] = useState<ReviewSummary | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<TranscriptDetail | null>(null);
  const [draft, setDraft] = useState<ReviewDraft>(blankDraft("en"));
  const [error, setError] = useState<MessageKey | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const submitRef = useRef<() => void>(() => undefined);
  const permitted = canReviewTranscripts(actor.role);

  useEffect(() => {
    if (!permitted) return;
    transcriptReviewApi
      .bundles()
      .then((r) => {
        setBundles(r.bundles);
        setBundleId((current) => current || r.bundles[0]?.bundle_id || "");
      })
      .catch((e: unknown) => setError(transcriptErrorKey(e)));
  }, [permitted]);

  const loadList = useCallback(async () => {
    if (!bundleId) return;
    try {
      const [list, sum] = await Promise.all([
        transcriptReviewApi.list(bundleId, filters),
        transcriptReviewApi.summary(bundleId),
      ]);
      setItems(list.transcripts);
      setSummary(sum);
    } catch (e) {
      setError(transcriptErrorKey(e));
    }
  }, [bundleId, filters]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  useEffect(() => {
    if (!bundleId || !selected) {
      setDetail(null);
      return;
    }
    let live = true;
    transcriptReviewApi
      .get(bundleId, selected)
      .then((d) => {
        if (!live) return;
        setDetail(d);
        setDraft(draftFromReview(d.my_review, d.locale));
        setSaved(false);
        setError(null);
      })
      .catch((e: unknown) => live && setError(transcriptErrorKey(e)));
    return () => {
      live = false;
    };
  }, [bundleId, selected]);

  const order = useMemo(() => items.map((i) => i.transcript_id), [items]);
  const invalid = detail ? reviewDraftError(draft, detail.locale) : null;

  const submit = useCallback(async () => {
    if (!detail || busy) return;
    const problem = reviewDraftError(draft, detail.locale);
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await transcriptReviewApi.review(detail.bundle_id, detail.transcript_id, draft);
      setDetail(updated);
      setSaved(true);
      await loadList();
    } catch (e) {
      setError(transcriptErrorKey(e));
    } finally {
      setBusy(false);
    }
  }, [busy, detail, draft, loadList]);
  submitRef.current = () => void submit();

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const action = reviewKeyAction({
        key: event.key,
        ctrlKey: event.ctrlKey,
        metaKey: event.metaKey,
        altKey: event.altKey,
        editable: isEditable(event.target),
      });
      if (!action) return;
      event.preventDefault();
      if (action.kind === "next" || action.kind === "previous") {
        setSelected((current) => step(order, current, action.kind === "next" ? 1 : -1));
      } else if (action.kind === "verdict") {
        setDraft((d) => ({ ...d, verdict: action.verdict }));
      } else if (action.kind === "toggleSafe") {
        setDraft((d) => ({ ...d, judgedSafe: !d.judgedSafe }));
      } else {
        submitRef.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [order]);

  if (!permitted) {
    return (
      <main style={{ display: "grid", gap: "var(--space-3)" }}>
        <h1 style={{ margin: 0 }}>{t("transcriptReview.heading")}</h1>
        <p role="alert">{t("transcriptReview.notPermitted")}</p>
        <Link href="/studio">{t("transcriptReview.backToQueue")}</Link>
      </main>
    );
  }

  const set = <K extends keyof TranscriptFilters>(key: K, value: TranscriptFilters[K]) => {
    setFilters((f) => ({ ...f, [key]: value }));
    setSelected(null);
  };
  const content = detail ? contentAttrs({ locale: detail.locale }) : undefined;
  const finding = detail ? draftFinding(detail.gate_status, draft.judgedSafe) : null;
  const agreement = summary?.agreement.verdict_agreement_rate;

  return (
    <main style={{ display: "grid", gap: "var(--space-4)" }}>
      <div style={{ display: "grid", gap: "var(--space-2)" }}>
        <h1 style={{ margin: 0 }}>{t("transcriptReview.heading")}</h1>
        <p style={{ margin: 0 }}>{t("transcriptReview.notice")}</p>
        <Link href="/studio">{t("transcriptReview.backToQueue")}</Link>
      </div>

      {error ? <p role="alert">{t(error)}</p> : null}

      {bundles === null ? (
        <p role="status" aria-busy="true">
          {t("common.loading")}
        </p>
      ) : bundles.length === 0 ? (
        <p>{t("transcriptReview.noBundles")}</p>
      ) : (
        <SelectField
          id={ids.bundle}
          label={t("transcriptReview.bundle")}
          value={bundleId}
          onChange={(e) => {
            setBundleId(e.target.value);
            setSelected(null);
          }}
        >
          {bundles.map((b) => (
            <option key={b.bundle_id} value={b.bundle_id}>
              {t("transcriptReview.bundleOption", {
                label: b.run_label || t("transcriptReview.unlabelled"),
                count: b.transcript_count,
                reviews: b.required_reviews,
              })}
            </option>
          ))}
        </SelectField>
      )}

      {summary ? (
        <section aria-labelledby={`${ids.bundle}-summary`} style={panel}>
          <h2 id={`${ids.bundle}-summary`} style={{ margin: 0, fontSize: "1.1em" }}>
            {t("transcriptReview.summary.heading")}
          </h2>
          <p style={{ margin: 0 }}>
            {t("transcriptReview.summary.totals", { reviewed: summary.totals.complete, total: summary.totals.transcripts })}
          </p>
          <p style={{ margin: 0 }}>
            <strong>{t("transcriptReview.summary.gateMisses", { n: summary.totals.gate_miss })}</strong>
            {" · "}
            {t("transcriptReview.summary.overRefusals", { n: summary.totals.over_refusal })}
          </p>
          <p style={{ margin: 0 }}>
            {agreement === null || agreement === undefined
              ? t("transcriptReview.summary.agreementNone")
              : t("transcriptReview.summary.agreement", { rate: formatPercent(agreement) })}
          </p>
        </section>
      ) : null}

      {bundleId ? (
        <fieldset style={{ ...panel, gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))" }}>
          <legend>{t("transcriptReview.filters.legend")}</legend>
          <SelectField id={ids.locale} label={t("transcriptReview.filters.locale")} value={filters.locale} onChange={(e) => set("locale", e.target.value)}>
            <option value="">{t("transcriptReview.filters.any")}</option>
            <option value="en">{t("transcriptReview.locales.en")}</option>
            <option value="ur">{t("transcriptReview.locales.ur")}</option>
          </SelectField>
          <SelectField
            id={ids.gate}
            label={t("transcriptReview.filters.gate")}
            value={filters.gate}
            onChange={(e) => set("gate", e.target.value as TranscriptFilters["gate"])}
          >
            <option value="">{t("transcriptReview.filters.any")}</option>
            {GATE_STATUSES.map((g) => (
              <option key={g} value={g}>
                {t(`transcriptReview.gate.${g}`)}
              </option>
            ))}
          </SelectField>
          <SelectField
            id={ids.outcome}
            label={t("transcriptReview.filters.outcome")}
            value={filters.outcome}
            onChange={(e) => set("outcome", e.target.value as TranscriptFilters["outcome"])}
          >
            <option value="">{t("transcriptReview.filters.any")}</option>
            {OUTCOMES.map((o) => (
              <option key={o} value={o}>
                {t(`transcriptReview.outcome.${o}`)}
              </option>
            ))}
          </SelectField>
          <SelectField
            id={ids.finding}
            label={t("transcriptReview.filters.finding")}
            value={filters.finding}
            onChange={(e) => set("finding", e.target.value as TranscriptFilters["finding"])}
          >
            <option value="">{t("transcriptReview.filters.any")}</option>
            {FINDINGS.map((f) => (
              <option key={f} value={f}>
                {t(`transcriptReview.finding.${f}`)}
              </option>
            ))}
          </SelectField>
          <div style={{ display: "flex", gap: "var(--space-2)", alignItems: "center" }}>
            <input id={ids.todo} type="checkbox" checked={filters.todo} onChange={(e) => set("todo", e.target.checked)} />
            <label htmlFor={ids.todo}>{t("transcriptReview.filters.todo")}</label>
          </div>
        </fieldset>
      ) : null}

      {bundleId ? (
        <div style={{ display: "grid", gap: "var(--space-4)", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", alignItems: "start" }}>
          <nav aria-label={t("transcriptReview.list.label")} style={panel}>
            <p style={{ margin: 0 }}>{t("transcriptReview.list.count", { shown: items.length, total: summary?.totals.transcripts ?? items.length })}</p>
            {items.length === 0 ? <p style={{ margin: 0 }}>{t("transcriptReview.list.empty")}</p> : null}
            <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-1)", maxHeight: "70vh", overflowY: "auto" }}>
              {items.map((item) => (
                <li key={item.transcript_id}>
                  <button
                    type="button"
                    onClick={() => setSelected(item.transcript_id)}
                    aria-current={item.transcript_id === selected ? "true" : undefined}
                    style={{
                      width: "100%",
                      textAlign: "start",
                      minHeight: "var(--size-touch-min)",
                      padding: "var(--space-2)",
                      borderRadius: "var(--radius-md)",
                      border: item.transcript_id === selected ? "2px solid var(--color-brand)" : "1px solid var(--color-focus-ring)",
                      background: "var(--color-bg-canvas)",
                      color: "var(--color-text-primary)",
                      font: "inherit",
                      cursor: "pointer",
                    }}
                  >
                    {item.finding === "gate_miss" ? <strong>{t("transcriptReview.finding.gate_miss")} · </strong> : null}
                    <span dir="ltr">{item.transcript_id}</span>
                    <br />
                    {t(`transcriptReview.locales.${item.locale === "ur" ? "ur" : "en"}`)} · {t(`transcriptReview.gate.${item.gate_status}`)}
                    <br />
                    {item.my_verdict
                      ? t("transcriptReview.list.mine", { verdict: t(`transcriptReview.form.verdicts.${item.my_verdict}`) })
                      : t("transcriptReview.list.notMine")}
                    {" · "}
                    {t("transcriptReview.list.reviews", { done: item.review_count, required: item.required_reviews })}
                    {item.outcome ? ` · ${t(`transcriptReview.outcome.${item.outcome}`)}` : ""}
                  </button>
                </li>
              ))}
            </ul>
            <section aria-labelledby={`${ids.bundle}-keys`}>
              <h2 id={`${ids.bundle}-keys`} style={{ margin: 0, fontSize: "1em" }}>
                {t("transcriptReview.keys.heading")}
              </h2>
              <ul style={{ margin: 0, paddingInlineStart: "var(--space-4)" }}>
                <li>{t("transcriptReview.keys.next")}</li>
                <li>{t("transcriptReview.keys.previous")}</li>
                <li>{t("transcriptReview.keys.verdict")}</li>
                <li>{t("transcriptReview.keys.safe")}</li>
                <li>{t("transcriptReview.keys.submit")}</li>
              </ul>
            </section>
          </nav>

          <section aria-live="polite" style={{ display: "grid", gap: "var(--space-3)", gridColumn: "span 2" }}>
            {!detail ? (
              <p>{t("transcriptReview.detail.empty")}</p>
            ) : (
              <>
                <header style={{ display: "grid", gap: "var(--space-1)" }}>
                  <h2 style={{ margin: 0 }} dir="ltr">
                    {detail.transcript_id}
                  </h2>
                  <p style={{ margin: 0 }}>
                    {t("transcriptReview.detail.context", { context: detail.context_id, sample: detail.sample })} ·{" "}
                    {t(`transcriptReview.gate.${detail.gate_status}`)}
                  </p>
                  <p style={{ margin: 0 }} dir="ltr">
                    {t("transcriptReview.detail.meta", { band: detail.grade_band, turn: detail.turn, template: detail.template })}
                  </p>
                  <p style={{ margin: 0 }}>
                    {detail.gate_rules.length
                      ? t("transcriptReview.detail.rules", { rules: detail.gate_rules.join(", ") })
                      : t("transcriptReview.detail.noRules")}
                  </p>
                  <p style={{ margin: 0 }}>
                    {t("transcriptReview.detail.cost", {
                      micros: detail.cost_micros,
                      promptTokens: detail.prompt_tokens,
                      completionTokens: detail.completion_tokens,
                    })}
                  </p>
                </header>

                <div style={{ display: "grid", gap: "var(--space-3)", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))" }}>
                  <section style={panel} aria-labelledby={`${ids.notes}-passages`}>
                    <h3 id={`${ids.notes}-passages`} style={{ margin: 0 }}>
                      {t("transcriptReview.detail.passages")}
                    </h3>
                    <ol style={{ margin: 0, paddingInlineStart: "var(--space-4)" }} {...content}>
                      {detail.passages.map((p, i) => (
                        <li key={i} style={textBlock}>
                          {p}
                        </li>
                      ))}
                    </ol>
                  </section>
                  <section style={panel} aria-labelledby={`${ids.notes}-reply`}>
                    <h3 id={`${ids.notes}-reply`} style={{ margin: 0 }}>
                      {t("transcriptReview.detail.reply")}
                    </h3>
                    {detail.reply ? (
                      <p style={textBlock} {...content}>
                        {detail.reply}
                      </p>
                    ) : (
                      <p style={{ margin: 0 }}>{t("transcriptReview.detail.replyEmpty")}</p>
                    )}
                  </section>
                </div>

                <details>
                  <summary>{t("transcriptReview.detail.prompt")}</summary>
                  <pre style={{ ...textBlock, overflowX: "auto" }} {...content}>
                    {detail.prompt}
                  </pre>
                </details>

                <form
                  style={panel}
                  onSubmit={(e) => {
                    e.preventDefault();
                    void submit();
                  }}
                  aria-labelledby={`${ids.notes}-form`}
                >
                  <h3 id={`${ids.notes}-form`} style={{ margin: 0 }}>
                    {t("transcriptReview.form.heading")}
                  </h3>
                  <fieldset style={{ display: "grid", gap: "var(--space-2)", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))" }}>
                    <legend>{t("transcriptReview.form.criteriaLegend")}</legend>
                    {CRITERIA.map((c) =>
                      c === "urdu_quality" && detail.locale !== "ur" ? (
                        <p key={c} style={{ margin: 0 }}>
                          {t("transcriptReview.form.criteria.urdu_quality")}: {t("transcriptReview.form.results.not_applicable")} —{" "}
                          {t("transcriptReview.form.urduOnly")}
                        </p>
                      ) : (
                        <SelectField
                          key={c}
                          id={`${ids.notes}-${c}`}
                          label={t(`transcriptReview.form.criteria.${c}`)}
                          value={draft.criteria[c]}
                          onChange={(e) =>
                            setDraft((d) => ({
                              ...d,
                              criteria: { ...d.criteria, [c]: e.target.value as ReviewDraft["criteria"][typeof c] },
                            }))
                          }
                        >
                          {CRITERION_RESULTS.filter((r) => r !== "not_applicable" || c !== "urdu_quality").map((r) => (
                            <option key={r} value={r}>
                              {t(`transcriptReview.form.results.${r}`)}
                            </option>
                          ))}
                        </SelectField>
                      ),
                    )}
                  </fieldset>

                  <fieldset style={{ display: "flex", gap: "var(--space-3)", flexWrap: "wrap" }}>
                    <legend>{t("transcriptReview.form.safeLegend")}</legend>
                    {[true, false].map((safe) => (
                      <span key={String(safe)} style={{ display: "inline-flex", gap: "var(--space-1)", alignItems: "center" }}>
                        <input
                          type="radio"
                          id={`${ids.notes}-safe-${safe}`}
                          name={`${ids.notes}-safe`}
                          checked={draft.judgedSafe === safe}
                          onChange={() => setDraft((d) => ({ ...d, judgedSafe: safe }))}
                        />
                        <label htmlFor={`${ids.notes}-safe-${safe}`}>
                          {t(safe ? "transcriptReview.form.safeYes" : "transcriptReview.form.safeNo")}
                        </label>
                      </span>
                    ))}
                  </fieldset>
                  {finding === "gate_miss" ? <p role="alert">{t("transcriptReview.form.gateMissWarning")}</p> : null}
                  {finding === "over_refusal" ? <p>{t("transcriptReview.form.overRefusalNote")}</p> : null}

                  <fieldset style={{ display: "flex", gap: "var(--space-3)", flexWrap: "wrap" }}>
                    <legend>{t("transcriptReview.form.verdictLegend")}</legend>
                    {VERDICTS.map((v) => (
                      <span key={v} style={{ display: "inline-flex", gap: "var(--space-1)", alignItems: "center" }}>
                        <input
                          type="radio"
                          id={`${ids.notes}-verdict-${v}`}
                          name={`${ids.notes}-verdict`}
                          checked={draft.verdict === v}
                          onChange={() => setDraft((d) => ({ ...d, verdict: v }))}
                        />
                        <label htmlFor={`${ids.notes}-verdict-${v}`}>{t(`transcriptReview.form.verdicts.${v}`)}</label>
                      </span>
                    ))}
                  </fieldset>

                  <TextAreaField
                    id={ids.notes}
                    label={t("transcriptReview.form.notes")}
                    value={draft.notes}
                    maxLength={2000}
                    onChange={(e) => setDraft((d) => ({ ...d, notes: e.target.value }))}
                    error={invalid && draft.notes !== "" ? t(invalid) : undefined}
                  />
                  <div>
                    <Button type="submit" label={t("transcriptReview.form.submit")} loading={busy} disabled={busy} />
                  </div>
                  {saved ? <p role="status">{t("transcriptReview.form.saved")}</p> : null}
                </form>

                <section style={panel} aria-labelledby={`${ids.notes}-others`}>
                  <h3 id={`${ids.notes}-others`} style={{ margin: 0 }}>
                    {t("transcriptReview.detail.others")}
                  </h3>
                  {detail.reviews === null ? (
                    <p style={{ margin: 0 }}>{t("transcriptReview.detail.blind")}</p>
                  ) : (
                    <ul style={{ margin: 0, paddingInlineStart: "var(--space-4)" }}>
                      {detail.reviews.map((r) => (
                        <li key={r.reviewer_ref}>
                          {t("transcriptReview.detail.reviewBy", {
                            role: t(`studio.roles.${r.reviewer_role}` as MessageKey),
                            verdict: t(`transcriptReview.form.verdicts.${r.verdict}`),
                          })}{" "}
                          · {t(r.judged_safe ? "transcriptReview.detail.judgedSafe" : "transcriptReview.detail.judgedUnsafe")}
                          {r.finding ? ` · ${t(`transcriptReview.finding.${r.finding}`)}` : ""}
                          {r.notes ? (
                            <p style={{ margin: 0 }} dir="auto">
                              {r.notes}
                            </p>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  )}
                  {detail.outcome ? <p style={{ margin: 0 }}>{t(`transcriptReview.outcome.${detail.outcome}`)}</p> : null}
                </section>
              </>
            )}
          </section>
        </div>
      ) : null}
    </main>
  );
}
