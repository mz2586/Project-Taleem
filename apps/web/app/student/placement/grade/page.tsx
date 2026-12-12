"use client";
// "Find your level" — grade placement per subject. The server chooses the subject, every question
// and when to stop, and seeds where each subject's path starts; this screen asks who is answering
// (the child, or a grown-up helping a young child: read aloud, tap to answer, nothing written),
// asks, saves, and shows the starting points. It never says right or wrong. The rules live in
// lib/student/gradePlacement.ts, unit-tested.
import { useCallback, useEffect, useId, useReducer, useState } from "react";

import { AppShell } from "@/components/student/AppShell";
import { ItemInteraction } from "@/components/student/ItemInteraction";
import { ReadAloud } from "@/components/student/ReadAloud";
import { Card, EmptyState, ErrorBanner, Skeleton } from "@/components/student/ui";
import { Button } from "@/design-system/Button";
import { ButtonLink } from "@/design-system/ButtonLink";
import { contentAttrs } from "@/lib/i18n/content";
import { useLocale } from "@/lib/i18n/useLocale";
import { useLearner } from "@/lib/session/useLearner";
import { learningApi } from "@/lib/student/api";
import {
  gradePlacementScreen,
  type GradePlacementMode,
  type GradePlacementWire,
  type ModeChoice,
} from "@/lib/student/gradePlacement";
import type { AnswerBody } from "@/lib/student/itemAnswer";
import { classifyLoadError, type LoadFailure } from "@/lib/student/journey";
import { answerReducer, classifyAnswerError, initialAnswerState } from "@/lib/student/placement";

export default function GradePlacementPage() {
  const { studentRef: ref, band } = useLearner();
  const { t, locale, formatNumber } = useLocale();
  const headingId = useId();
  const [wire, setWire] = useState<GradePlacementWire | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | LoadFailure>("loading");
  const [starting, setStarting] = useState<GradePlacementMode | null>(null);
  const [startFailed, setStartFailed] = useState(false);
  const [answer, dispatch] = useReducer(answerReducer, initialAnswerState);
  const [answered, setAnswered] = useState(0);

  const load = useCallback(async () => {
    if (!ref) return;
    setStatus("loading");
    try {
      setWire(await learningApi.gradePlacement(ref));
      setStatus("ready");
    } catch (e) {
      setStatus(classifyLoadError(e));
    }
  }, [ref]);

  useEffect(() => {
    void load();
  }, [load]);

  const screen = wire ? gradePlacementScreen(wire, locale) : null;

  async function start(choice: ModeChoice) {
    if (!ref || starting) return;
    setStarting(choice.mode);
    setStartFailed(false);
    try {
      setWire(await learningApi.gradePlacementStart(ref, choice.body));
    } catch {
      setStartFailed(true);
    } finally {
      setStarting(null);
    }
  }

  async function submit(itemRef: string, body: AnswerBody) {
    if (!ref || !wire?.placement_id || answer.status === "saving") return;
    dispatch({ type: "submit", option: "option" in body ? body.option : null });
    try {
      setWire(await learningApi.gradePlacementAnswer(ref, wire.placement_id, { item_ref: itemRef, ...body }));
      setAnswered((n) => n + 1);
      dispatch({ type: "saved" });
    } catch (e) {
      const kind = classifyAnswerError(e);
      if (kind === "reload") {
        dispatch({ type: "reset" });
        await load();
      } else {
        dispatch({ type: "failed", error: kind });
      }
    }
  }

  return (
    <AppShell title={t("gradePlacement.title")} band={band}>
      <p style={{ margin: 0 }}>{t("gradePlacement.intro")}</p>
      <div aria-live="polite" style={{ display: "grid", gap: "var(--space-4)" }}>
        {status === "loading" ? <Skeleton lines={3} label={t("gradePlacement.loading")} /> : null}
        {status !== "loading" && status !== "ready" ? (
          <ErrorBanner
            message={t(status === "offline" ? "gradePlacement.offline" : "gradePlacement.loadError")}
            action={<Button variant="ghost" label={t("gradePlacement.retry")} onClick={() => void load()} />}
          />
        ) : null}

        {status === "ready" && screen?.kind === "unavailable" ? (
          <EmptyState
            title={t("gradePlacement.unavailableTitle")}
            body={t("gradePlacement.unavailableBody")}
            action={<ButtonLink href="/student/today" variant="ghost" label={t("gradePlacement.back")} />}
          />
        ) : null}

        {status === "ready" && screen?.kind === "choose" ? (
          <Card>
            <section aria-labelledby={headingId} style={{ display: "grid", gap: "var(--space-3)" }}>
              <h2 id={headingId} style={{ margin: 0 }}>
                {t("gradePlacement.chooseTitle")}
              </h2>
              <p style={{ margin: 0 }}>{t("gradePlacement.chooseBody")}</p>
              {screen.choices.map((choice) => (
                <div key={choice.mode} style={{ display: "grid", gap: "var(--space-1)" }}>
                  <Button
                    variant={choice.mode === "standard" ? "primary" : "brand"}
                    label={t(choice.label)}
                    disabled={starting !== null}
                    loading={starting === choice.mode}
                    onClick={() => void start(choice)}
                  />
                  <p style={{ margin: 0 }}>{t(choice.hint)}</p>
                </div>
              ))}
              {starting ? <p style={{ margin: 0 }}>{t("gradePlacement.starting")}</p> : null}
              {startFailed ? <ErrorBanner message={t("gradePlacement.error")} /> : null}
            </section>
          </Card>
        ) : null}

        {status === "ready" && screen?.kind === "question" ? (
          <Card>
            <div style={{ display: "grid", gap: "var(--space-3)" }}>
              <h2 style={{ margin: 0 }} {...contentAttrs({ locale: screen.question.subject.locale, text: screen.question.subject.text })}>
                {t("gradePlacement.subjectHeading", { subject: screen.question.subject.text })}
              </h2>
              <p style={{ margin: 0 }}>
                {t("gradePlacement.questionOf", { current: screen.question.number, max: screen.question.max })}
              </p>
              {screen.question.assisted ? <p style={{ margin: 0 }}>{t("gradePlacement.readAloudHint")}</p> : null}
              {answered > 0 && answer.status === "idle" ? <p style={{ margin: 0 }}>{t("gradePlacement.thanks")}</p> : null}
              <div style={{ display: "flex", justifyContent: "space-between", gap: "var(--space-2)", alignItems: "start" }}>
                <p
                  {...contentAttrs({ locale: screen.question.promptLocale, text: screen.question.prompt })}
                  style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}
                >
                  {screen.question.prompt}
                </p>
                {screen.question.readAloud ? (
                  <ReadAloud
                    label={t("gradePlacement.questionAudio")}
                    text={[screen.question.prompt, ...screen.question.options.map((o) => o.label)].join(". ")}
                    lang={screen.question.promptLocale ?? undefined}
                  />
                ) : null}
              </div>
              {screen.question.interaction ? (
                <ItemInteraction
                  key={screen.question.itemRef}
                  item={screen.question.interaction}
                  t={t}
                  formatNumber={formatNumber}
                  disabled={answer.status === "saving"}
                  submitLabel={t("student.session.items.save")}
                  onSubmit={(body) => void submit(screen.question.itemRef, body)}
                />
              ) : (
                <div role="group" aria-label={t("gradePlacement.answersLabel")} style={{ display: "grid", gap: "var(--space-2)" }}>
                  {screen.question.options.map((opt) => (
                    <Button
                      key={`${screen.question.itemRef}-${opt.index}`}
                      variant="primary"
                      label={opt.label}
                      {...contentAttrs({ text: opt.label })}
                      disabled={answer.status === "saving"}
                      loading={answer.status === "saving" && answer.option === opt.index}
                      onClick={() => void submit(screen.question.itemRef, { option: opt.index })}
                    />
                  ))}
                </div>
              )}
              {answer.status === "saving" ? <p style={{ margin: 0 }}>{t("gradePlacement.saving")}</p> : null}
              {answer.status === "failed" ? (
                <ErrorBanner message={t(answer.error === "offline" ? "gradePlacement.offline" : "gradePlacement.error")} />
              ) : null}
              <div>
                <ButtonLink href="/student/today" variant="ghost" label={t("gradePlacement.skip")} />
              </div>
            </div>
          </Card>
        ) : null}

        {status === "ready" && screen?.kind === "done" ? (
          <>
            <EmptyState title={t("gradePlacement.doneTitle")} body={t("gradePlacement.doneBody")} />
            <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-3)" }}>
              {screen.results.map((r) => (
                <li key={r.subjectKey}>
                  <Card>
                    <div style={{ display: "grid", gap: "var(--space-2)" }}>
                      <h2 style={{ margin: 0 }} {...contentAttrs({ locale: r.subject.locale, text: r.subject.text })}>
                        {r.grade
                          ? t("gradePlacement.subjectPlaced", { subject: r.subject.text, grade: r.grade.text })
                          : t("gradePlacement.subjectNotPlaced", { subject: r.subject.text })}
                      </h2>
                      {r.grade ? (
                        <p style={{ margin: 0 }}>{t(r.clear ? "gradePlacement.confidenceHigh" : "gradePlacement.confidenceLow")}</p>
                      ) : null}
                      {r.placedOut > 0 ? <p style={{ margin: 0 }}>{t("gradePlacement.placedOut", { count: r.placedOut })}</p> : null}
                      {r.revisit.length ? (
                        <section aria-label={t("gradePlacement.revisitTitle")} style={{ display: "grid", gap: "var(--space-1)" }}>
                          <h3 style={{ margin: 0 }}>{t("gradePlacement.revisitTitle")}</h3>
                          <ul style={{ margin: 0, paddingInlineStart: "var(--space-4)" }}>
                            {r.revisit.map((item) => (
                              <li key={item.href}>
                                <a href={item.href} {...contentAttrs({ locale: item.title.locale, text: item.title.text })}>
                                  {item.title.text || t("gradePlacement.revisitItem")}
                                </a>
                              </li>
                            ))}
                          </ul>
                        </section>
                      ) : null}
                      {r.startHref ? (
                        <div>
                          <ButtonLink
                            href={r.startHref}
                            variant="brand"
                            label={t("gradePlacement.startLesson", { subject: r.subject.text })}
                            icon={<span aria-hidden="true">▶</span>}
                          />
                        </div>
                      ) : null}
                    </div>
                  </Card>
                </li>
              ))}
            </ul>
            <div>
              <ButtonLink href="/student/today" variant="ghost" label={t("gradePlacement.back")} />
            </div>
          </>
        ) : null}
      </div>
    </AppShell>
  );
}
