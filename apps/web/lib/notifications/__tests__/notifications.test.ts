// In-app notifications on the device: wording keys and pictures per kind and audience (a child's
// copy never says pass / fail), where a tap goes, the offline-tolerant inbox (cached list, reads
// queued while offline and flushed / replayed later, a 404 dropped), and both storages.
import { describe, expect, it } from "vitest";

import { CATALOGS } from "../../i18n/messages";
import { createTranslator } from "../../i18n/translate";
import { MemoryStore } from "../../offline/kv";
import { ReadCache } from "../../offline/readCache";
import { ReplayQueue } from "../../offline/replayQueue";
import { NotificationInbox } from "../inbox";
import { badgeCount, hrefFor, iconFor, messageKey, withPendingReads } from "../model";
import { clearLocalInbox, localInboxKey, localInboxStorage, replayInboxStorage } from "../storage";
import type { AppNotification, NotificationList } from "../types";
import { NOTIFICATION_KINDS } from "../types";

function note(id: string, kind = "homework_assigned", extra: Partial<AppNotification> = {}): AppNotification {
  return { id, kind, created_at: 1, read: false, params: {}, ...extra };
}

function list(...notes: AppNotification[]): NotificationList {
  return { notifications: notes, unread: notes.filter((n) => !n.read).length };
}

function httpError(status: number): Error {
  return Object.assign(new Error(`HTTP ${status}`), { status });
}

class MemoryStorage {
  private readonly m = new Map<string, string>();
  get length() {
    return this.m.size;
  }
  key(i: number) {
    return [...this.m.keys()][i] ?? null;
  }
  getItem(k: string) {
    return this.m.get(k) ?? null;
  }
  setItem(k: string, v: string) {
    this.m.set(k, v);
  }
  removeItem(k: string) {
    this.m.delete(k);
  }
  clear() {
    this.m.clear();
  }
}

describe("wording and pictures", () => {
  const en = createTranslator("en");
  const ur = createTranslator("ur");

  it("has words in both languages and a picture for every kind and audience", () => {
    for (const kind of [...NOTIFICATION_KINDS, "something_newer"]) {
      for (const audience of ["learner", "guardian"] as const) {
        const key = messageKey(kind, audience);
        expect(en(key, { child: "Zara" })).not.toBe(key);
        expect(ur(key, { child: "زارا" })).not.toBe(key);
      }
      expect(iconFor(kind)).not.toBe("");
    }
    expect(Object.keys(CATALOGS.ur.notifications.learner)).toEqual(Object.keys(CATALOGS.en.notifications.learner));
  });

  it("never tells a child they failed, and names the child for a guardian", () => {
    for (const text of Object.values(CATALOGS.en.notifications.learner)) {
      expect(text.toLowerCase()).not.toMatch(/fail|score|wrong|%/);
    }
    expect(en(messageKey("report_card_issued", "guardian"), { child: "Zara" })).toBe("Zara's report card is ready.");
    expect(en(messageKey("grade_promoted", "guardian"), { child: "Zara" })).toContain("in Taleem");
  });

  it("sends a tap to one place, scoped to the right child for a guardian", () => {
    expect(hrefFor(note("a"), "learner")).toBe("/student/homework");
    expect(hrefFor(note("a", "report_card_issued"), "learner")).toBe("/student/report-cards");
    expect(hrefFor(note("a", "report_card_issued", { student_ref: "stu 1" }), "guardian")).toBe(
      "/guardian/children/stu%201/report-cards",
    );
    expect(hrefFor(note("a", "exam_done", { student_ref: "s" }), "guardian")).toBe("/guardian/children/s");
    expect(hrefFor(note("a", "exam_done"), "guardian")).toBeNull();
    expect(hrefFor(note("a", "unknown_kind"), "learner")).toBeNull();
  });

  it("keeps the badge short", () => {
    expect(badgeCount(0)).toBeNull();
    expect(badgeCount(3)).toBe("3");
    expect(badgeCount(12)).toBe("9+");
  });

  it("shows reads made on this phone as read", () => {
    const shown = withPendingReads(list(note("a"), note("b"), note("c", "exam_done", { read: true })), new Set(["a", "c"]));
    expect(shown.notifications.map((n) => n.read)).toEqual([true, false, true]);
    expect(shown.unread).toBe(1);
  });
});

describe("guardian inbox (local storage)", () => {
  function setup(fetchList: () => Promise<NotificationList>, sendRead: (id: string) => Promise<unknown>) {
    const storage = new MemoryStorage() as unknown as Storage;
    const inbox = new NotificationInbox({
      fetchList,
      sendRead,
      storage: localInboxStorage(storage, "gdn-1"),
      now: () => 5_000,
      flush: "inbox",
    });
    return { storage, inbox };
  }

  it("caches the server list and shows it offline", async () => {
    let online = true;
    const { inbox } = setup(
      async () => {
        if (!online) throw httpError(0);
        return list(note("a"), note("b"));
      },
      async () => undefined,
    );
    expect((await inbox.cached()).fetchedAt).toBeNull();
    const fresh = await inbox.refresh();
    expect(fresh).toMatchObject({ fetchedAt: 5_000, offline: false });
    online = false;
    const saved = await inbox.refresh();
    expect(saved.offline).toBe(true);
    expect(saved.list.notifications.map((n) => n.id)).toEqual(["a", "b"]);
  });

  it("queues a read made offline and sends it on the next refresh", async () => {
    let online = true;
    const sent: string[] = [];
    const { inbox, storage } = setup(
      async () => list(note("a", "homework_assigned", { read: sent.includes("a") }), note("b")),
      async (id) => {
        if (!online) throw httpError(0);
        sent.push(id);
      },
    );
    await inbox.refresh();
    online = false;
    const { state, queued } = await inbox.markRead("a");
    expect(queued).toBe(true);
    expect(state.list.unread).toBe(1);
    expect(state.list.notifications[0]!.read).toBe(true);
    expect(JSON.parse(storage.getItem(localInboxKey("gdn-1"))!).pending).toEqual(["a"]);
    // Queued once only.
    await inbox.markRead("a");
    expect(JSON.parse(storage.getItem(localInboxKey("gdn-1"))!).pending).toEqual(["a"]);

    online = true;
    const after = await inbox.refresh();
    expect(sent).toEqual(["a"]);
    expect(after.list.notifications[0]!.read).toBe(true);
    expect(JSON.parse(storage.getItem(localInboxKey("gdn-1"))!).pending).toEqual([]);
  });

  it("drops a read for a notification the server no longer has; rethrows a refusal", async () => {
    const { inbox, storage } = setup(async () => list(note("a")), async () => {
      throw httpError(404);
    });
    await inbox.refresh();
    const { queued } = await inbox.markRead("a");
    expect(queued).toBe(false);
    expect(JSON.parse(storage.getItem(localInboxKey("gdn-1"))!).pending).toEqual([]);
    const refused = setup(async () => list(note("a")), async () => {
      throw httpError(403);
    });
    await expect(refused.inbox.markRead("a")).rejects.toMatchObject({ status: 403 });
  });

  it("forgets the guardian's saved messages on sign-out", async () => {
    const { inbox, storage } = setup(async () => list(note("a")), async () => undefined);
    await inbox.refresh();
    expect(storage.getItem(localInboxKey("gdn-1"))).not.toBeNull();
    clearLocalInbox(storage, "gdn-1");
    expect(storage.getItem(localInboxKey("gdn-1"))).toBeNull();
  });
});

describe("learner inbox (offline read cache + replay queue)", () => {
  it("queues an offline read in the durable replay queue, which replays it to the read route", async () => {
    const store = new MemoryStore();
    const replay = new ReplayQueue(store, () => 1_000);
    const reads = new ReadCache(store, () => 2_000);
    let online = true;
    const inbox = new NotificationInbox({
      fetchList: async () => {
        if (!online) throw httpError(0);
        return list(note("ntf_a"), note("ntf_b"));
      },
      sendRead: async () => {
        if (!online) throw httpError(0);
      },
      storage: replayInboxStorage("stu-1", reads, replay),
      flush: "external",
    });
    await inbox.refresh();
    online = false;
    const { queued } = await inbox.markRead("ntf_a");
    expect(queued).toBe(true);
    await inbox.markRead("ntf_a"); // once per notification
    const entries = await replay.all();
    expect(entries).toHaveLength(1);
    expect(entries[0]).toMatchObject({
      kind: "notification.read",
      studentRef: "stu-1",
      path: "/v1/notifications/learners/stu-1/items/ntf_a:read",
      body: null,
    });
    // Offline: the saved list already shows it read.
    const saved = await inbox.refresh();
    expect(saved.offline).toBe(true);
    expect(saved.list.notifications.find((n) => n.id === "ntf_a")!.read).toBe(true);
    expect(saved.list.unread).toBe(1);

    // Back online: the offline client's drain sends it (only for the signed-in learner).
    const sent: string[] = [];
    expect((await replay.drain(async (e) => void sent.push(e.path), { owner: "someone-else" })).sent).toBe(0);
    const summary = await replay.drain(async (e) => void sent.push(e.path), { owner: "stu-1" });
    expect(summary).toMatchObject({ sent: 1, applied: 1, remaining: 0 });
    expect(sent).toEqual(["/v1/notifications/learners/stu-1/items/ntf_a:read"]);
    // Removed with the learner (sign-out / withdrawal / erasure purge).
    await replay.enqueueNotificationRead({ studentRef: "stu-1", notificationId: "ntf_b" });
    expect(await replay.removeLearner("stu-1")).toBe(1);
  });

  it("a replayed read for a vanished notification is a conflict, never retried forever", async () => {
    const replay = new ReplayQueue(new MemoryStore(), () => 1_000);
    await replay.enqueueNotificationRead({ studentRef: "stu-1", notificationId: "ntf_gone" });
    const summary = await replay.drain(
      async () => {
        throw Object.assign(new Error("gone"), { status: 404, problem: { code: "NOT_FOUND" } });
      },
      { owner: "stu-1" },
    );
    expect(summary).toMatchObject({ conflict: 1, remaining: 0 });
  });
});
