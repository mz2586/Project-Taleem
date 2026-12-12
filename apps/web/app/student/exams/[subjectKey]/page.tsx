"use client";
// One end-of-grade examination (EXAMINATION_CONTRACT.md) — "Taleem end-of-grade examination —
// internal, not an accredited qualification".
//
// - Start → one question at a time ("Question n of N"), every kind answered through the same
//   interaction components as lessons; no right/wrong while answering — the review comes after submit.
// - Resumable: the server reports the open sitting, so a reload carries on where the child stopped.
//   A sitting whose window closed is "not finished", never a result.
// - Time is a guide, recorded and shown; it never ends the sitting or changes the result.
// - Online only: offline, the screen says so plainly; nothing is queued or claimed as sent.
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ExamLabel, ExamResultPanel } from "@/components/examination/ExamParts";
import { CheckQuestion } from "@/components/progression/CheckQuestion";
import { LocalText, Notice } from "@/components/progression/parts";
import { AppShell } from "@/components/student/AppShell";
import { ErrorBanner, Skeleton } from "@/components/student/ui";
import { Button } from "@/design-system/Button";
import { ButtonLink } from "@/design-system/ButtonLink";
import { examAnswerBody, examApi } from "@/lib/examination/api";
import {
  EXAMS_HREF,
  examFailure,
  examQuestionOf,
  examResultView,
  failureText,
  offlineMessage,
  subjectCard,
  windowNote,
  type ExamFailure,
} from "@/lib/examination/view";
import {
  afterExamAnswer,
  examOverview,
  examResult,
  examSitting,
  type ExamResult,
  type ExamSittingView,
  type ExamSubject,
} from "@/lib/examination/wire";
import { useLocale } from "@/lib/i18n/useLocale";
import { watchConnectivity } from "@/lib/offline";
import { pct } from "@/lib/progression/view";
import { useLearner } from "@/lib/session/useLearner";
import { INSTRUCTION_LOCALE_PREFERENCE } from "@/lib/student/journey";
import type { AnswerBody } from "@/lib/student/itemAnswer";

type Phase =
  | { kind: "loading" }
  | { kind: "intro"; expired?: boolean }
  | { kind: "sitting"; sitting: ExamSittingView; resumed: boolean }
  | { kind: "result"; result: ExamResult }
  | { kind: "blocked"; failure: ExamFailure };

export default function ExamSittingPage() {
  const params = useParams<{ subjectKey: string }>();
  const subjectKey = decodeURIComponent(String(params.subjectKey));
  const { studentRef: ref, band } = useLearner();
  const { t, locale, formatNumber, formatPercent } = useLocale();
  const [online, setOnline] = useState(true);
  const [subject, setSubject] = useState<ExamSubject | null>(null);
  const [phase, setPhase] = useState<Phase>({ kind: "loading" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const headingRef = useRef<HTMLHeadingElement | null>(null);

  useEffect(() => watchConnectivity(setOnline), []);
  const preference = useMemo(() => [locale, ...INSTRUCTION_LOCALE_PREFERENCE], [locale]);
  const ctx = useMemo(() => ({ t, locale, formatPercent }), [t, locale, formatPercent]);
  const focusHeading = () => requestAnimationFrame(() => headingRef.current?.focus());

  const open = useCallback(async () => {
    if (!ref) return;
    setPhase({ kind: "loading" });
    setError(null);
    try {
      const overview = examOverview(await examApi.overview(ref), preference);
      const found = overview.subjects.find((s) => s.key === subjectKey) ?? null;
      setSubject(found);
      if (!found) return setPhase({ kind: "blocked", failure: "gone" });
      if (found.status === "in_progress" && found.openSittingId) {
        // The server's resume returns the open sitting (or its result, once submitted).
        const wire = await examApi.sitting(ref, subjectKey, found.openSittingId);
        const sitting = examSitting(wire, subjectKey, preference);
        if (sitting.state === "open") return setPhase({ kind: "sitting", sitting, resumed: true });
        if (sitting.state === "submitted") return setPhase({ kind: "result", result: examResult(wire, preference) });
        return setPhase({ kind: "intro", expired: true });
      }
      if (found.status === "available" && found.canStart) return setPhase({ kind: "intro" });
      setPhase({
        kind: "blocked",
        failure: found.status === "passed" ? "already_passed" : found.status === "retake_later" ? "retake_not_yet" : found.status === "busy" ? "another_open" : "not_ready",
      });
    } catch (e) {
      const failure = examFailure(e);
      setPhase(failure === "expired" ? { kind: "intro", expired: true } : { kind: "blocked", failure });
    }
  }, [ref, subjectKey, preference]);

  useEffect(() => {
    void open();
  }, [open]);

  async function start() {
    if (!online || busy) return;
    setBusy(true);
    setError(null);
    try {
      const sitting = examSitting(await examApi.start(ref, subjectKey), subjectKey, preference);
      setPhase({ kind: "sitting", sitting, resumed: false });
      focusHeading();
    } catch (e) {
      const failure = examFailure(e);
      if (failure === "offline" || failure === "error") setError(t(failure === "offline" ? "examination.offlineBody" : "examination.startError"));
      else setPhase({ kind: "blocked", failure });
    } finally {
      setBusy(false);
    }
  }

  async function answer(sitting: ExamSittingView, body: AnswerBody) {
    if (!online || busy || !sitting.item) return;
    setBusy(true);
    setError(null);
    try {
      // An item is answered once per sitting and a repeat is idempotent, so a retry is safe.
      const wire = await examApi.answer(ref, subjectKey, sitting.sittingId, examAnswerBody(sitting.item.item_ref, body));
      setPhase({ kind: "sitting", sitting: afterExamAnswer(sitting, wire, preference), resumed: false });
      focusHeading();
    } catch (e) {
      if (examFailure(e) === "expired") setPhase({ kind: "intro", expired: true });
      else setError(t("examination.answerError"));
    } finally {
      setBusy(false);
    }
  }

  async function submit(sitting: ExamSittingView) {
    if (!online || busy) return;
    setBusy(true);
    setError(null);
    try {
      setPhase({ kind: "result", result: examResult(await examApi.submit(ref, subjectKey, sitting.sittingId), preference) });
      focusHeading();
    } catch (e) {
      if (examFailure(e) === "expired") setPhase({ kind: "intro", expired: true });
      else setError(t("examination.submitError"));
    } finally {
      setBusy(false);
    }
  }

  const card = subject ? subjectCard(subject, ctx) : null;
  const offline = offlineMessage(phase.kind === "sitting", t);

  return (
    <AppShell title={t("examination.title")} band={band}>
      <div style={{ display: "grid", gap: "var(--space-4)", minWidth: 0 }}>
        <header style={{ display: "grid", gap: "var(--space-1)" }}>
          <h2 ref={headingRef} tabIndex={-1} style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
            {card ? <LocalText value={card.title} /> : t("examination.title")}
          </h2>
          {phase.kind !== "result" ? (
            <ExamLabel claim={t("examination.claim")} notice={t("examination.notice")} onlineOnly={t("examination.onlineOnly")} />
          ) : null}
        </header>

        {!online && phase.kind !== "result" ? (
          <div data-offline="">
            <Notice>
              <strong>{offline.title}</strong> {offline.body}
            </Notice>
          </div>
        ) : null}

        {error ? <ErrorBanner message={error} /> : null}
        {phase.kind === "loading" ? <Skeleton lines={4} label={t("examination.loading")} /> : null}

        {phase.kind === "blocked" ? (
          <section style={{ display: "grid", gap: "var(--space-2)", justifyItems: "start" }}>
            <p style={{ margin: 0 }}>{phase.failure === "retake_not_yet" && card?.detail ? card.detail : failureText(phase.failure, t)}</p>
            {phase.failure === "offline" || phase.failure === "error" ? (
              <Button variant="ghost" label={t("common.tryAgain")} onClick={() => void open()} />
            ) : null}
            {phase.failure === "signed-out" ? <ButtonLink href="/signin" variant="brand" label={t("common.signInAgain")} /> : null}
          </section>
        ) : null}

        {phase.kind === "intro" ? (
          <section style={{ display: "grid", gap: "var(--space-3)", justifyItems: "start" }}>
            {phase.expired ? (
              <Notice>
                <strong>{t("examination.expiredTitle")}</strong> {t("examination.expiredBody")}
              </Notice>
            ) : null}
            {subject && subject.itemCount > 0 ? (
              <p style={{ margin: 0 }}>{t("examination.intro", { count: subject.itemCount, minutes: subject.minutes })}</p>
            ) : null}
            <p style={{ margin: 0 }}>{t("examination.passMarkNote", { mark: pct(ctx, subject?.passMark ?? 60) })}</p>
            <p style={{ margin: 0 }}>{t("examination.noFeedbackNote")}</p>
            <Button
              variant="brand"
              label={t("examination.start")}
              icon={<span aria-hidden="true">▶</span>}
              loading={busy}
              disabled={!online}
              onClick={() => void start()}
            />
          </section>
        ) : null}

        {phase.kind === "sitting" ? (
          <div aria-live="polite" style={{ display: "grid", gap: "var(--space-3)", minWidth: 0 }}>
            {phase.resumed ? <Notice>{t("examination.resumeNote")}</Notice> : null}
            {windowNote(phase.sitting.expiresAt, locale, t) ? (
              <p style={{ margin: 0, fontSize: "var(--font-size-body-min)" }}>{windowNote(phase.sitting.expiresAt, locale, t)}</p>
            ) : null}
            {phase.sitting.item ? (
              <CheckQuestion
                key={phase.sitting.item.item_ref}
                item={phase.sitting.item}
                t={t}
                formatNumber={(n) => formatNumber(n)}
                progress={examQuestionOf(phase.sitting.answered, phase.sitting.total, t)}
                disabled={busy || !online}
                onAnswer={(body) => void answer(phase.sitting, body)}
              />
            ) : (
              <section style={{ display: "grid", gap: "var(--space-2)", justifyItems: "start" }}>
                <p style={{ margin: 0 }}>{t("examination.allAnswered", { total: phase.sitting.total || phase.sitting.answered })}</p>
                <p style={{ margin: 0 }}>{t("examination.submitNote")}</p>
                <Button
                  variant="brand"
                  label={t("examination.submit")}
                  loading={busy}
                  disabled={!online}
                  onClick={() => void submit(phase.sitting)}
                />
              </section>
            )}
          </div>
        ) : null}

        {phase.kind === "result" ? <ExamResultPanel view={examResultView(phase.result, ctx)} t={t} /> : null}

        {phase.kind !== "result" ? (
          <div>
            <ButtonLink href={EXAMS_HREF} variant="ghost" label={t("examination.back")} />
          </div>
        ) : null}
      </div>
    </AppShell>
  );
}
