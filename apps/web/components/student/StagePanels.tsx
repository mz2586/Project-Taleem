// The stage screens' panels: the study planner, revision queue and exam preparation (the Study hub),
// the learning-history sections, and the early-years "with a grown-up" hint. Presentational and
// server-safe (no hooks): the pages pass the interface context and the models from
// lib/student/{studyTools,history}.ts, so the node suite renders these to static markup.
//
// Each panel is a labelled <section> with its own <h2>; an empty panel says so honestly (an <h3>
// title and a sentence), and a panel whose data could not load says THAT — never an empty list that
// pretends nothing exists. Layout uses logical properties only, so RTL mirrors without overrides.
import type { ReactNode } from "react";

import { LocalText } from "@/components/progression/parts";
import { ObjectiveName } from "@/components/student/ObjectiveName";
import { ProgressRing } from "@/components/student/ui";
import { ButtonLink } from "@/design-system/ButtonLink";
import type { MessageKey } from "@/lib/i18n/messages";
import type { HistoryModel } from "@/lib/student/history";
import { objectiveName, type ObjectiveTitles } from "@/lib/student/objectiveName";
import type { ExamSubject, PlanStep, RevisionQueue, StageViewContext } from "@/lib/student/studyTools";

const panel = {
  display: "grid",
  gap: "var(--space-2)",
  padding: "var(--space-4)",
  border: "1px solid var(--color-focus-ring)",
  borderRadius: "var(--radius-md)",
  background: "var(--color-bg-canvas)",
  minWidth: 0,
} as const;

const list = { listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-2)" } as const;
const row = {
  display: "flex",
  flexWrap: "wrap",
  alignItems: "center",
  justifyContent: "space-between",
  gap: "var(--space-2)",
  paddingBlock: "var(--space-2)",
  borderBlockEnd: "1px solid var(--color-focus-ring)",
} as const;
const note = { margin: 0, fontSize: "var(--font-size-body-min)" } as const;

function Panel({ id, title, intro, children }: { id: string; title: string; intro?: string | null; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} data-panel={id} style={panel}>
      <h2 id={`${id}-title`} style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
        {title}
      </h2>
      {intro ? <p style={{ margin: 0 }}>{intro}</p> : null}
      {children}
    </section>
  );
}

function PanelEmpty({ title, body }: { title: string; body: string }) {
  return (
    <div data-empty="" style={{ display: "grid", gap: "var(--space-1)", paddingBlock: "var(--space-2)" }}>
      <h3 style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>{title}</h3>
      <p style={{ margin: 0 }}>{body}</p>
    </div>
  );
}

function Unavailable({ message }: { message: string }) {
  return (
    <p data-unavailable="" role="note" style={{ margin: 0 }}>
      {message}
    </p>
  );
}

// ---- early years -----------------------------------------------------------------------------------

export function GuardianAssistHint({ ctx, listen }: { ctx: Pick<StageViewContext, "t">; listen?: ReactNode }) {
  const { t } = ctx;
  return (
    <section aria-labelledby="grown-up-title" data-grown-up="" style={{ ...panel, border: "2px solid var(--color-brand)" }}>
      <div style={{ display: "flex", alignItems: "center", gap: "var(--space-3)" }}>
        {listen}
        <span aria-hidden="true" style={{ fontSize: "40px", lineHeight: 1 }}>
          🧑‍🧒
        </span>
        <h2 id="grown-up-title" style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
          {t("student.stage.early.grownUpTitle")}
        </h2>
      </div>
      <p style={{ margin: 0 }}>{t("student.stage.early.grownUpBody")}</p>
    </section>
  );
}

// ---- study hub -------------------------------------------------------------------------------------

const STEP_LABEL: Record<PlanStep["kind"], MessageKey> = {
  next: "student.stage.study.step.next",
  review: "student.stage.study.step.review",
  check: "student.stage.study.step.check",
  continue: "student.stage.study.step.continue",
};

export function StudyPlanner({ steps, titles, ctx }: { steps: readonly PlanStep[] | null; titles: ObjectiveTitles; ctx: StageViewContext }) {
  const { t } = ctx;
  return (
    <Panel id="planner" title={t("student.stage.study.plannerTitle")} intro={t("student.stage.study.plannerIntro")}>
      {steps === null ? (
        <Unavailable message={t("student.stage.study.unavailable")} />
      ) : steps.length === 0 ? (
        <PanelEmpty title={t("student.stage.study.plannerEmptyTitle")} body={t("student.stage.study.plannerEmptyBody")} />
      ) : (
        <>
          <ol style={{ ...list, paddingInlineStart: 0 }}>
            {steps.map((step, i) => (
              <li key={step.href} style={row}>
                <span style={{ display: "grid", gap: "2px", minWidth: 0 }}>
                  <strong>
                    {ctx.formatNumber(i + 1)}. {t(STEP_LABEL[step.kind])}
                  </strong>
                  {step.title ? (
                    <LocalText value={step.title} />
                  ) : step.objectiveCode ? (
                    <ObjectiveName name={objectiveName(step.objectiveCode, titles)} />
                  ) : null}
                  {step.subjectTitle ? (
                    <span style={note}>
                      <LocalText value={step.subjectTitle} />
                    </span>
                  ) : null}
                </span>
                <ButtonLink href={step.href} variant={i === 0 ? "brand" : "ghost"} label={t("student.stage.study.open")} />
              </li>
            ))}
          </ol>
          <p style={note}>{t("student.stage.study.plannerNotSaved")}</p>
        </>
      )}
    </Panel>
  );
}

export function RevisionQueueList({
  queue,
  titles,
  ctx,
  id = "revision",
  heading = "student.stage.study.revisionTitle",
  intro = "student.stage.study.revisionIntro",
}: {
  queue: RevisionQueue | null;
  titles: ObjectiveTitles;
  ctx: StageViewContext;
  id?: string;
  heading?: MessageKey;
  intro?: MessageKey | null;
}) {
  const { t } = ctx;
  return (
    <Panel id={id} title={t(heading)} intro={intro ? t(intro) : null}>
      {queue === null ? (
        <Unavailable message={t("student.stage.study.unavailable")} />
      ) : queue.dueCount === 0 ? (
        <PanelEmpty title={t("student.stage.study.revisionEmptyTitle")} body={t("student.stage.study.revisionEmptyBody")} />
      ) : (
        <>
          <ul style={list}>
            {queue.entries.map((e) => (
              <li key={e.code} style={row}>
                <span style={{ display: "grid", gap: "2px", minWidth: 0 }}>
                  <ObjectiveName name={objectiveName(e.code, titles)} />
                  <span style={note}>
                    <span aria-hidden="true">{e.state === "at_risk" ? "◔ " : "◑ "}</span>
                    {t(`common.mastery.${e.state}`)} · {t("student.stage.study.mastery", { value: ctx.formatPercent(e.mastery) })}
                  </span>
                </span>
                <ButtonLink href={e.href} variant="ghost" label={t("student.stage.study.revise")} icon={<span aria-hidden="true">🔁</span>} />
              </li>
            ))}
          </ul>
          {queue.unlisted > 0 ? <p style={note}>{t("student.stage.study.revisionMore", { count: queue.unlisted })}</p> : null}
        </>
      )}
    </Panel>
  );
}

export function ExamPrep({ subjects, ctx }: { subjects: readonly ExamSubject[] | null; ctx: StageViewContext }) {
  const { t } = ctx;
  return (
    <Panel id="exam" title={t("student.stage.study.examTitle")} intro={t("student.stage.study.examIntro")}>
      {subjects === null ? (
        <Unavailable message={t("student.stage.study.unavailable")} />
      ) : subjects.length === 0 ? (
        <PanelEmpty title={t("student.stage.study.examEmptyTitle")} body={t("student.stage.study.examEmptyBody")} />
      ) : (
        subjects.map((s) => (
          <div key={s.key} style={{ display: "grid", gap: "var(--space-1)" }}>
            <h3 style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
              {s.title ? <LocalText value={s.title} /> : t("student.stage.subjects.untitled")}
            </h3>
            <ul style={list}>
              {s.units.map((u) => (
                <li key={u.key} style={row}>
                  <span style={{ display: "grid", gap: "2px", minWidth: 0 }}>
                    {u.title ? <LocalText value={u.title} as="strong" /> : <strong>{t("progression.path.untitledUnit")}</strong>}
                    <span style={note}>{t("student.stage.study.examReadiness", { mastered: u.lessonsMastered, total: u.lessons })}</span>
                    {u.entry?.best ? <span style={note}>{u.entry.best}</span> : null}
                    {u.entry ? <span style={note}>{u.entry.claim}</span> : <span style={note}>{t("student.stage.study.examNotOpen")}</span>}
                  </span>
                  {u.entry ? <ButtonLink href={u.entry.href} variant="primary" label={u.entry.label} /> : null}
                </li>
              ))}
            </ul>
          </div>
        ))
      )}
      <p style={note}>{t("student.stage.study.examBoardGap")}</p>
    </Panel>
  );
}

// ---- learning history ------------------------------------------------------------------------------

export function HistorySections({ model, titles, ctx }: { model: HistoryModel; titles: ObjectiveTitles; ctx: StageViewContext }) {
  const { t } = ctx;
  const lessons = model.lessons;
  return (
    <div dir={ctx.dir} style={{ display: "grid", gap: "var(--space-4)", minWidth: 0 }}>
      <Panel id="history-lessons" title={t("student.stage.history.lessonsTitle")}>
        {lessons === null ? (
          <Unavailable message={t("student.stage.history.unavailable")} />
        ) : model.lessonsCount === 0 ? (
          <PanelEmpty title={t("student.stage.history.lessonsEmptyTitle")} body={t("student.stage.history.lessonsEmptyBody")} />
        ) : (
          <>
            <p style={{ margin: 0, fontWeight: 700 }}>{t("student.stage.history.lessonsCount", { count: model.lessonsCount })}</p>
            <ul style={list}>
              {lessons.map((l) => (
                <li key={l.key} style={row}>
                  <span style={{ display: "inline-flex", gap: "var(--space-1)", alignItems: "baseline", minWidth: 0 }}>
                    <span aria-hidden="true">●</span>
                    {l.title ? <LocalText value={l.title} /> : <ObjectiveName name={objectiveName(l.objectiveCode, titles)} />}
                  </span>
                  {l.subjectTitle ? (
                    <span style={note}>
                      <LocalText value={l.subjectTitle} />
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
            {model.lessonsCount > lessons.length ? (
              <p style={note}>{t("student.stage.history.lessonsUnlisted", { count: model.lessonsCount - lessons.length })}</p>
            ) : null}
            <p style={note}>{t("student.stage.history.datesGap")}</p>
          </>
        )}
      </Panel>

      <Panel id="history-subjects" title={t("student.stage.history.subjectsTitle")}>
        {model.subjects === null ? (
          <Unavailable message={t("student.stage.history.unavailable")} />
        ) : model.subjects.length === 0 ? (
          <PanelEmpty title={t("student.stage.history.subjectsEmptyTitle")} body={t("student.stage.history.subjectsEmptyBody")} />
        ) : (
          <ul style={{ ...list, gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))" }}>
            {model.subjects.map((s) => {
              const name = s.title?.text ?? t("student.stage.subjects.untitled");
              return (
                <li key={s.key} style={{ ...panel, gridTemplateColumns: "auto minmax(0, 1fr)", alignItems: "center" }}>
                  <ProgressRing value={s.ratio} label={name} formatPercent={ctx.formatPercent} />
                  <span style={{ display: "grid", gap: "2px" }}>
                    <strong>{s.title ? <LocalText value={s.title} /> : name}</strong>
                    <span style={note}>{t("student.stage.history.subjectLine", { mastered: s.mastered, total: s.lessons })}</span>
                    <span style={note}>{t("student.stage.history.practisedLine", { count: s.practised })}</span>
                    {s.averageMastery !== null ? (
                      <span style={note}>{t("student.stage.history.averageMastery", { value: ctx.formatPercent(s.averageMastery) })}</span>
                    ) : null}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </Panel>

      <Panel id="history-revision" title={t("student.stage.history.revisionTitle")}>
        {model.revision === null ? (
          <Unavailable message={t("student.stage.history.unavailable")} />
        ) : model.revision.dueCount === 0 ? (
          <PanelEmpty title={t("student.stage.history.revisionEmptyTitle")} body={t("student.stage.history.revisionEmptyBody")} />
        ) : (
          <>
            <p style={{ margin: 0, fontWeight: 700 }}>{t("student.stage.history.revisionCount", { count: model.revision.dueCount })}</p>
            <ul style={list}>
              {model.revision.entries.map((e) => (
                <li key={e.code} style={row}>
                  <ObjectiveName name={objectiveName(e.code, titles)} />
                  <span style={note}>
                    <span aria-hidden="true">{e.state === "at_risk" ? "◔ " : "◑ "}</span>
                    {t(`common.mastery.${e.state}`)}
                  </span>
                </li>
              ))}
            </ul>
            <p style={note}>{t("student.stage.history.revisionDatesGap")}</p>
            <div>
              <ButtonLink
                href={model.revision.entries[0]?.href ?? "/student/session"}
                variant="ghost"
                label={t("student.stage.history.openRevision")}
                icon={<span aria-hidden="true">🔁</span>}
              />
            </div>
          </>
        )}
      </Panel>
    </div>
  );
}
