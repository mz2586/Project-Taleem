// Recovery after interrupted connectivity: run a drain, and when it could not finish because the
// network (or the server) failed, try again later with exponential backoff + full jitter — without
// waiting for an `online` event that may never come (captive portals, flaky mobile data report
// "online" the whole time). An explicit kick (the `online` event, the tab becoming visible, a
// Background Sync wake-up) resets the backoff and runs at once. One timer at most; re-entrant
// kicks while a run is in flight coalesce into one follow-up run.

import { backoffMs } from "./syncClient";

export const MIN_DELAY_MS = 500;

export interface RetrySchedulerDeps {
  /** One drain pass. Resolve true when work is left that a later retry may finish. */
  run: () => Promise<boolean>;
  baseMs?: number;
  capMs?: number;
  rand?: () => number;
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (handle: unknown) => void;
}

export class RetryScheduler {
  private attempt = 0;
  private timer: unknown = null;
  private running: Promise<void> | null = null;
  private again = false;
  private stopped = false;
  /** The delay chosen for the pending retry (ms), or null when none is scheduled. */
  scheduledDelay: number | null = null;

  constructor(private readonly deps: RetrySchedulerDeps) {}

  /** Run now (resetting the backoff). Resolves when this run — and any coalesced one — ends. */
  kick(): Promise<void> {
    this.stopped = false;
    this.attempt = 0;
    this.cancelTimer();
    return this.runOnce();
  }

  stop(): void {
    this.stopped = true;
    this.cancelTimer();
  }

  get attempts(): number {
    return this.attempt;
  }

  private cancelTimer(): void {
    if (this.timer !== null) (this.deps.clearTimer ?? ((h) => clearTimeout(h as ReturnType<typeof setTimeout>)))(this.timer);
    this.timer = null;
    this.scheduledDelay = null;
  }

  private runOnce(): Promise<void> {
    if (this.running) {
      this.again = true;
      return this.running;
    }
    this.running = (async () => {
      try {
        for (;;) {
          this.again = false;
          let retry = false;
          try {
            retry = await this.deps.run();
          } catch {
            retry = true; // an unexpected failure is treated like a transient one
          }
          if (this.again) continue;
          if (retry) this.schedule();
          else this.attempt = 0;
          break;
        }
      } finally {
        this.running = null;
      }
    })();
    return this.running;
  }

  private schedule(): void {
    if (this.stopped) return;
    this.cancelTimer();
    // Full jitter can draw ~0; a floor keeps a dead network from being hammered in a tight loop.
    const delay = Math.max(MIN_DELAY_MS, backoffMs(this.attempt, this.deps.baseMs ?? 2_000, this.deps.capMs ?? 5 * 60_000, this.deps.rand));
    this.attempt++;
    this.scheduledDelay = delay;
    const set = this.deps.setTimer ?? ((fn: () => void, ms: number) => setTimeout(fn, ms));
    this.timer = set(() => {
      this.timer = null;
      this.scheduledDelay = null;
      void this.runOnce();
    }, delay);
  }
}
