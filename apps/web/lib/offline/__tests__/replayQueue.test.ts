// Unit-check replay queue: durability across restarts, dedupe (first answer wins), finish ordering,
// deterministic conflict rules, backoff, holds and purge. Plus the retry scheduler and the
// live-feature (needs connection) rules.
import "fake-indexeddb/auto";

import { describe, expect, it } from "vitest";

import { IdbStore, MemoryStore, STORES } from "../kv";
import { FEATURES, featureEnabled, featureState, isCloudOnly, offlineMatrix } from "../liveFeatures";
import { ReplayQueue } from "../replayQueue";
import type { ReplayEntry } from "../replayQueue";
import { MIN_DELAY_MS, RetryScheduler } from "../retry";

const REF = { studentRef: "stu-1", unitKey: "G4-math-u1", sittingId: "sit-1" };

function httpError(status: number, code = "X"): Error {
  return Object.assign(new Error(code), { status, problem: { code } });
}

describe("replay queue", () => {
  it("survives a restart: a new queue over the same IndexedDB sees the entries in order", async () => {
    const store = new IdbStore(indexedDB);
    for (const s of Object.values(STORES)) await store.clear(s);
    const q1 = new ReplayQueue(store, () => 1_000);
    await q1.enqueueUnitCheckAnswer({ ...REF, itemRef: "i1", answer: { option: 0 } });
    await q1.enqueueUnitCheckAnswer({ ...REF, itemRef: "i2", answer: { option: 1 } });
    await q1.enqueueUnitCheckFinish(REF);

    const q2 = new ReplayQueue(new IdbStore(indexedDB), () => 2_000);
    const all = await q2.all();
    expect(all.map((e) => e.kind)).toEqual(["unit_check.answer", "unit_check.answer", "unit_check.finish"]);
    expect(all[0]!.body).toMatchObject({ item_ref: "i1", option: 0 });
    expect(all[0]!.path).toBe("/v1/learning/students/stu-1/units/G4-math-u1/checks/sit-1:answer");
    const sent: string[] = [];
    const s = await q2.drain(async (e) => void sent.push(e.dedupeKey), { owner: "stu-1" });
    expect(s).toMatchObject({ sent: 3, applied: 3, remaining: 0, blocked: null });
    expect(await q2.all()).toEqual([]);
  });

  it("dedupes on the device: first answer per item wins, one finish per sitting", async () => {
    const q = new ReplayQueue(new MemoryStore());
    const first = await q.enqueueUnitCheckAnswer({ ...REF, itemRef: "i1", answer: { option: 0 } });
    const second = await q.enqueueUnitCheckAnswer({ ...REF, itemRef: "i1", answer: { option: 1 } });
    expect(first.duplicate).toBe(false);
    expect(second.duplicate).toBe(true);
    expect(second.entry.id).toBe(first.entry.id);
    expect((await q.enqueueUnitCheckFinish(REF)).duplicate).toBe(false);
    expect((await q.enqueueUnitCheckFinish(REF)).duplicate).toBe(true);
    const entries = await q.all();
    expect(entries).toHaveLength(2);
    expect(entries[0]!.body).toMatchObject({ option: 0 });
  });

  it("treats a server duplicate (the answer already arrived) as settled", async () => {
    const q = new ReplayQueue(new MemoryStore());
    await q.enqueueUnitCheckAnswer({ ...REF, itemRef: "i1", answer: { option: 0 } });
    const s = await q.drain(async () => ({ duplicate: true }), { owner: "stu-1" });
    expect(s).toMatchObject({ duplicate: 1, applied: 0, remaining: 0 });
  });

  it("dead-letters conflicts with the server's code and keeps going (deterministic)", async () => {
    const q = new ReplayQueue(new MemoryStore());
    await q.enqueueUnitCheckAnswer({ ...REF, itemRef: "i1", answer: { option: 0 } });
    await q.enqueueUnitCheckAnswer({ ...REF, itemRef: "i2", answer: { option: 1 } });
    await q.enqueueUnitCheckAnswer({ ...REF, sittingId: "sit-2", itemRef: "i1", answer: { option: 2 } });
    const replies: Record<string, () => unknown> = {
      i1: () => {
        throw httpError(409, "SITTING_EXPIRED");
      },
      i2: () => {
        throw httpError(404, "ITEM_NOT_IN_SITTING");
      },
    };
    const s = await q.drain(
      async (e: ReplayEntry) => (e.group.endsWith("sit-1") ? replies[String(e.body?.item_ref)]!() : { ok: true }),
      { owner: "stu-1" },
    );
    expect(s).toMatchObject({ conflict: 2, applied: 1, remaining: 0, blocked: null });
    const dead = await q.deadLetters();
    expect(dead.map((d) => d.reason).sort()).toEqual(["ITEM_NOT_IN_SITTING", "SITTING_EXPIRED"]);
    // A dead entry never blocks a fresh answer for that item.
    expect((await q.enqueueUnitCheckAnswer({ ...REF, itemRef: "i1", answer: { option: 3 } })).duplicate).toBe(false);
  });

  it("sends finish only after the sitting's answers settle", async () => {
    const q = new ReplayQueue(new MemoryStore(), () => 0, () => 0.5);
    await q.enqueueUnitCheckFinish(REF); // queued first, still must wait
    await q.enqueueUnitCheckAnswer({ ...REF, itemRef: "i1", answer: { option: 0 } });
    const order: string[] = [];
    let offline = true;
    const send = async (e: ReplayEntry) => {
      if (e.kind === "unit_check.answer" && offline) throw httpError(0);
      order.push(e.kind);
    };
    const first = await q.drain(send, { owner: "stu-1" });
    expect(first.blocked).toBe("offline");
    expect(order).toEqual([]); // the finish did not jump ahead of its answer
    offline = false;
    await q.drain(send, { owner: "stu-1", force: true });
    expect(order).toEqual(["unit_check.answer", "unit_check.finish"]);
  });

  it("backs off exponentially on network / server failures and never dead-letters them", async () => {
    let now = 10_000;
    const q = new ReplayQueue(new MemoryStore(), () => now, () => 0.999);
    await q.enqueueUnitCheckAnswer({ ...REF, itemRef: "i1", answer: { option: 0 } });
    const failing = async () => {
      throw httpError(503);
    };
    const waits: number[] = [];
    for (let i = 0; i < 4; i++) {
      const s = await q.drain(failing, { owner: "stu-1", force: true });
      expect(s.blocked).toBe("server");
      waits.push(s.nextAttemptAt! - now);
    }
    expect(waits[1]!).toBeGreaterThan(waits[0]!);
    expect(waits[2]!).toBeGreaterThan(waits[1]!);
    expect(await q.deadLetters()).toEqual([]);
    // Not due yet: a non-forced drain does not send.
    let calls = 0;
    const s = await q.drain(async () => void calls++, { owner: "stu-1" });
    expect(calls).toBe(0);
    expect(s.remaining).toBe(1);
    now += 10 * 60_000;
    await q.drain(async () => void calls++, { owner: "stu-1" });
    expect(calls).toBe(1);
  });

  it("stops on 401 untouched, holds on 403, sends nothing without a learner, only sends the owner's", async () => {
    const q = new ReplayQueue(new MemoryStore());
    await q.enqueueUnitCheckAnswer({ ...REF, itemRef: "i1", answer: { option: 0 } });
    await q.enqueueUnitCheckAnswer({ ...REF, studentRef: "stu-2", itemRef: "i1", answer: { option: 0 } });
    expect((await q.drain(async () => ({}), { owner: null })).blocked).toBe("auth");
    expect(await q.pendingCount()).toBe(2);

    const s401 = await q.drain(async () => {
      throw httpError(401);
    }, { owner: "stu-1" });
    expect(s401.blocked).toBe("auth");
    expect((await q.all()).find((e) => e.studentRef === "stu-1")?.state).toBe("pending");

    const s403 = await q.drain(async () => {
      throw httpError(403, "CONSENT_WITHDRAWN");
    }, { owner: "stu-1" });
    expect(s403.held).toBe(1);
    expect(await q.pendingCount("stu-1")).toBe(0);
    expect(await q.pendingCount("stu-2")).toBe(1);
    expect(await q.releaseHeld("stu-1")).toBe(1);
    expect(await q.pendingCount("stu-1")).toBe(1);

    expect(await q.removeLearner("stu-1")).toBe(1);
    expect((await q.all()).map((e) => e.studentRef)).toEqual(["stu-2"]);
  });
});

describe("retry scheduler (recovery after interrupted connectivity)", () => {
  function fakeTimers() {
    const timers: Array<{ fn: () => void; ms: number }> = [];
    return {
      timers,
      setTimer: (fn: () => void, ms: number) => {
        timers.push({ fn, ms });
        return timers.length;
      },
      clearTimer: () => undefined,
    };
  }

  it("retries with growing delays while the drain reports work left, then stops", async () => {
    const t = fakeTimers();
    let left = 3;
    const s = new RetryScheduler({ run: async () => --left > 0, rand: () => 0.999, ...t });
    await s.kick();
    expect(t.timers).toHaveLength(1);
    t.timers[0]!.fn();
    await Promise.resolve();
    await new Promise((r) => setTimeout(r, 0));
    expect(t.timers).toHaveLength(2);
    expect(t.timers[1]!.ms).toBeGreaterThan(t.timers[0]!.ms);
    t.timers[1]!.fn();
    await new Promise((r) => setTimeout(r, 0));
    expect(t.timers).toHaveLength(2); // finished: nothing more scheduled
    expect(s.attempts).toBe(0);
  });

  it("never schedules faster than the floor, and a kick resets the backoff", async () => {
    const t = fakeTimers();
    const s = new RetryScheduler({ run: async () => true, rand: () => 0, ...t });
    await s.kick();
    expect(t.timers[0]!.ms).toBeGreaterThanOrEqual(MIN_DELAY_MS);
    await s.kick();
    await s.kick();
    expect(s.attempts).toBe(1);
    s.stop();
    expect(s.scheduledDelay).toBeNull();
  });

  it("coalesces kicks that arrive during a run into one follow-up run", async () => {
    let runs = 0;
    let release: () => void = () => undefined;
    const s = new RetryScheduler({
      run: () =>
        new Promise<boolean>((resolve) => {
          runs++;
          release = () => resolve(false);
        }),
      ...fakeTimers(),
    });
    const a = s.kick();
    void s.kick();
    void s.kick();
    release();
    await new Promise((r) => setTimeout(r, 0));
    release();
    await a;
    expect(runs).toBe(2);
  });
});

describe("live features: what works offline, and what needs a connection", () => {
  it("the generative tier is cloud-only and needs a connection offline", () => {
    for (const [feature, spec] of Object.entries(FEATURES)) {
      const f = feature as keyof typeof FEATURES;
      expect(isCloudOnly(f)).toBe(spec.tier === "generative");
      if (spec.tier === "generative") {
        expect(featureState(f, false)).toBe("needs_connection");
        expect(featureEnabled(f, false)).toBe(false);
      } else {
        expect(featureState(f, false)).not.toBe("needs_connection");
      }
      expect(featureState(f, true)).toBe("available");
    }
  });

  it("deterministic teaching works offline; server work is saved for later", () => {
    expect(featureState("lesson_explanation", false)).toBe("available");
    expect(featureState("hints", false)).toBe("available");
    expect(featureState("unit_check_answer", false)).toBe("saved_for_later");
    expect(featureState("adaptive_plan", false)).toBe("cached");
    expect(offlineMatrix(false).filter((r) => r.state === "needs_connection").map((r) => r.feature)).toEqual([
      "explain_another_way",
      "ask_teacher",
      "tutoring_turn",
    ]);
  });
});
