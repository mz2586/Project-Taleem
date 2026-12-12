"use client";
// Study — the hub for middle, secondary and senior-secondary learners (STUDENT_EXPERIENCE §3 "study
// tools"): a study planner, a revision queue, exam preparation and homework, on one page with an
// in-page section menu. Built only from the path, knowledge and Today read models the API already
// returns (lib/student/studyTools.ts); what the API does not expose yet is named as such.
//
// Any learner can open it (a link is a link), but only the study stages carry it in their nav.
import { useCallback, useEffect, useMemo, useState } from "react";

import { AppShell } from "@/components/student/AppShell";
import { LoadFailure } from "@/components/student/LoadFailure";
import { ExamPrep, RevisionQueueList, StudyPlanner } from "@/components/student/StagePanels";
import { Skeleton } from "@/components/student/ui";
import { ButtonLink } from "@/design-system/ButtonLink";
import { useLocale } from "@/lib/i18n/useLocale";
import { pathApi } from "@/lib/progression/api";
import { browserSessionStore, readStoredSitting } from "@/lib/progression/sitting";
import { pathView, type PathView } from "@/lib/progression/wire";
import { useLearner } from "@/lib/session/useLearner";
import { learningApi } from "@/lib/student/api";
import { classifyLoadError, INSTRUCTION_LOCALE_PREFERENCE, orOnNotFound, type LoadFailure as Failure } from "@/lib/student/journey";
import { rememberPackGrade } from "@/lib/student/packGrade";
import { examPrep, revisionQueue, studyPlan, titlesFrom, type StageViewContext } from "@/lib/student/studyTools";
import type { KnowledgeView, TodayView } from "@/lib/student/types";

const SECTIONS = [
  { id: "planner", key: "student.stage.study.plannerTitle" },
  { id: "revision", key: "student.stage.study.revisionTitle" },
  { id: "exam", key: "student.stage.study.examTitle" },
  { id: "homework", key: "student.stage.study.homeworkTitle" },
] as const;

interface Loaded {
  path: PathView | null;
  knowledge: KnowledgeView | null;
  today: TodayView | null;
}

export default function StudyPage() {
  const { studentRef: ref } = useLearner();
  const { t, locale, dir, formatNumber, formatPercent } = useLocale();
  const [data, setData] = useState<Loaded | null>(null);
  const [stored, setStored] = useState<ReadonlySet<string>>(new Set());
  const [status, setStatus] = useState<"loading" | "ready" | Failure>("loading");
  const preference = useMemo(() => [locale, ...INSTRUCTION_LOCALE_PREFERENCE], [locale]);

  const load = useCallback(async () => {
    if (!ref) return;
    setStatus("loading");
    // Each source may fail on its own; a section whose source failed says so. Only when nothing at
    // all loads is the whole screen a failure (offline, signed out, ...).
    const [path, knowledge, today] = await Promise.allSettled([
      pathApi.path(ref),
      orOnNotFound(learningApi.knowledge(ref), { student_ref: ref, objectives: {} }),
      orOnNotFound(learningApi.today(ref), null),
    ]);
    if (path.status === "rejected" && knowledge.status === "rejected") {
      setStatus(classifyLoadError(path.reason));
      return;
    }
    const view = path.status === "fulfilled" ? pathView(path.value, preference) : null;
    if (path.status === "fulfilled") rememberPackGrade(ref, path.value);
    if (view) {
      const store = browserSessionStore();
      const keys = view.subjects.flatMap((s) => s.units.map((u) => u.key));
      setStored(new Set(keys.filter((k) => readStoredSitting(store, ref, k) !== null)));
    }
    setData({
      path: view,
      knowledge: knowledge.status === "fulfilled" ? knowledge.value : null,
      today: today.status === "fulfilled" ? today.value : null,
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

  const models = useMemo(() => {
    if (!data) return null;
    const queue = data.knowledge ? revisionQueue(data.knowledge, data.today) : null;
    return {
      titles: titlesFrom(data.today, data.path),
      queue,
      // The planner needs the path; without it there is nothing honest to suggest.
      plan: data.path ? studyPlan(data.path, queue ?? { entries: [], dueCount: 0, unlisted: 0 }) : null,
      exam: data.path ? examPrep(data.path, ctx, stored) : null,
    };
  }, [data, ctx, stored]);

  return (
    <AppShell title={t("student.stage.study.title")}>
      <p style={{ margin: 0 }}>{t("student.stage.study.intro")}</p>

      <nav aria-label={t("student.stage.study.sectionsLabel")}>
        <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
          {SECTIONS.map((s) => (
            <li key={s.id}>
              <a
                href={`#${s.id}`}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  minHeight: "var(--size-touch-min)",
                  paddingInline: "var(--space-3)",
                  border: "1px solid var(--color-focus-ring)",
                  borderRadius: "var(--radius-md)",
                  color: "var(--color-action-primary)",
                }}
              >
                {t(s.key)}
              </a>
            </li>
          ))}
        </ul>
      </nav>

      <div aria-live="polite" style={{ display: "grid", gap: "var(--space-4)" }}>
        {status === "loading" ? <Skeleton lines={5} label={t("student.stage.study.loading")} /> : null}
        {status !== "loading" && status !== "ready" ? (
          <LoadFailure
            failure={status}
            offlineTitle="student.stage.study.offlineTitle"
            offlineBody="student.stage.study.offlineBody"
            errorMessage="student.stage.study.error"
            onRetry={() => void load()}
          />
        ) : null}
      </div>

      {status === "ready" && models ? (
        <>
          <StudyPlanner steps={models.plan} titles={models.titles} ctx={ctx} />
          <RevisionQueueList queue={models.queue} titles={models.titles} ctx={ctx} />
          <ExamPrep subjects={models.exam} ctx={ctx} />
        </>
      ) : null}

      <section
        id="homework"
        aria-labelledby="homework-title"
        style={{ display: "grid", gap: "var(--space-2)", justifyItems: "start", padding: "var(--space-4)", border: "1px solid var(--color-focus-ring)", borderRadius: "var(--radius-md)" }}
      >
        <h2 id="homework-title" style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
          {t("student.stage.study.homeworkTitle")}
        </h2>
        <p style={{ margin: 0 }}>{t("student.stage.study.homeworkBody")}</p>
        <ButtonLink href="/student/homework" variant="primary" label={t("student.stage.study.homeworkOpen")} icon={<span aria-hidden="true">{"✎︎"}</span>} />
      </section>

      <div>
        <ButtonLink href="/student/history" variant="ghost" label={t("student.stage.history.link")} icon={<span aria-hidden="true">📒</span>} />
      </div>
    </AppShell>
  );
}
