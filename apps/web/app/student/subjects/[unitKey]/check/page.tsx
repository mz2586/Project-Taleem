"use client";
// A unit check (PROGRESSION_AND_EXAMINATION_CONTRACT §2): "Taleem unit check — not a certificate".
//
// - Start → one question at a time ("Question n of N"), every kind answered through the same
//   interaction components as lessons, no per-question right/wrong — the result comes at the end.
// - Resumable: the sitting id is kept in session storage (guarded; the check works without it) and
//   the server may also report the open sitting, so a reload carries on where the child stopped.
//   A sitting that ran out is "not finished", never failed.
// - Starts online only (the paper is assembled on the server). Once started, the still-unanswered
//   questions are kept on this phone (lib/progression/offlineCheck.ts), so a dropped connection does
//   not stop the child: each answer is "saved on this phone" in the durable replay queue and sent to
//   the same `:answer` route when the connection returns (one answer per item, so a replay never
//   counts twice); "finish" waits behind them. The phone never scores: the result is shown only once
//   the server marked the check. A conflict (the check ran out meanwhile) is told, never hidden.
// - Finish → score, passed / "not yet", the per-idea breakdown, ideas to practise, and the retake rule.
// The rules are pure and unit-tested in lib/progression/{wire,view,sitting,offlineCheck}.ts.
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { CheckQuestion } from "@/components/progression/CheckQuestion";
import { CheckResultPanel } from "@/components/progression/CheckResultPanel";
import { ClaimLine, LocalText, Notice } from "@/components/progression/parts";
import { AppShell } from "@/components/student/AppShell";
import { ErrorBanner, Skeleton } from "@/components/student/ui";
import { Button } from "@/design-system/Button";
import { ButtonLink } from "@/design-system/ButtonLink";
import { useLocale } from "@/lib/i18n/useLocale";
import { currentlyOnline, watchConnectivity, type OfflineClient } from "@/lib/offline";
import { checkAnswerBody, pathApi, unitCheckApi } from "@/lib/progression/api";
import {
  dropPaper,
  keepPaper,
  offlineSittingView,
  paperExpired,
  paperFromSitting,
  pendingStage,
  queuedCheckState,
  readPaper,
  sittingGroup,
  withoutItem,
  type PendingStage,
  type QueuedCheckState,
} from "@/lib/progression/offlineCheck";
import { browserSessionStore, forgetSitting, readStoredSitting, rememberSitting, resumePlan } from "@/lib/progression/sitting";
import type { AnswerResultWire, FinishWire, SittingWire } from "@/lib/progression/types";
import {
  checkFailure,
  checkOfflineMessage,
  pct,
  questionOf,
  resultView,
  retakeRule,
  titleOr,
  type CheckFailure,
} from "@/lib/progression/view";
import { afterAnswer, checkResult, findUnit, pathView, sittingView, type CheckResult, type SittingView, type UnitView } from "@/lib/progression/wire";
import { useLearner } from "@/lib/session/useLearner";
import { INSTRUCTION_LOCALE_PREFERENCE } from "@/lib/student/journey";
import type { AnswerBody } from "@/lib/student/itemAnswer";
import { getOfflineClient } from "@/lib/student/offlineClient";
import { answerOrQueue, finishOrQueue } from "@/lib/student/offlineUnitCheck";

type Phase =
  | { kind: "loading" }
  | { kind: "intro"; expired?: boolean }
  /** `local`: shown from the questions kept on this phone (answers wait in the replay queue). */
  | { kind: "sitting"; sitting: SittingView; resumed: boolean; local: boolean }
  /** Finished on this phone; the answers (and the finish) wait to be marked by the server. */
  | { kind: "pending"; sittingId: string; stage: PendingStage }
  | { kind: "result"; result: CheckResult }
  | { kind: "blocked"; failure: CheckFailure; noPaper?: boolean };

const nowSeconds = () => Math.floor(Date.now() / 1000);
const POLL_MS = 2_000;

/** A scored sitting read back (the resume route returns the result once it is marked). */
function scored(wire: SittingWire): FinishWire | null {
  const w = wire as SittingWire & FinishWire;
  return typeof w.score_percent === "number" ? w : null;
}

export default function UnitCheckPage() {
  const params = useParams<{ unitKey: string }>();
  const unitKey = decodeURIComponent(String(params.unitKey));
  const { studentRef: ref, band } = useLearner();
  const { t, locale, formatNumber, formatPercent } = useLocale();
  const [online, setOnline] = useState(true);
  const [unit, setUnit] = useState<UnitView | null>(null);
  const [phase, setPhase] = useState<Phase>({ kind: "loading" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedOnPhone, setSavedOnPhone] = useState(false);
  const headingRef = useRef<HTMLHeadingElement | null>(null);
  const shownAt = useRef(Date.now());
  // The offline client (IndexedDB: replay queue + read cache). Browser only; null without IndexedDB.
  const client = useMemo<OfflineClient | null>(
    () => (typeof window !== "undefined" && typeof indexedDB !== "undefined" ? getOfflineClient() : null),
    [],
  );

  useEffect(() => watchConnectivity(setOnline), []);

  const preference = useMemo(() => [locale, ...INSTRUCTION_LOCALE_PREFERENCE], [locale]);
  const ctx = useMemo(() => ({ t, locale, formatPercent }), [t, locale, formatPercent]);

  const queued = useCallback(
    async (sittingId: string): Promise<QueuedCheckState> =>
      queuedCheckState(client ? await client.sync.replay.all() : [], sittingGroup(ref, unitKey, sittingId)),
    [client, ref, unitKey],
  );

  /** Keep the remaining questions of a sitting the server returned (best effort). */
  const keep = useCallback(
    async (wire: SittingWire) => {
      const paper = paperFromSitting(wire, unitKey);
      if (client && ref && paper) await keepPaper(client.reads, ref, paper).catch(() => undefined);
    },
    [client, ref, unitKey],
  );

  /** With no connection: carry on from the kept questions, or wait for the queued finish. */
  const fromPhone = useCallback(async (): Promise<Phase | null> => {
    if (!client || !ref) return null;
    const paper = await readPaper(client.reads, ref, unitKey).catch(() => null);
    if (!paper || paperExpired(paper, nowSeconds())) return null;
    const q = await queued(paper.sittingId);
    if (q.finishQueued) return { kind: "pending", sittingId: paper.sittingId, stage: pendingStage(q, false) };
    return { kind: "sitting", sitting: offlineSittingView(paper, q, preference), resumed: true, local: true };
  }, [client, ref, unitKey, queued, preference]);

  const open = useCallback(async () => {
    if (!ref) return;
    setPhase({ kind: "loading" });
    setError(null);
    const store = browserSessionStore();
    // Answers saved on this phone go first, so the server's view below already holds them.
    if (client && currentlyOnline()) await client.sync.drainReplay(true).catch(() => undefined);
    try {
      const found = findUnit(pathView(await pathApi.path(ref), preference), unitKey);
      setUnit(found);
      const plan = resumePlan(readStoredSitting(store, ref, unitKey), found?.check.openSittingId ?? null, nowSeconds());
      if (plan.kind === "expired") {
        forgetSitting(store, ref, unitKey);
        setPhase({ kind: "intro", expired: true });
        return;
      }
      if (plan.kind === "resume") {
        const q = await queued(plan.sittingId);
        if (q.finishQueued) {
          // Finished on this phone and still waiting to be sent: say so, then show the result.
          setPhase({ kind: "pending", sittingId: plan.sittingId, stage: pendingStage(q, true) });
          return;
        }
        if (q.waiting > 0) {
          // Answers still waiting (the server did not take them yet): go on from the kept questions.
          const local = await fromPhone();
          if (local) {
            setPhase(local);
            return;
          }
        }
        try {
          const wire = await unitCheckApi.sitting(ref, unitKey, plan.sittingId);
          const done = scored(wire);
          if (done) {
            forgetSitting(store, ref, unitKey);
            if (client) await dropPaper(client.reads, ref, unitKey).catch(() => undefined);
            setPhase({ kind: "result", result: checkResult(done, preference) });
            return;
          }
          const sitting = sittingView(wire, unitKey, preference);
          if (sitting.state === "open" && (sitting.expiresAt === null || sitting.expiresAt > nowSeconds())) {
            rememberSitting(store, ref, unitKey, { sittingId: sitting.sittingId, expiresAt: sitting.expiresAt });
            await keep(wire);
            setPhase({ kind: "sitting", sitting, resumed: true, local: false });
            return;
          }
          forgetSitting(store, ref, unitKey);
          setPhase({ kind: "intro", expired: sitting.state === "incomplete" || sitting.state === "open" });
          return;
        } catch (e) {
          const failure = checkFailure(e);
          if (failure === "offline" || failure === "signed-out") throw e;
          forgetSitting(store, ref, unitKey);
          setPhase({ kind: "intro", expired: failure === "expired" });
          return;
        }
      }
      setPhase(found && found.check.available ? { kind: "intro" } : { kind: "blocked", failure: "not_available" });
    } catch (e) {
      const failure = checkFailure(e);
      if (failure === "offline") {
        const local = await fromPhone();
        if (local) {
          setPhase(local);
          return;
        }
        setPhase({ kind: "blocked", failure, noPaper: readStoredSitting(store, ref, unitKey) !== null });
        return;
      }
      setPhase({ kind: "blocked", failure });
    }
  }, [ref, unitKey, preference, client, queued, keep, fromPhone]);

  useEffect(() => {
    void open();
  }, [open]);

  const focusHeading = () => requestAnimationFrame(() => headingRef.current?.focus());

  const item = phase.kind === "sitting" ? phase.sitting.item : null;
  useEffect(() => {
    shownAt.current = Date.now();
  }, [item?.item_ref]);

  /** The server has everything: read the result (finish is idempotent once marked). */
  const collect = useCallback(
    async (sittingId: string, conflict: boolean): Promise<boolean> => {
      try {
        const result = checkResult(await unitCheckApi.finish(ref, unitKey, sittingId), preference);
        forgetSitting(browserSessionStore(), ref, unitKey);
        if (client) await dropPaper(client.reads, ref, unitKey).catch(() => undefined);
        setPhase({ kind: "result", result });
        focusHeading();
        return true;
      } catch (e) {
        const failure = checkFailure(e);
        if (failure === "offline") return false; // try again on the next tick
        if (failure === "expired") {
          forgetSitting(browserSessionStore(), ref, unitKey);
          if (client) await dropPaper(client.reads, ref, unitKey).catch(() => undefined);
          setPhase({ kind: "intro", expired: true });
        } else if (conflict) {
          // Something the phone kept was refused (kept for help); the server still has the check.
          setPhase((p) => (p.kind === "pending" && p.sittingId === sittingId ? { ...p, stage: "conflict" } : p));
        } else setError(t("progression.check.finishError"));
        return true;
      }
    },
    [client, ref, unitKey, preference, t],
  );

  // While the answers wait on this phone: follow the queue; once it has drained, fetch the result.
  const pendingId = phase.kind === "pending" ? phase.sittingId : null;
  useEffect(() => {
    if (!pendingId) return;
    let alive = true;
    let collecting = false;
    let settledOnce = false;
    const tick = async () => {
      const q = await queued(pendingId);
      if (!alive) return;
      const stage = pendingStage(q, currentlyOnline());
      if (stage === "settled" || stage === "conflict") {
        if (!currentlyOnline() || collecting || settledOnce) return;
        collecting = true;
        settledOnce = await collect(pendingId, q.conflict !== null);
        collecting = false;
        return;
      }
      setPhase((p) => (p.kind === "pending" && p.sittingId === pendingId && p.stage !== stage ? { ...p, stage } : p));
    };
    void tick();
    const timer = setInterval(() => void tick(), POLL_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [pendingId, queued, collect]);

  // Back online: send what waits now (the app-wide scheduler also retries with backoff).
  useEffect(() => {
    if (online && client) void client.sync.drainReplay(true).catch(() => undefined);
  }, [online, client]);

  async function start() {
    if (!online || busy) return;
    setBusy(true);
    setError(null);
    try {
      const wire = await unitCheckApi.start(ref, unitKey);
      const sitting = sittingView(wire, unitKey, preference);
      rememberSitting(browserSessionStore(), ref, unitKey, { sittingId: sitting.sittingId, expiresAt: sitting.expiresAt });
      await keep(wire);
      setPhase({ kind: "sitting", sitting, resumed: false, local: false });
      focusHeading();
    } catch (e) {
      const failure = checkFailure(e);
      if (failure === "retake_not_yet" || failure === "not_available") setPhase({ kind: "blocked", failure });
      else setError(t(failure === "offline" ? "progression.check.offlineBodyStart" : "progression.check.startError"));
    } finally {
      setBusy(false);
    }
  }

  async function answer(sitting: SittingView, body: AnswerBody) {
    if (busy || !sitting.item) return;
    setBusy(true);
    setError(null);
    setSavedOnPhone(false);
    const itemRef = sitting.item.item_ref;
    try {
      if (!client) {
        // No IndexedDB on this browser: online only, exactly as before.
        const wire = await unitCheckApi.answer(ref, unitKey, sitting.sittingId, checkAnswerBody(itemRef, body));
        setPhase({ kind: "sitting", sitting: afterAnswer(sitting, wire, preference), resumed: false, local: false });
        focusHeading();
        return;
      }
      // §2: an item is answered once per sitting and a repeat is idempotent, so a replay after a
      // dropped connection is safe. No network: the answer waits in the replay queue.
      const out = await answerOrQueue<AnswerResultWire>(client.sync.replay, {
        studentRef: ref,
        unitKey,
        sittingId: sitting.sittingId,
        itemRef,
        answer: body,
        responseTimeMs: Math.max(0, Date.now() - shownAt.current),
      });
      const paper = await readPaper(client.reads, ref, unitKey).catch(() => null);
      const kept = paper && paper.sittingId === sitting.sittingId ? withoutItem(paper, itemRef) : null;
      if (kept) await keepPaper(client.reads, ref, kept).catch(() => undefined);
      if (out.sent) {
        setPhase({ kind: "sitting", sitting: afterAnswer(sitting, out.result, preference), resumed: false, local: false });
      } else {
        setSavedOnPhone(true);
        if (kept) setPhase({ kind: "sitting", sitting: offlineSittingView(kept, await queued(sitting.sittingId), preference), resumed: false, local: true });
        else setPhase({ kind: "blocked", failure: "offline", noPaper: true });
        if (currentlyOnline()) void client.sync.drainReplay(true).catch(() => undefined);
      }
      focusHeading();
    } catch (e) {
      const failure = checkFailure(e);
      if (failure === "expired") {
        forgetSitting(browserSessionStore(), ref, unitKey);
        if (client) await dropPaper(client.reads, ref, unitKey).catch(() => undefined);
        setPhase({ kind: "intro", expired: true });
      } else setError(t("progression.check.answerError"));
    } finally {
      setBusy(false);
    }
  }

  async function finish(sitting: SittingView) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      if (!client) {
        const result = checkResult(await unitCheckApi.finish(ref, unitKey, sitting.sittingId), preference);
        forgetSitting(browserSessionStore(), ref, unitKey);
        setPhase({ kind: "result", result });
        focusHeading();
        return;
      }
      const out = await finishOrQueue<FinishWire>(client.sync.replay, { studentRef: ref, unitKey, sittingId: sitting.sittingId });
      if (out.sent) {
        forgetSitting(browserSessionStore(), ref, unitKey);
        await dropPaper(client.reads, ref, unitKey).catch(() => undefined);
        setPhase({ kind: "result", result: checkResult(out.result, preference) });
      } else {
        setPhase({ kind: "pending", sittingId: sitting.sittingId, stage: currentlyOnline() ? "sending" : "waiting" });
        if (currentlyOnline()) void client.sync.drainReplay(true).catch(() => undefined);
      }
      focusHeading();
    } catch (e) {
      const failure = checkFailure(e);
      if (failure === "expired") {
        forgetSitting(browserSessionStore(), ref, unitKey);
        if (client) await dropPaper(client.reads, ref, unitKey).catch(() => undefined);
        setPhase({ kind: "intro", expired: true });
      } else setError(t("progression.check.finishError"));
    } finally {
      setBusy(false);
    }
  }

  const unitTitle = unit ? titleOr(unit.title, t("progression.path.untitledUnit")) : null;
  const inSitting = phase.kind === "sitting" || phase.kind === "pending";
  // Online: always. Offline: from the questions kept on this phone (needs IndexedDB for the queue).
  const canGoOn = phase.kind === "sitting" && (phase.local ? !!client : online || !!client);
  const offline = checkOfflineMessage(inSitting || (phase.kind === "blocked" && !!phase.noPaper), t, canGoOn || phase.kind === "pending");

  return (
    <AppShell title={t("progression.check.title")} band={band}>
      <div style={{ display: "grid", gap: "var(--space-4)", minWidth: 0 }}>
        <header style={{ display: "grid", gap: "var(--space-1)" }}>
          <h2 ref={headingRef} tabIndex={-1} style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
            {unitTitle ? <LocalText value={unitTitle} /> : t("progression.check.title")}
          </h2>
          <ClaimLine text={t("progression.check.claim")} />
        </header>

        {!online && phase.kind !== "result" && phase.kind !== "pending" ? (
          <div data-offline="" style={{ display: "grid", gap: "var(--space-1)" }}>
            <Notice>
              <strong>{offline.title}</strong> {offline.body}
            </Notice>
          </div>
        ) : null}

        {error ? <ErrorBanner message={error} /> : null}

        {phase.kind === "loading" ? <Skeleton lines={4} label={t("progression.check.loading")} /> : null}

        {phase.kind === "blocked" ? (
          <section style={{ display: "grid", gap: "var(--space-2)", justifyItems: "start" }}>
            <p style={{ margin: 0 }}>
              {phase.failure === "retake_not_yet" && unit
                ? retakeRule(unit.check, ctx)
                : phase.failure === "retake_not_yet"
                  ? t("progression.check.retakeRule")
                  : phase.failure === "not_available" || phase.failure === "gone"
                    ? t("progression.check.notAvailable")
                    : phase.failure === "offline"
                      ? offline.body
                      : phase.failure === "signed-out"
                        ? t("common.signedOut")
                        : t("progression.check.startError")}
            </p>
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
                <strong>{t("progression.check.expiredTitle")}</strong> {t("progression.check.expiredBody")}
              </Notice>
            ) : null}
            <p style={{ margin: 0 }}>
              {unit?.check.itemCount
                ? t("progression.check.intro", { count: unit.check.itemCount })
                : t("progression.check.introNoCount")}
            </p>
            <p style={{ margin: 0 }}>{t("progression.check.passMarkNote", { mark: pct(ctx, unit?.check.passMark ?? 70) })}</p>
            <p style={{ margin: 0 }}>{t("progression.check.noFeedbackNote")}</p>
            <p style={{ margin: 0, fontSize: "var(--font-size-body-min)" }}>{t("progression.check.onlineOnly")}</p>
            <Button
              variant="brand"
              label={t("progression.check.start")}
              icon={<span aria-hidden="true">▶</span>}
              loading={busy}
              disabled={!online}
              onClick={() => void start()}
            />
          </section>
        ) : null}

        {phase.kind === "sitting" ? (
          <div aria-live="polite" data-check-local={phase.local ? "" : undefined} style={{ display: "grid", gap: "var(--space-3)", minWidth: 0 }}>
            {phase.resumed && !phase.local ? <Notice>{t("progression.check.resumeNote")}</Notice> : null}
            {savedOnPhone ? (
              <p role="status" data-saved-on-phone="" style={{ margin: 0, color: "var(--color-brand)" }}>
                <span aria-hidden="true">✓ </span>
                {t("progression.check.savedOnPhone")}
              </p>
            ) : null}
            {phase.sitting.item ? (
              <CheckQuestion
                key={phase.sitting.item.item_ref}
                item={phase.sitting.item}
                t={t}
                formatNumber={(n) => formatNumber(n)}
                progress={questionOf(phase.sitting.answered, phase.sitting.total, t)}
                disabled={busy || !canGoOn}
                onAnswer={(body) => void answer(phase.sitting, body)}
              />
            ) : (
              <section style={{ display: "grid", gap: "var(--space-2)", justifyItems: "start" }}>
                <p style={{ margin: 0 }}>{t("progression.check.allAnswered", { total: phase.sitting.total || phase.sitting.answered })}</p>
                <Button
                  variant="brand"
                  label={t("progression.check.finish")}
                  loading={busy}
                  disabled={!canGoOn}
                  onClick={() => void finish(phase.sitting)}
                />
              </section>
            )}
          </div>
        ) : null}

        {phase.kind === "pending" ? (
          <section aria-live="polite" data-check-pending={phase.stage} style={{ display: "grid", gap: "var(--space-2)", justifyItems: "start" }}>
            <Notice>
              <strong>{t("progression.check.pendingTitle")}</strong>{" "}
              {phase.stage === "conflict"
                ? t("progression.check.pendingConflict")
                : phase.stage === "sending" || phase.stage === "settled"
                  ? t("progression.check.pendingSending")
                  : t("progression.check.pendingWaiting")}
            </Notice>
            <Button variant="ghost" label={t("progression.check.checkAgain")} disabled={!online} onClick={() => void open()} />
          </section>
        ) : null}

        {phase.kind === "result" ? <CheckResultPanel view={resultView(phase.result, ctx)} t={t} /> : null}

        {phase.kind !== "result" ? (
          <div>
            <ButtonLink href="/student/subjects" variant="ghost" label={t("progression.check.backToLearn")} />
          </div>
        ) : null}
      </div>
    </AppShell>
  );
}
