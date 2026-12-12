"use client";
// Learning history — lessons completed, mastery per subject and revision due, for every stage.
// Read-only and built from existing read models only (lib/student/history.ts): the path, the
// academic record, knowledge states, Today and progress. A source that fails leaves its section
// saying "could not load" rather than looking empty; when nothing loads the whole screen shows the
// usual offline / error state. Nothing here is estimated or made up.
import { useCallback, useEffect, useMemo, useState } from "react";

import { AppShell } from "@/components/student/AppShell";
import { LoadFailure } from "@/components/student/LoadFailure";
import { HistorySections } from "@/components/student/StagePanels";
import { Skeleton } from "@/components/student/ui";
import { ButtonLink } from "@/design-system/ButtonLink";
import { useLocale } from "@/lib/i18n/useLocale";
import { pathApi, recordApi } from "@/lib/progression/api";
import { academicRecord, pathView } from "@/lib/progression/wire";
import { useLearner } from "@/lib/session/useLearner";
import { learningApi } from "@/lib/student/api";
import { historyModel, type HistoryInput } from "@/lib/student/history";
import { classifyLoadError, emptyKnowledge, INSTRUCTION_LOCALE_PREFERENCE, orOnNotFound, type LoadFailure as Failure } from "@/lib/student/journey";
import { rememberPackGrade } from "@/lib/student/packGrade";
import { titlesFrom, type StageViewContext } from "@/lib/student/studyTools";

function settled<T>(r: PromiseSettledResult<T>): T | null {
  return r.status === "fulfilled" ? r.value : null;
}

export default function LearningHistoryPage() {
  const { studentRef: ref } = useLearner();
  const { t, locale, dir, formatNumber, formatPercent } = useLocale();
  const [input, setInput] = useState<HistoryInput | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | Failure>("loading");
  const preference = useMemo(() => [locale, ...INSTRUCTION_LOCALE_PREFERENCE], [locale]);

  const load = useCallback(async () => {
    if (!ref) return;
    setStatus("loading");
    const results = await Promise.allSettled([
      pathApi.path(ref),
      recordApi.learner(ref),
      // A brand-new learner has no knowledge record yet (404): empty, not an error.
      orOnNotFound(learningApi.knowledge(ref), emptyKnowledge(ref)),
      orOnNotFound(learningApi.today(ref), null),
      orOnNotFound(learningApi.progress(ref), null),
    ]);
    const [path, record, knowledge, today, progress] = results;
    if (path.status === "rejected" && record.status === "rejected" && knowledge.status === "rejected") {
      setStatus(classifyLoadError(path.reason));
      return;
    }
    if (path.status === "fulfilled") rememberPackGrade(ref, path.value);
    setInput({
      path: path.status === "fulfilled" ? pathView(path.value, preference) : null,
      record: record.status === "fulfilled" ? academicRecord(record.value, preference) : null,
      knowledge: settled(knowledge),
      today: settled(today),
      progress: settled(progress),
    });
    setStatus("ready");
  }, [ref, preference]);

  useEffect(() => {
    void load();
  }, [load]);

  const ctx = useMemo<StageViewContext>(
    () => ({ t, locale, dir, formatNumber: (n) => formatNumber(n), formatPercent }),
    [t, locale, dir, formatNumber, formatPercent],
  );
  const model = useMemo(() => (input ? historyModel(input) : null), [input]);
  const titles = useMemo(() => (input ? titlesFrom(input.today, input.path) : {}), [input]);

  return (
    <AppShell title={t("student.stage.history.title")}>
      <p style={{ margin: 0 }}>{t("student.stage.history.intro")}</p>
      <div aria-live="polite" style={{ display: "grid", gap: "var(--space-4)" }}>
        {status === "loading" ? <Skeleton lines={5} label={t("student.stage.history.loading")} /> : null}
        {status !== "loading" && status !== "ready" ? (
          <LoadFailure
            failure={status}
            offlineTitle="student.stage.history.offlineTitle"
            offlineBody="student.stage.history.offlineBody"
            errorMessage="student.stage.history.error"
            onRetry={() => void load()}
          />
        ) : null}
      </div>
      {status === "ready" && model ? <HistorySections model={model} titles={titles} ctx={ctx} /> : null}
      <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
        <ButtonLink href="/student/record" variant="ghost" label={t("progression.path.myRecord")} icon={<span aria-hidden="true">📒</span>} />
        <ButtonLink href="/student/progress" variant="ghost" label={t("student.nav.progress")} />
      </div>
    </AppShell>
  );
}
