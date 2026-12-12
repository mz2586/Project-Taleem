"use client";
// A child's end-of-grade examination results for their guardian (EXAMINATION_CONTRACT.md): results,
// promotion events, and the honest label — internal to Taleem, not an accredited qualification.
// Own child only (the server decides). Read live; offline says it needs the internet.
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { GuardianExamList } from "@/components/examination/ExamParts";
import { ClaimLine } from "@/components/progression/parts";
import { RequireSession } from "@/components/RequireSession";
import { EmptyState, Skeleton } from "@/components/student/ui";
import { Button } from "@/design-system/Button";
import { ButtonLink } from "@/design-system/ButtonLink";
import { examApi } from "@/lib/examination/api";
import { guardianExamsView } from "@/lib/examination/view";
import { examResults, type ExamResults } from "@/lib/examination/wire";
import { familyApi } from "@/lib/guardian/api";
import { useLocale } from "@/lib/i18n/useLocale";
import { classifyLoadError, INSTRUCTION_LOCALE_PREFERENCE, type LoadFailure } from "@/lib/student/journey";
import { ApiError } from "@/lib/student/types";

import { GuardianLoadFailure } from "../../../GuardianLoadFailure";
import { GuardianShell } from "../../../GuardianShell";

type Status = "loading" | "ready" | "denied" | LoadFailure;

function GuardianExamsPage() {
  const params = useParams<{ studentRef: string }>();
  const ref = decodeURIComponent(String(params.studentRef));
  const { t, locale, formatPercent } = useLocale();
  const [results, setResults] = useState<ExamResults | null>(null);
  const [name, setName] = useState<string | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const preference = useMemo(() => [locale, ...INSTRUCTION_LOCALE_PREFERENCE], [locale]);

  const load = useCallback(async () => {
    setStatus("loading");
    familyApi
      .me()
      .then((me) => setName(me.learners.find((l) => l.student_ref === ref)?.display_name ?? null))
      .catch(() => setName(null));
    try {
      setResults(examResults(await examApi.guardian(ref), preference));
      setStatus("ready");
    } catch (e) {
      if (e instanceof ApiError && (e.status === 403 || e.status === 404)) setStatus("denied");
      else setStatus(classifyLoadError(e));
    }
  }, [ref, preference]);

  useEffect(() => {
    void load();
  }, [load]);

  const view = useMemo(() => (results ? guardianExamsView(results, { t, locale, formatPercent }) : null), [results, t, locale, formatPercent]);
  const title = name ? t("examination.guardian.title", { name }) : t("examination.guardian.titleUnnamed");
  const empty = view !== null && view.lines.length === 0 && view.promotions.length === 0;

  return (
    <GuardianShell title={title}>
      <div>
        <ButtonLink href={`/guardian/children/${encodeURIComponent(ref)}`} variant="ghost" label={t("examination.guardian.back")} />
      </div>
      <p style={{ margin: 0 }}>{t("examination.guardian.intro")}</p>
      <div aria-live="polite" style={{ display: "grid", gap: "var(--space-4)" }}>
        {status === "loading" ? <Skeleton lines={4} label={t("examination.loading")} /> : null}
        {status === "denied" ? <EmptyState title={t("examination.guardian.deniedTitle")} body={t("examination.guardian.deniedBody")} /> : null}
        {status === "offline" || status === "signed-out" || status === "error" ? (
          <GuardianLoadFailure
            failure={status}
            offlineTitle="examination.offlineTitle"
            offlineBody="examination.offlineBody"
            errorMessage="examination.error"
            onRetry={() => void load()}
          />
        ) : null}
      </div>
      {status === "ready" && empty ? (
        <>
          <EmptyState title={t("examination.guardian.emptyTitle")} body={t("examination.guardian.emptyBody")} />
          <ClaimLine text={t("examination.claim")} />
        </>
      ) : null}
      {status === "ready" && view && !empty ? <GuardianExamList view={view} t={t} /> : null}
      {status === "ready" ? (
        <div>
          <Button variant="ghost" label={t("examination.guardian.refresh")} onClick={() => void load()} />
        </div>
      ) : null}
    </GuardianShell>
  );
}

export default function GuardedGuardianExamsPage() {
  return (
    <RequireSession role="guardian" signInPath="/guardian/signin">
      <GuardianExamsPage />
    </RequireSession>
  );
}
