// Carrying a unit check on without the internet (OFFLINE_SYNC_SPEC.md §8.2; contract
// `remaining_items` on the sitting).
//
// A unit check is STARTED online: the paper is assembled on the server and the phone never holds an
// answer key. The sitting the server returns lists every still-unanswered item (learner view only),
// and that list is kept on this phone (the offline read cache, purged with the learner). If the
// connection drops, the child goes on answering from it:
//   - each answer goes into the durable replay queue (lib/offline/replayQueue.ts) and is replayed to
//     the SAME `:answer` route when the connection returns — one answer per item (the server keeps
//     the first; a replay answers `duplicate: true`), so it can never count twice;
//   - "finish" is queued behind that sitting's answers and sent only once they settled;
//   - the SCORE is never worked out here: the screen says "saved on this phone" and shows the result
//     only after the server marked the check (GET on the sitting returns the scored result);
//   - a conflict (the check ran out meanwhile, an item no longer on the paper) is kept in the queue
//     with the server's code and told to the child, never silently dropped.
//
// Everything here is pure (tested) except the two cache helpers, which take the read cache.

import type { ReplayEntry } from "../offline/replayQueue";
import type { ReadCache } from "../offline/readCache";
import type { CheckItemWire, SittingWire } from "./types";
import { checkItem, type SittingView } from "./wire";

/** The paper of one open sitting, as kept on this phone (no key, no answers, no score). */
export interface CachedPaper {
  sittingId: string;
  unitKey: string;
  /** Epoch seconds; null when the server gave none. */
  expiresAt: number | null;
  total: number;
  /** Items still to answer when cached, in paper order (an answer sent online removes its item). */
  items: CheckItemWire[];
}

export const PAPER_ENDPOINT_PREFIX = "unit_check_paper";

export function paperEndpoint(unitKey: string): string {
  return `${PAPER_ENDPOINT_PREFIX}:${unitKey}`;
}

/** The group key the replay queue files a sitting's answers (and finish) under. */
export function sittingGroup(studentRef: string, unitKey: string, sittingId: string): string {
  return `${studentRef}:${unitKey}:${sittingId}`;
}

function seconds(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value > 1e12 ? Math.floor(value / 1000) : value;
  if (typeof value === "string" && value.trim() !== "") {
    const ms = Date.parse(value);
    return Number.isNaN(ms) ? null : Math.floor(ms / 1000);
  }
  return null;
}

/** The paper to keep from a sitting the server returned (null: an older server sent none). */
export function paperFromSitting(wire: SittingWire, unitKey: string): CachedPaper | null {
  const items = wire.remaining_items;
  if (!Array.isArray(items) || typeof wire.sitting_id !== "string" || !wire.sitting_id) return null;
  const valid = items.filter((i): i is CheckItemWire => !!i && typeof i === "object" && typeof i.item_ref === "string" && i.item_ref !== "");
  return {
    sittingId: wire.sitting_id,
    unitKey: typeof wire.unit_key === "string" && wire.unit_key ? wire.unit_key : unitKey,
    expiresAt: seconds(wire.expires_at),
    total: typeof wire.total === "number" && wire.total > 0 ? Math.floor(wire.total) : valid.length,
    items: valid,
  };
}

/** The paper after an answer the server accepted online (that item no longer waits). */
export function withoutItem(paper: CachedPaper, itemRef: string): CachedPaper {
  return { ...paper, items: paper.items.filter((i) => i.item_ref !== itemRef) };
}

export function paperExpired(paper: CachedPaper, nowSeconds: number): boolean {
  return paper.expiresAt !== null && paper.expiresAt <= nowSeconds;
}

/** What the replay queue holds for one sitting. */
export interface QueuedCheckState {
  /** Item refs answered on this phone and not yet confirmed (excluding conflicts). */
  answered: Set<string>;
  /** Entries still to send (answers + finish). */
  waiting: number;
  finishQueued: boolean;
  /** The server's code for the first entry it refused (kept for help), else null. */
  conflict: string | null;
}

export function queuedCheckState(entries: readonly ReplayEntry[], group: string): QueuedCheckState {
  const out: QueuedCheckState = { answered: new Set(), waiting: 0, finishQueued: false, conflict: null };
  for (const e of entries) {
    if (e.group !== group) continue;
    if (e.state === "dead") {
      out.conflict = out.conflict ?? e.reason ?? "CONFLICT";
      continue;
    }
    out.waiting++;
    if (e.kind === "unit_check.finish") out.finishQueued = true;
    else {
      const ref = e.body?.["item_ref"];
      if (typeof ref === "string") out.answered.add(ref);
    }
  }
  return out;
}

/**
 * The sitting as this phone sees it with no connection: the next item is the first one of the kept
 * paper that is not already waiting in the queue. Counts are the server's total minus what is still
 * unanswered — never a score.
 */
export function offlineSittingView(paper: CachedPaper, queued: QueuedCheckState, preference: readonly string[]): SittingView {
  const open = paper.items.filter((i) => !queued.answered.has(i.item_ref));
  const total = Math.max(paper.total, paper.items.length);
  const next = open[0] ?? null;
  return {
    sittingId: paper.sittingId,
    unitKey: paper.unitKey,
    expiresAt: paper.expiresAt,
    total,
    answered: total - open.length,
    item: checkItem(next, preference),
    state: "open",
  };
}

/** Where the check stands while its answers wait on this phone. */
export type PendingStage = "waiting" | "sending" | "conflict" | "settled";

export function pendingStage(queued: QueuedCheckState, online: boolean): PendingStage {
  if (queued.waiting === 0) return queued.conflict ? "conflict" : "settled";
  return online ? "sending" : "waiting";
}

// ---- the cache (the offline read cache: purged with the learner, like every cached read) ----------

export async function keepPaper(cache: ReadCache, studentRef: string, paper: CachedPaper): Promise<void> {
  await cache.put<CachedPaper>(studentRef, paperEndpoint(paper.unitKey), paper);
}

export async function readPaper(cache: ReadCache, studentRef: string, unitKey: string): Promise<CachedPaper | null> {
  const found = await cache.get<CachedPaper>(studentRef, paperEndpoint(unitKey));
  const body = found?.body;
  if (!body || typeof body.sittingId !== "string" || !Array.isArray(body.items)) return null;
  return body;
}

/** Forget the kept paper (finished, expired, or a different sitting). Answers in the queue stay. */
export async function dropPaper(cache: ReadCache, studentRef: string, unitKey: string): Promise<void> {
  await cache.put<CachedPaper | null>(studentRef, paperEndpoint(unitKey), null);
}
