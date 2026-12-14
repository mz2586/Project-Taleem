// Offline-tolerant notification inbox: a cached list, and "mark read" that never needs a network.
//
//   - `cached()` answers at once from this phone (the last list the server gave), so the bell shows
//     something on a bad connection;
//   - `refresh()` asks the server; on no network it falls back to the cache (`offline: true`);
//   - `markRead()` updates the cached list straight away. Online, the read is sent now; offline it
//     is queued (the learner's queue is the durable replay queue the offline client already drains;
//     the guardian's is a small list on this phone, flushed on the next refresh). Reads are
//     idempotent on the server, so a replay can never do harm. A 404 (the notification is gone,
//     e.g. after an erasure) just drops it.
//
// Nothing here holds message text: a notification is a kind and references.

import { markLocallyRead, withPendingReads } from "./model";
import type { NotificationList } from "./types";

export interface CachedInbox {
  list: NotificationList;
  fetchedAt: number;
}

export interface InboxStorage {
  readCache(): Promise<CachedInbox | undefined>;
  writeCache(value: CachedInbox): Promise<void>;
  /** Ids marked read on this phone and not yet confirmed by the server. */
  pendingReads(): Promise<string[]>;
  queueRead(id: string): Promise<void>;
  /** Forget a pending read (sent, or the notification is gone). */
  clearRead(id: string): Promise<void>;
}

export interface InboxState {
  list: NotificationList;
  /** When the shown list came from the server (null: never, on this phone). */
  fetchedAt: number | null;
  /** True when the server could not be reached and the list is the saved one. */
  offline: boolean;
}

export interface InboxDeps {
  fetchList: () => Promise<NotificationList>;
  sendRead: (id: string) => Promise<unknown>;
  storage: InboxStorage;
  now?: () => number;
  /**
   * Who sends queued reads. "inbox": this inbox flushes them on `refresh()` (guardian).
   * "external": another drain sends them (the learner's offline replay queue).
   */
  flush?: "inbox" | "external";
}

const EMPTY: NotificationList = { notifications: [], unread: 0 };

function statusOf(error: unknown): number | undefined {
  const status = (error as { status?: unknown } | null)?.status;
  return typeof status === "number" ? status : undefined;
}

export function isOfflineError(error: unknown): boolean {
  return statusOf(error) === 0;
}

export class NotificationInbox {
  private readonly now: () => number;

  constructor(private readonly deps: InboxDeps) {
    this.now = deps.now ?? Date.now;
  }

  private async pending(): Promise<Set<string>> {
    return new Set(await this.deps.storage.pendingReads());
  }

  async cached(): Promise<InboxState> {
    const saved = await this.deps.storage.readCache();
    if (!saved) return { list: EMPTY, fetchedAt: null, offline: false };
    return { list: withPendingReads(saved.list, await this.pending()), fetchedAt: saved.fetchedAt, offline: false };
  }

  /** Send reads queued on this phone (guardian inbox only). Stops quietly when offline. */
  async flushReads(): Promise<number> {
    if ((this.deps.flush ?? "inbox") !== "inbox") return 0;
    let sent = 0;
    for (const id of await this.deps.storage.pendingReads()) {
      try {
        await this.deps.sendRead(id);
      } catch (error) {
        const status = statusOf(error);
        if (status === 404) {
          await this.deps.storage.clearRead(id);
          continue;
        }
        // Offline, server trouble, or not signed in: keep it for next time.
        return sent;
      }
      await this.deps.storage.clearRead(id);
      sent++;
    }
    return sent;
  }

  async refresh(): Promise<InboxState> {
    await this.flushReads();
    let list: NotificationList;
    try {
      list = await this.deps.fetchList();
    } catch (error) {
      if (!isOfflineError(error)) throw error;
      return { ...(await this.cached()), offline: true };
    }
    const fetchedAt = this.now();
    await this.deps.storage.writeCache({ list, fetchedAt });
    return { list: withPendingReads(list, await this.pending()), fetchedAt, offline: false };
  }

  /** Mark one read. Returns `queued: true` when it will be sent once the phone is online. */
  async markRead(id: string): Promise<{ state: InboxState; queued: boolean }> {
    const saved = await this.deps.storage.readCache();
    if (saved) await this.deps.storage.writeCache({ ...saved, list: markLocallyRead(saved.list, id) });
    let queued = false;
    try {
      await this.deps.sendRead(id);
    } catch (error) {
      if (isOfflineError(error) || (statusOf(error) ?? 0) >= 500) {
        await this.deps.storage.queueRead(id);
        queued = true;
      } else if (statusOf(error) !== 404) {
        throw error;
      }
    }
    const state = await this.cached();
    return { state: { ...state, offline: queued }, queued };
  }
}
