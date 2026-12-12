// A unit check carried on offline: the kept paper, the next question from it, the replay queue's
// view of a sitting, and the round trip (answers queued offline → replayed once → the server's
// result). The server is a fake here; it alone scores.
import { describe, expect, it } from "vitest";

import { MemoryStore } from "@/lib/offline/kv";
import { ReadCache } from "@/lib/offline/readCache";
import { ReplayQueue, type ReplayEntry } from "@/lib/offline/replayQueue";
import { summarizeSyncStatus } from "@/lib/offline/syncStatus";
import { answerOrQueue, finishOrQueue } from "@/lib/student/offlineUnitCheck";
import { ApiError } from "@/lib/student/types";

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
} from "../offlineCheck";
import type { SittingWire } from "../types";

const PREF = ["en", "ur"];
const REF = "stu-1";
const UNIT = "math.fractions";

function wire(over: Partial<SittingWire> = {}): SittingWire {
  return {
    sitting_id: "sit-1",
    unit_key: UNIT,
    expires_at: 2_000,
    total: 3,
    answered: 0,
    item: { item_ref: "i1", kind: "choose", prompt: { en: "One?" }, options: ["a", "b"] },
    remaining_items: [
      { item_ref: "i1", kind: "choose", prompt: { en: "One?" }, options: ["a", "b"] },
      { item_ref: "i2", kind: "fill", prompt: { en: "Two?" }, options: [] },
      { item_ref: "i3", kind: "choose", prompt: { en: "Three?", ur: "تین؟" }, options: ["x", "y"] },
    ],
    ...over,
  };
}

const offline = () => Promise.reject(new ApiError(0, { code: "OFFLINE" }));

describe("the kept paper", () => {
  it("is taken from the sitting the server returned, and an older server sends none", () => {
    const paper = paperFromSitting(wire(), UNIT);
    expect(paper).toMatchObject({ sittingId: "sit-1", unitKey: UNIT, expiresAt: 2_000, total: 3 });
    expect(paper?.items.map((i) => i.item_ref)).toEqual(["i1", "i2", "i3"]);
    expect(paperFromSitting(wire({ remaining_items: undefined }), UNIT)).toBeNull();
    expect(paperFromSitting(wire({ expires_at: "1970-01-01T00:33:20Z" }), UNIT)?.expiresAt).toBe(2_000);
    expect(paperExpired(paper!, 1_999)).toBe(false);
    expect(paperExpired(paper!, 2_000)).toBe(true);
  });

  it("drops an item once it is answered, and is purged like every cached read", async () => {
    const reads = new ReadCache(new MemoryStore(), () => 1);
    const paper = paperFromSitting(wire(), UNIT)!;
    await keepPaper(reads, REF, withoutItem(paper, "i1"));
    expect((await readPaper(reads, REF, UNIT))?.items.map((i) => i.item_ref)).toEqual(["i2", "i3"]);
    expect(await readPaper(reads, "someone-else", UNIT)).toBeNull();
    await dropPaper(reads, REF, UNIT);
    expect(await readPaper(reads, REF, UNIT)).toBeNull();
    await keepPaper(reads, REF, paper);
    await reads.clearStudent(REF);
    expect(await readPaper(reads, REF, UNIT)).toBeNull();
  });
});

describe("going on offline", () => {
  it("serves the next unanswered question from the paper and counts like the server", () => {
    const paper = paperFromSitting(wire(), UNIT)!;
    const none = queuedCheckState([], "g");
    const first = offlineSittingView(paper, none, PREF);
    expect(first).toMatchObject({ sittingId: "sit-1", total: 3, answered: 0, state: "open" });
    expect(first.item?.item_ref).toBe("i1");
    const later = offlineSittingView(withoutItem(withoutItem(paper, "i1"), "i2"), none, PREF);
    expect(later.answered).toBe(2);
    expect(later.item?.item_ref).toBe("i3");
    expect(offlineSittingView(withoutItem(withoutItem(withoutItem(paper, "i1"), "i2"), "i3"), none, PREF).item).toBeNull();
  });

  it("never shows a question already waiting in the queue", () => {
    const paper = paperFromSitting(wire(), UNIT)!;
    const q = queuedCheckState(
      [{ group: "g", kind: "unit_check.answer", state: "pending", body: { item_ref: "i1" } } as unknown as ReplayEntry],
      "g",
    );
    expect(offlineSittingView(paper, q, PREF).item?.item_ref).toBe("i2");
  });

  it("reads where a sitting stands in the queue, conflicts included", () => {
    const entries = [
      { group: "g", kind: "unit_check.answer", state: "dead", reason: "SITTING_EXPIRED", body: { item_ref: "i1" } },
      { group: "g", kind: "unit_check.answer", state: "failed", body: { item_ref: "i2" } },
      { group: "g", kind: "unit_check.finish", state: "pending", body: null },
      { group: "other", kind: "unit_check.answer", state: "pending", body: { item_ref: "i9" } },
    ] as unknown as ReplayEntry[];
    const q = queuedCheckState(entries, "g");
    expect([...q.answered]).toEqual(["i2"]);
    expect(q).toMatchObject({ waiting: 2, finishQueued: true, conflict: "SITTING_EXPIRED" });
    expect(pendingStage(q, false)).toBe("waiting");
    expect(pendingStage(q, true)).toBe("sending");
    expect(pendingStage(queuedCheckState(entries.slice(0, 1), "g"), true)).toBe("conflict");
    expect(pendingStage(queuedCheckState([], "g"), true)).toBe("settled");
  });
});

describe("offline answers reach the server once, and only the server scores", () => {
  it("queues, replays in order with the finish last, and a second replay is a duplicate", async () => {
    const store = new MemoryStore();
    const queue = new ReplayQueue(store, () => 1_000, () => 0);
    const target = { studentRef: REF, unitKey: UNIT, sittingId: "sit-1" };
    const group = sittingGroup(REF, UNIT, "sit-1");

    // The connection dropped: every answer and the finish wait on the phone.
    for (const itemRef of ["i1", "i2", "i3"]) {
      const out = await answerOrQueue(queue, { ...target, itemRef, answer: { option: 0 } }, offline);
      expect(out).toEqual({ sent: false, queued: true, duplicate: false });
    }
    // Tapping the same question again offline never queues a second answer.
    expect(await answerOrQueue(queue, { ...target, itemRef: "i1", answer: { option: 1 } }, offline)).toEqual({ sent: false, queued: true, duplicate: true });
    expect(await finishOrQueue(queue, target, offline)).toEqual({ sent: false, queued: true, duplicate: false });
    const q = queuedCheckState(await queue.all(), group);
    expect(q).toMatchObject({ waiting: 4, finishQueued: true, conflict: null });
    // The badge counts them as saved on this phone.
    expect(summarizeSyncStatus({ queue: [], acks: [], replay: await queue.all(), studentRef: REF })).toMatchObject({ waiting: 4, savedOnDevice: 4 });

    // Back online: a fake server that keeps the first answer per item and scores at finish.
    const kept = new Map<string, unknown>();
    const sent: string[] = [];
    let finished = 0;
    const server = async (entry: ReplayEntry) => {
      sent.push(entry.kind === "unit_check.finish" ? "finish" : String(entry.body?.["item_ref"]));
      if (entry.kind === "unit_check.finish") {
        finished++;
        return { score_percent: 100 };
      }
      const ref = String(entry.body?.["item_ref"]);
      const duplicate = kept.has(ref);
      if (!duplicate) kept.set(ref, entry.body?.["option"]);
      return { duplicate };
    };
    const summary = await queue.drain(server, { owner: REF, force: true });
    expect(sent).toEqual(["i1", "i2", "i3", "finish"]);
    expect(summary).toMatchObject({ applied: 4, remaining: 0, conflict: 0 });
    expect(kept.get("i1")).toBe(0); // the first answer, never the repeat
    expect(finished).toBe(1);
    expect(await queue.all()).toEqual([]);
    expect(pendingStage(queuedCheckState(await queue.all(), group), true)).toBe("settled");

    // A lost response replays an answer the server already holds: it changes nothing.
    await queue.enqueueUnitCheckAnswer({ ...target, itemRef: "i1", answer: { option: 1 } });
    expect((await queue.drain(server, { owner: REF, force: true })).duplicate).toBe(1);
    expect(kept.get("i1")).toBe(0);
  });

  it("keeps an answer the server refused (the check ran out) with its code", async () => {
    const queue = new ReplayQueue(new MemoryStore(), () => 1_000, () => 0);
    const target = { studentRef: REF, unitKey: UNIT, sittingId: "sit-1" };
    await answerOrQueue(queue, { ...target, itemRef: "i1", answer: { option: 0 } }, offline);
    const expired = () => Promise.reject(new ApiError(410, { code: "SITTING_EXPIRED" }));
    await queue.drain(expired, { owner: REF, force: true });
    const q = queuedCheckState(await queue.all(), sittingGroup(REF, UNIT, "sit-1"));
    expect(q).toMatchObject({ waiting: 0, conflict: "SITTING_EXPIRED" });
    expect(pendingStage(q, true)).toBe("conflict");
  });

  it("sends nothing for a learner who is not signed in", async () => {
    const queue = new ReplayQueue(new MemoryStore(), () => 1_000, () => 0);
    await answerOrQueue(queue, { studentRef: REF, unitKey: UNIT, sittingId: "s", itemRef: "i1", answer: { option: 0 } }, offline);
    let calls = 0;
    await queue.drain(async () => ++calls, { owner: "sibling", force: true });
    await queue.drain(async () => ++calls, { owner: null, force: true });
    expect(calls).toBe(0);
  });
});
