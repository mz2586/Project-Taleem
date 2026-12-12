// Unit-check answers when the connection drops (OFFLINE_SYNC_SPEC.md §8.3).
//
// A unit check is started online (its paper is on the server; the phone never holds an answer
// key). If the network drops mid-check, an answer — or the "finish" — is kept in the durable replay
// queue (lib/offline/replayQueue.ts) and sent to the SAME route when the connection returns. The
// server keeps one answer per item per sitting, so a replay can never count twice; a check that
// expired meanwhile comes back as a conflict the child is told about, never silently lost.
//
// `replaySender` is what the offline client uses to send a queued entry; `answerOrQueue` /
// `finishOrQueue` are what a unit-check screen calls instead of the bare API.

import type { AnswerBody, ReplayEntry, ReplayQueue, ReplaySender } from "../offline";
import { currentAccessToken, withSession } from "../session/store";
import { API_BASE } from "./config";
import { ApiError } from "./types";

async function post(path: string, body: Record<string, unknown> | null): Promise<unknown> {
  const token = currentAccessToken();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method: "POST",
      headers: { "content-type": "application/json", ...(token ? { authorization: `Bearer ${token}` } : {}) },
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
  } catch {
    throw new ApiError(0, { code: "OFFLINE", detail: "network unavailable" });
  }
  if (!res.ok) {
    let problem: Record<string, unknown> = { code: res.statusText, status: res.status };
    try {
      problem = { ...(await res.json()), status: res.status };
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, problem);
  }
  return res.status === 204 ? undefined : res.json();
}

/** Sends one queued entry to its online route, with a fresh session. */
export const replaySender: ReplaySender = (entry: ReplayEntry) => withSession(() => post(entry.path, entry.body));

export type SubmitOutcome<T> = { sent: true; result: T } | { sent: false; queued: true; duplicate: boolean };

function isOffline(error: unknown): boolean {
  return error instanceof ApiError ? error.status === 0 : (error as { status?: unknown } | null)?.status === 0;
}

export interface UnitCheckTarget {
  studentRef: string;
  unitKey: string;
  sittingId: string;
}

/**
 * Answer one unit-check item: online it is sent at once; with no network it is queued (first
 * answer per item wins, as on the server) and `{ sent: false, queued: true }` is returned so the
 * screen can say "saved on this phone". Any other error is the server's answer and is rethrown.
 */
export async function answerOrQueue<T>(
  queue: ReplayQueue,
  target: UnitCheckTarget & { itemRef: string; answer: AnswerBody; responseTimeMs?: number },
  send: (path: string, body: Record<string, unknown>) => Promise<T> = (p, b) => withSession(() => post(p, b) as Promise<T>),
): Promise<SubmitOutcome<T>> {
  const queued = await queue.all();
  const group = `${target.studentRef}:${target.unitKey}:${target.sittingId}`;
  // Something of this sitting is already waiting: keep the order (queue behind it).
  if (!queued.some((e) => e.group === group && e.state !== "dead")) {
    const path = `/v1/learning/students/${encodeURIComponent(target.studentRef)}/units/${encodeURIComponent(target.unitKey)}/checks/${encodeURIComponent(target.sittingId)}:answer`;
    const body = { item_ref: target.itemRef, ...target.answer, ...(target.responseTimeMs !== undefined ? { response_time_ms: target.responseTimeMs } : {}) };
    try {
      return { sent: true, result: await send(path, body) };
    } catch (error) {
      if (!isOffline(error)) throw error;
    }
  }
  const { duplicate } = await queue.enqueueUnitCheckAnswer(target);
  return { sent: false, queued: true, duplicate };
}

/** Finish a sitting, or queue the finish behind its queued answers when offline. */
export async function finishOrQueue<T>(
  queue: ReplayQueue,
  target: UnitCheckTarget,
  send: (path: string) => Promise<T> = (p) => withSession(() => post(p, null) as Promise<T>),
): Promise<SubmitOutcome<T>> {
  const group = `${target.studentRef}:${target.unitKey}:${target.sittingId}`;
  if (!(await queue.all()).some((e) => e.group === group && e.state !== "dead")) {
    const path = `/v1/learning/students/${encodeURIComponent(target.studentRef)}/units/${encodeURIComponent(target.unitKey)}/checks/${encodeURIComponent(target.sittingId)}:finish`;
    try {
      return { sent: true, result: await send(path) };
    } catch (error) {
      if (!isOffline(error)) throw error;
    }
  }
  const { duplicate } = await queue.enqueueUnitCheckFinish(target);
  return { sent: false, queued: true, duplicate };
}
