"use client";
// The learner's end-of-grade examinations (EXAMINATION_CONTRACT.md): one per subject of the grade,
// with its status in words, the size and pass mark, and the honest label — "Taleem end-of-grade
// examination — internal, not an accredited qualification". Online only: offline, the screen says so.
import { useCallback, useEffect, useMemo, useState } from "react";

import { ExamLabel, ExamOverviewList } from "@/components/examination/ExamParts";
import { Notice } from "@/components/progression/parts";
import { AppShell } from "@/components/student/AppShell";
import { EmptyState, ErrorBanner, Skeleton } from "@/components/student/ui";
import { Button } from "@/design-system/Button";
import { examApi } from "@/lib/examination/api";
import { examFailure, failureText, overviewView } from "@/lib/examination/view";
import { examOverview, type ExamOverview } from "@/lib/examination/wire";
import { useLocale } from "@/lib/i18n/useLocale";
import { watchConnectivity } from "@/lib/offline";
import { useLearner } from "@/lib/session/useLearner";
import { INSTRUCTION_LOCALE_PREFERENCE } from "@/lib/student/journey";

export default function ExamsPage() {
  const { studentRef: ref, band } = useLearner();
  const { t, locale, formatPercent } = useLocale();
  const [online, setOnline] = useState(true);
  const [overview, setOverview] = useState<ExamOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => watchConnectivity(setOnline), []);
  const preference = useMemo(() => [locale, ...INSTRUCTION_LOCALE_PREFERENCE], [locale]);
  const ctx = useMemo(() => ({ t, locale, formatPercent }), [t, locale, formatPercent]);

  const load = useCallback(async () => {
    if (!ref) return;
    setLoading(true);
    setError(null);
    try {
      setOverview(examOverview(await examApi.overview(ref), preference));
    } catch (e) {
      setError(failureText(examFailure(e), t));
    } finally {
      setLoading(false);
    }
  }, [ref, preference, t]);

  useEffect(() => {
    void load();
  }, [load]);

  const view = overview ? overviewView(overview, ctx) : null;

  return (
    <AppShell title={t("examination.title")} band={band}>
      <div style={{ display: "grid", gap: "var(--space-4)", minWidth: 0 }}>
        {!online ? (
          <Notice>
            <strong>{t("examination.offlineTitle")}</strong> {t("examination.offlineBody")}
          </Notice>
        ) : null}
        {loading ? <Skeleton lines={4} label={t("examination.loading")} /> : null}
        {error ? (
          <div style={{ display: "grid", gap: "var(--space-2)", justifyItems: "start" }}>
            <ErrorBanner message={error} />
            <Button variant="ghost" label={t("common.tryAgain")} onClick={() => void load()} />
          </div>
        ) : null}
        {!loading && view && view.cards.length === 0 ? (
          <>
            <EmptyState title={t("examination.emptyTitle")} body={t("examination.emptyBody")} />
            <ExamLabel claim={view.claim} notice={view.notice} onlineOnly={view.onlineOnly} />
          </>
        ) : null}
        {!loading && view && view.cards.length > 0 ? <ExamOverviewList view={view} t={t} /> : null}
      </div>
    </AppShell>
  );
}
