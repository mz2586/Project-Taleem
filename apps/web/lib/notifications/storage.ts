// Where an inbox keeps its saved list and its not-yet-sent reads.
//
//   - `replayInboxStorage` (learner): the list in the offline read cache, the reads in the durable
//     replay queue — the same queue unit-check answers use, drained by the offline client when the
//     connection returns, and purged with the learner (sign-out / consent withdrawal / erasure).
//   - `localInboxStorage` (guardian): a small record in `localStorage`, keyed by the guardian, whose
//     reads this inbox flushes itself on the next refresh.
//
// Only kinds and references are stored — never message text.

import type { ReadCache } from "../offline/readCache";
import type { ReplayQueue } from "../offline/replayQueue";
import type { CachedInbox, InboxStorage } from "./inbox";
import type { NotificationList } from "./types";

export const READ_CACHE_ENDPOINT = "notifications";
const READ_MARK = ":read:";

export function replayInboxStorage(studentRef: string, reads: ReadCache, replay: ReplayQueue): InboxStorage {
  return {
    async readCache() {
      const rec = await reads.get<NotificationList>(studentRef, READ_CACHE_ENDPOINT);
      return rec ? { list: rec.body, fetchedAt: rec.fetched_at } : undefined;
    },
    async writeCache(value: CachedInbox) {
      await reads.put(studentRef, READ_CACHE_ENDPOINT, value.list);
    },
    async pendingReads() {
      return (await replay.all())
        .filter((e) => e.kind === "notification.read" && e.studentRef === studentRef && e.state !== "dead")
        .map((e) => e.dedupeKey.slice(e.dedupeKey.lastIndexOf(READ_MARK) + READ_MARK.length));
    },
    async queueRead(id: string) {
      await replay.enqueueNotificationRead({ studentRef, notificationId: id });
    },
    // The replay queue removes an entry itself once the server accepted it.
    async clearRead() {},
  };
}

interface LocalRecord {
  cache?: CachedInbox;
  pending: string[];
}

const MAX_PENDING = 200;

export function localInboxKey(ownerRef: string): string {
  return `taleem.notifications.${ownerRef}`;
}

export function localInboxStorage(storage: Storage | null, ownerRef: string): InboxStorage {
  const key = localInboxKey(ownerRef);
  const load = (): LocalRecord => {
    if (!storage) return { pending: [] };
    try {
      const raw = storage.getItem(key);
      const parsed = raw ? (JSON.parse(raw) as Partial<LocalRecord>) : {};
      return { ...(parsed.cache ? { cache: parsed.cache } : {}), pending: Array.isArray(parsed.pending) ? parsed.pending : [] };
    } catch {
      return { pending: [] };
    }
  };
  const save = (rec: LocalRecord): void => {
    if (!storage) return;
    try {
      storage.setItem(key, JSON.stringify(rec));
    } catch {
      // Storage full or blocked: the inbox still works online, it just forgets between visits.
    }
  };
  return {
    async readCache() {
      return load().cache;
    },
    async writeCache(value: CachedInbox) {
      save({ ...load(), cache: value });
    },
    async pendingReads() {
      return load().pending;
    },
    async queueRead(id: string) {
      const rec = load();
      if (!rec.pending.includes(id)) save({ ...rec, pending: [...rec.pending, id].slice(-MAX_PENDING) });
    },
    async clearRead(id: string) {
      const rec = load();
      save({ ...rec, pending: rec.pending.filter((p) => p !== id) });
    },
  };
}

/** Remove a guardian's saved notifications from this phone (sign-out on a shared device). */
export function clearLocalInbox(storage: Storage | null, ownerRef: string): void {
  try {
    storage?.removeItem(localInboxKey(ownerRef));
  } catch {
    /* nothing to clear */
  }
}
