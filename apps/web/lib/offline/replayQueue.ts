// Durable replay queue for submissions that only an online API accepts — unit-check answers and
// the "finish" of a unit check (PROGRESSION_AND_EXAMINATION_CONTRACT; OFFLINE_SYNC_SPEC.md §8).
//
// Lesson interactions and homework travel through the sync batch (SyncQueue, POST /v1/sync/batch).
// A unit check is different: its paper lives on the server (the sitting is started online and the
// device never holds an answer key), so an answer given while the connection dropped is kept here,
// durably, and replayed against the SAME online route when the connection returns.
//
// Rules (deterministic, mirrored from the server):
//   - idempotency: each entry has a client uuid7 `id`; its server-side key is natural — one answer
//     per (sitting, item), one finish per sitting. A replay the server already holds answers
//     `duplicate: true` and changes nothing.
//   - duplicate prevention on the device: a second answer for the same (sitting, item) is NOT queued
//     (first answer wins — exactly what the server keeps), and a second finish is not queued.
//   - ordering: by `seq` (a persisted monotonic counter, never the wall clock); a finish waits until
//     every answer of its sitting has settled, so the server scores what the child answered.
//   - conflicts are never silently dropped: 400/404/409/410/413/422 (SITTING_EXPIRED, the item is no
//     longer on the paper, …) dead-letter the entry WITH the server's code, kept for support.
//   - transient failures (offline, 5xx) are retried with exponential backoff + full jitter
//     (`nextAttemptAt`), never dead-lettered; 401 stops the drain with the queue untouched; 403
//     HOLDS the entry until the session changes (no hot loop on a withdrawn consent).
//
// C2 data (a learner's answers): only the pseudonymous student_ref, purged with the learner.

import { uuid7 } from "./ids";
import type { KVStore } from "./kv";
import { STORES } from "./kv";
import { backoffMs, classifyFailure } from "./syncClient";
import type { AnswerBody, SyncBlock } from "./types";

// `notification.read`: an in-app notification the learner marked read while offline
// (NOTIFICATIONS_CONTRACT). Idempotent on the server; queued once per notification on the device.
export type ReplayKind = "unit_check.answer" | "unit_check.finish" | "notification.read";
export type ReplayState = "pending" | "failed" | "held" | "dead";

export interface ReplayEntry {
  id: string;
  kind: ReplayKind;
  studentRef: string;
  /** The natural server key: `unit_check:{ref}:{unit}:{sitting}:answer:{item}` / `…:finish`. */
  dedupeKey: string;
  /** Groups a finish with its answers: `{ref}:{unit}:{sitting}`. */
  group: string;
  path: string;
  body: Record<string, unknown> | null;
  seq: number;
  state: ReplayState;
  attempts: number;
  nextAttemptAt: number;
  createdAt: number;
  lastError?: string;
  reason?: string;
}

export interface ReplaySummary {
  sent: number;
  applied: number;
  duplicate: number;
  conflict: number;
  held: number;
  remaining: number;
  blocked: SyncBlock | null;
  /** The earliest time a backed-off entry may be retried (null = nothing waiting). */
  nextAttemptAt: number | null;
}

/** Sends one entry to its online route. Throws an error with a numeric `status` on failure. */
export type ReplaySender = (entry: ReplayEntry) => Promise<unknown>;

const SEQ_KEY = "replay_seq";
const BACKOFF_BASE_MS = 2_000;
const BACKOFF_CAP_MS = 5 * 60_000;

function seg(value: string): string {
  return encodeURIComponent(value);
}

export interface UnitCheckRef {
  studentRef: string;
  unitKey: string;
  sittingId: string;
}

export class ReplayQueue {
  private draining = false;

  constructor(
    private readonly store: KVStore,
    private readonly now: () => number = Date.now,
    private readonly rand: () => number = Math.random,
  ) {}

  private async nextSeq(): Promise<number> {
    const next = ((await this.store.get<number>(STORES.syncMeta, SEQ_KEY)) ?? 0) + 1;
    await this.store.put(STORES.syncMeta, SEQ_KEY, next);
    return next;
  }

  async all(): Promise<ReplayEntry[]> {
    return (await this.store.getAll<ReplayEntry>(STORES.replayQueue)).sort(
      (a, b) => a.seq - b.seq || (a.id < b.id ? -1 : 1),
    );
  }

  private async put(entry: ReplayEntry): Promise<void> {
    await this.store.put(STORES.replayQueue, entry.id, entry);
  }

  private async enqueue(
    fields: Pick<ReplayEntry, "kind" | "studentRef" | "dedupeKey" | "group" | "path" | "body">,
  ): Promise<{ entry: ReplayEntry; duplicate: boolean }> {
    const existing = (await this.all()).find((e) => e.dedupeKey === fields.dedupeKey && e.state !== "dead");
    if (existing) return { entry: existing, duplicate: true };
    const now = this.now();
    const entry: ReplayEntry = {
      ...fields,
      id: uuid7(now),
      seq: await this.nextSeq(),
      state: "pending",
      attempts: 0,
      nextAttemptAt: 0,
      createdAt: now,
    };
    await this.put(entry);
    return { entry, duplicate: false };
  }

  /** Queue a unit-check answer given while offline. First answer per item wins (as on the server). */
  async enqueueUnitCheckAnswer(
    ref: UnitCheckRef & { itemRef: string; answer: AnswerBody; responseTimeMs?: number },
  ): Promise<{ entry: ReplayEntry; duplicate: boolean }> {
    const group = `${ref.studentRef}:${ref.unitKey}:${ref.sittingId}`;
    return this.enqueue({
      kind: "unit_check.answer",
      studentRef: ref.studentRef,
      group,
      dedupeKey: `unit_check:${group}:answer:${ref.itemRef}`,
      path: `/v1/learning/students/${seg(ref.studentRef)}/units/${seg(ref.unitKey)}/checks/${seg(ref.sittingId)}:answer`,
      body: { item_ref: ref.itemRef, ...ref.answer, ...(ref.responseTimeMs !== undefined ? { response_time_ms: ref.responseTimeMs } : {}) },
    });
  }

  /** Queue "finish" for a sitting; it is sent only after that sitting's queued answers settle. */
  async enqueueUnitCheckFinish(ref: UnitCheckRef): Promise<{ entry: ReplayEntry; duplicate: boolean }> {
    const group = `${ref.studentRef}:${ref.unitKey}:${ref.sittingId}`;
    return this.enqueue({
      kind: "unit_check.finish",
      studentRef: ref.studentRef,
      group,
      dedupeKey: `unit_check:${group}:finish`,
      path: `/v1/learning/students/${seg(ref.studentRef)}/units/${seg(ref.unitKey)}/checks/${seg(ref.sittingId)}:finish`,
      body: null,
    });
  }

  /** Queue "mark read" for one of the learner's in-app notifications (once per notification). */
  async enqueueNotificationRead(ref: {
    studentRef: string;
    notificationId: string;
  }): Promise<{ entry: ReplayEntry; duplicate: boolean }> {
    return this.enqueue({
      kind: "notification.read",
      studentRef: ref.studentRef,
      group: `notifications:${ref.studentRef}`,
      dedupeKey: `notification:${ref.studentRef}:read:${ref.notificationId}`,
      path: `/v1/notifications/learners/${seg(ref.studentRef)}/items/${seg(ref.notificationId)}:read`,
      body: null,
    });
  }

  /** Entries waiting to be sent for `owner` (excludes held and dead). */
  async pendingCount(owner?: string): Promise<number> {
    return (await this.all()).filter(
      (e) => (e.state === "pending" || e.state === "failed") && (owner === undefined || e.studentRef === owner),
    ).length;
  }

  async deadLetters(): Promise<ReplayEntry[]> {
    return (await this.all()).filter((e) => e.state === "dead");
  }

  /** Release held entries (a new session; consent re-granted). */
  async releaseHeld(owner?: string): Promise<number> {
    let n = 0;
    for (const e of await this.all()) {
      if (e.state !== "held" || (owner !== undefined && e.studentRef !== owner)) continue;
      await this.put({ ...e, state: "pending", nextAttemptAt: 0 });
      n++;
    }
    return n;
  }

  /** Remove one learner's entries (sign-out / consent withdrawal / purge). */
  async removeLearner(studentRef: string): Promise<number> {
    let n = 0;
    for (const e of await this.all()) {
      if (e.studentRef !== studentRef) continue;
      await this.store.delete(STORES.replayQueue, e.id);
      n++;
    }
    return n;
  }

  /**
   * Send what is due, in order, for `owner` (null = nobody signed in: send nothing). Stops at the
   * first offline / server / auth failure (later entries would fail the same way); continues past
   * per-entry conflicts and permission holds. `force` ignores backoff times (connectivity came back).
   */
  async drain(send: ReplaySender, opts: { owner: string | null; force?: boolean }): Promise<ReplaySummary> {
    const summary: ReplaySummary = {
      sent: 0,
      applied: 0,
      duplicate: 0,
      conflict: 0,
      held: 0,
      remaining: 0,
      blocked: null,
      nextAttemptAt: null,
    };
    if (opts.owner === null) {
      summary.blocked = "auth";
      return this.finish(summary, undefined);
    }
    if (this.draining) return this.finish(summary, opts.owner);
    this.draining = true;
    try {
      const now = this.now();
      const tried = new Set<string>();
      // Passes: a finish deferred behind its answers goes out in the same drain once they settle.
      for (;;) {
        let progressed = false;
        let deferred = false;
        for (const entry of await this.all()) {
          if (tried.has(entry.id) || entry.studentRef !== opts.owner) continue;
          if (entry.state !== "pending" && entry.state !== "failed") continue;
          if (!opts.force && entry.nextAttemptAt > now) continue;
          if (entry.kind === "unit_check.finish" && (await this.answersOutstanding(entry))) {
            deferred = true;
            continue;
          }
          tried.add(entry.id);
          summary.sent++;
          try {
            const response = (await send(entry)) as { duplicate?: unknown } | null | undefined;
            if (response && response.duplicate === true) summary.duplicate++;
            else summary.applied++;
            await this.store.delete(STORES.replayQueue, entry.id);
            progressed = true;
          } catch (err) {
            const stop = await this.fail(entry, err, summary);
            if (stop) {
              summary.blocked = stop;
              return this.finish(summary, opts.owner);
            }
            progressed = true;
          }
        }
        if (!deferred || !progressed) break;
      }
      return this.finish(summary, opts.owner);
    } finally {
      this.draining = false;
    }
  }

  private async answersOutstanding(finish: ReplayEntry): Promise<boolean> {
    return (await this.all()).some(
      (e) => e.group === finish.group && e.kind === "unit_check.answer" && e.state !== "dead",
    );
  }

  // Returns the block that stops the drain, or null to continue with the next entry.
  private async fail(entry: ReplayEntry, err: unknown, summary: ReplaySummary): Promise<SyncBlock | null> {
    const failure = classifyFailure(err);
    const e = err as { status?: unknown; problem?: { code?: unknown } } | null;
    if (e?.status === 404 || e?.status === 410) {
      // The sitting (or the learner's view of it) is gone: a conflict, kept with its code.
      summary.conflict++;
      const code = typeof e.problem?.code === "string" ? e.problem.code : `HTTP_${String(e.status)}`;
      await this.put({ ...entry, state: "dead", reason: code, lastError: failure.message });
      return null;
    }
    switch (failure.kind) {
      case "offline":
      case "server": {
        const attempts = entry.attempts + 1;
        const wait = backoffMs(attempts, BACKOFF_BASE_MS, BACKOFF_CAP_MS, this.rand);
        await this.put({ ...entry, state: "failed", attempts, nextAttemptAt: this.now() + wait, lastError: failure.message });
        return failure.kind;
      }
      case "unauthorized":
        return "auth";
      case "forbidden":
        summary.held++;
        await this.put({ ...entry, state: "held", reason: failure.code, lastError: failure.message });
        return null;
      case "invalid":
        summary.conflict++;
        await this.put({ ...entry, state: "dead", reason: failure.code, lastError: failure.message });
        return null;
    }
  }

  private async finish(summary: ReplaySummary, owner: string | undefined): Promise<ReplaySummary> {
    const waiting = (await this.all()).filter(
      (e) => (e.state === "pending" || e.state === "failed") && (owner === undefined || e.studentRef === owner),
    );
    summary.remaining = waiting.length;
    const times = waiting.map((e) => e.nextAttemptAt).filter((t) => t > 0);
    summary.nextAttemptAt = times.length > 0 ? Math.min(...times) : null;
    return summary;
  }
}
