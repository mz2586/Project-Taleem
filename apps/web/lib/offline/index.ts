// Offline-lite public surface (Phase 6.2A). Composes the local stores over IndexedDB and exposes a
// single `OfflineClient`. Browser-only side effects are guarded so this is import-safe under SSR.

import { watchConnectivity } from "./connectivity";
import type { ConnectivityListener } from "./connectivity";
import { CheckpointStore } from "./checkpoint";
import { SyncDiagnosticsStore } from "./diagnostics";
import { createStore } from "./kv";
import type { KVStore } from "./kv";
import {
  browserEstimate,
  DownloadManager,
  requestPersistentStorage,
} from "./packages";
import { ProgressStore } from "./progress";
import { PurgeService } from "./purge";
import { ReadCache } from "./readCache";
import { registerBackgroundSync, startAutoDrain } from "./backgroundSync";
import { reconcileAndResume } from "./reconcile";
import { configuredSigningKeys, keyPinningDiagnostic, trustedKeyResolver } from "./keys";
import type { KeyPinningDiagnostic } from "./keys";
import { detectSignatureVerifier } from "./signature";
import type { DownloadEvents } from "./packages";
import { SyncClient } from "./syncClient";
import { SyncQueue } from "./syncQueue";
import { AckLedger } from "./syncStatus";
import { HomeworkResultLedger } from "./homeworkResults";
import type { PurgeResult } from "./purge";
import { CurriculumPackageManager } from "./curriculumPackages";
import type { CurriculumApi } from "./curriculumPackages";
import { ReplayQueue } from "./replayQueue";
import type { ReplaySender, ReplaySummary } from "./replayQueue";
import { RetryScheduler } from "./retry";
import type {
  BatchResult,
  DrainSummary,
  ItemResult,
  OfflinePackage,
  QueuedDelta,
  SigningKey,
  StorageEstimate,
  SyncBlock,
  SyncDelta,
} from "./types";

export * from "./types";
export * from "./curriculumTypes";
export {
  CurriculumPackageManager,
  curriculumContentHash,
  DownloadAbortedError,
  packageBytes,
  packageKeyId,
  wantedEntries,
} from "./curriculumPackages";
export type { CurriculumApi, InstallPlan, InstallProgress, LessonInstaller } from "./curriculumPackages";
export { ReplayQueue } from "./replayQueue";
export type { ReplayEntry, ReplaySender, ReplaySummary } from "./replayQueue";
export { RetryScheduler } from "./retry";
export { FEATURES, featureEnabled, featureState, featureTier, isCloudOnly, offlineMatrix } from "./liveFeatures";
export type { FeatureState, FeatureTier, LiveFeature } from "./liveFeatures";
export { STORES } from "./kv";
export { SHELL_CACHE, APP_SHELL_VERSION, packageIsStale, isPackageCurrent } from "./cacheVersion";
export { fitsInQuota, QuotaExceededError, IntegrityError, SignatureError, DownloadManager } from "./packages";
export {
  configuredSigningKeys,
  keyPinningDiagnostic,
  mergeSigningKeys,
  trustedKeyResolver,
} from "./keys";
export type { KeyMerge, KeyPinningDiagnostic } from "./keys";
export { watchConnectivity, currentlyOnline, makeProbe } from "./connectivity";
export { SyncQueue, homeworkEntityKey, ownerOf } from "./syncQueue";
export { HomeworkResultLedger, HOMEWORK_RESULTS_LIMIT, withoutText } from "./homeworkResults";
export type { HomeworkResultRecord } from "./homeworkResults";
export { SyncClient, backoffMs, classifyFailure, LEARNER_LEVEL_REFUSALS } from "./syncClient";
export {
  AckLedger,
  ackedItemStatus,
  isDurableAck,
  itemStatus,
  queuedItemStatus,
  summarizeSyncStatus,
} from "./syncStatus";
export type { ItemBlock, ItemStatus, ItemSyncState, SyncStatusSummary } from "./syncStatus";
export { SyncDiagnosticsStore } from "./diagnostics";
export { registerBackgroundSync, startAutoDrain, SYNC_TAG } from "./backgroundSync";
export { reconcileAndResume } from "./reconcile";
export { PurgeService } from "./purge";
export { detectSignatureVerifier, pinnedKeyResolver, importPublicKey, verifyManifestSignature } from "./signature";
export type { KeyResolver, NobleEd25519Key, SignatureVerifier, VerifyKey } from "./signature";
export { FaultyStore, faultyPostBatch } from "./chaos";
export { uuid7 } from "./ids";

export interface OfflineSync {
  queue: SyncQueue;
  client: SyncClient;
  diagnostics: SyncDiagnosticsStore;
  acks: AckLedger;
  /** What the server said about each homework answer sent through sync (no child text). */
  homework: HomeworkResultLedger;
  /** Remove one learner's queued homework answers and their results (sign-out / withdrawal). */
  forgetHomework: (studentRef: string) => Promise<void>;
  drain: () => Promise<DrainSummary>;
  reconcile: (studentRef: string) => Promise<{ enqueued: number; drain: DrainSummary }>;
  startAutoDrain: () => () => void;
  registerBackgroundSync: () => Promise<boolean>;
  /** Unit-check answers (and finishes) given offline, replayed against the online routes. */
  replay: ReplayQueue;
  /** Send due replay entries for the signed-in learner (`force` ignores backoff). */
  drainReplay: (force?: boolean) => Promise<ReplaySummary>;
  /** Drains both queues; retries with backoff + jitter while the network is failing. */
  scheduler: RetryScheduler;
}

export interface OfflineClient {
  downloads: DownloadManager;
  /** Whole (pack, grade, subject, locale) packages: download / update / evict. */
  curriculum: CurriculumPackageManager;
  progress: ProgressStore;
  checkpoints: CheckpointStore;
  reads: ReadCache;
  sync: OfflineSync;
  purge: PurgeService;
  purgeStudent: (studentRef: string) => Promise<PurgeResult>;
  requestPersistentStorage: () => Promise<boolean>;
  watchConnectivity: (l: ConnectivityListener) => () => void;
  /** Non-null when this build relies on trust-on-first-use keys in production. */
  keyPinning: KeyPinningDiagnostic | null;
  /** Resolves once the key-pinning state is recorded in diagnostics. */
  keyPinningRecorded: Promise<void>;
  /** Resolves once the Ed25519 verifier in use ("webcrypto" | "noble") is recorded in diagnostics. */
  signatureVerifierRecorded: Promise<void>;
}

export interface CreateClientOptions {
  store?: KVStore;
  fetchPackage: (lessonId: string) => Promise<OfflinePackage>;
  // POST a sync batch (wired to the /v1/sync/batch client). Required for the sync engine to drain.
  postBatch: (cursor: number, deltas: SyncDelta[]) => Promise<BatchResult>;
  now?: () => number;
  headroomBytes?: number;
  // Build-time pinned Ed25519 public keys { key_id -> public_key_hex }. Defaults to
  // NEXT_PUBLIC_OFFLINE_SIGNING_KEYS. Preferred over trust-on-first-use.
  pinnedKeys?: Record<string, string>;
  // GET /v1/offline/signing-keys, for trust-on-first-use of a key_id this device has never seen.
  fetchSigningKeys?: () => Promise<{ keys: SigningKey[] }>;
  // Signatures are always required (see DownloadDeps). Kept so `true` still type-checks.
  requireSignature?: true;
  // Test-only opt-out, honoured only under Vitest (see DownloadDeps.allowUnsignedForTests).
  allowUnsignedForTests?: true;
  // The build mode, for the key-pinning diagnostic (default process.env.NODE_ENV).
  nodeEnv?: string;
  // WebCrypto for signature verification (default globalThis.crypto.subtle). Injectable so tests
  // can stand in for a browser without WebCrypto Ed25519, which selects the noble fallback.
  subtle?: SubtleCrypto;
  // Force one session refresh after a 401 during a drain (the session store's single-flight
  // refresh). Resolves true when a usable session exists afterwards.
  refreshSession?: () => Promise<boolean>;
  // The signed-in learner whose token carries the batch (null = none; nothing is sent).
  currentLearner?: () => string | null;
  // Told about every answered delta before its queue copy is released (after the homework
  // results are recorded), e.g. to wipe a homework draft once the server confirmed it.
  onSettled?: (settled: Array<{ delta: QueuedDelta; result: ItemResult }>) => Promise<void>;
  // GET /v1/offline/curriculum/... (manifest + media chunks). Without it, curriculum package
  // installs fail with an offline-style error (nothing is written).
  curriculumApi?: CurriculumApi;
  // Sends one replay entry to its online route (unit checks). Without it nothing is replayed.
  sendReplay?: ReplaySender;
  // Timer hooks for the retry scheduler (tests).
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (handle: unknown) => void;
}

const NO_CURRICULUM_API: CurriculumApi = {
  manifest: () => Promise.reject(Object.assign(new Error("curriculum packages unavailable"), { status: 0 })),
  mediaChunk: () => Promise.reject(Object.assign(new Error("curriculum packages unavailable"), { status: 0 })),
};

export interface DownloadConfig {
  store: KVStore;
  fetchPackage: (lessonId: string) => Promise<OfflinePackage>;
  now?: () => number;
  estimate?: () => Promise<StorageEstimate>;
  headroomBytes?: number;
  pinnedKeys?: Record<string, string>;
  fetchSigningKeys?: () => Promise<{ keys: SigningKey[] }>;
  allowUnsignedForTests?: true;
  events?: DownloadEvents;
  subtle?: SubtleCrypto;
  pinned?: () => Promise<ReadonlySet<string>>;
}

// THE download-manager configuration: every install path goes through this, so every package is
// signature-verified against the same trusted keys (pinned, else trust-on-first-use).
export function createDownloadManager(config: DownloadConfig): DownloadManager {
  return new DownloadManager({
    store: config.store,
    fetchPackage: config.fetchPackage,
    now: config.now ?? Date.now,
    ...(config.estimate ? { estimate: config.estimate } : {}),
    ...(config.headroomBytes !== undefined ? { headroomBytes: config.headroomBytes } : {}),
    resolveKey: trustedKeyResolver({
      store: config.store,
      configured: config.pinnedKeys ?? configuredSigningKeys(),
      ...(config.fetchSigningKeys ? { fetchKeys: config.fetchSigningKeys } : {}),
      ...(config.subtle ? { subtle: config.subtle } : {}),
    }),
    ...(config.subtle ? { subtle: config.subtle } : {}),
    requireSignature: true,
    ...(config.allowUnsignedForTests ? { allowUnsignedForTests: true as const } : {}),
    ...(config.events ? { events: config.events } : {}),
    ...(config.pinned ? { pinned: config.pinned } : {}),
  });
}

// Build an offline client over the given (or default IndexedDB) store.
export function createOfflineClient(opts: CreateClientOptions): OfflineClient {
  const store = opts.store ?? createStore();
  const now = opts.now ?? Date.now;
  const diagnostics = new SyncDiagnosticsStore(store, now);

  const pinnedKeys = opts.pinnedKeys ?? configuredSigningKeys();
  const keyPinning = keyPinningDiagnostic({ configured: pinnedKeys, nodeEnv: opts.nodeEnv ?? process.env.NODE_ENV });
  if (keyPinning && typeof console !== "undefined") console.warn(`[taleem] ${keyPinning.code}: ${keyPinning.message}`);
  const keyPinningRecorded = diagnostics
    .recordKeyPinning(Object.keys(pinnedKeys).length > 0)
    .catch(() => undefined);
  // Which verifier this device uses (no PII: just "webcrypto" or "noble").
  const signatureVerifierRecorded = detectSignatureVerifier(opts.subtle ?? globalThis.crypto?.subtle)
    .then((v) => diagnostics.recordSignatureVerifier(v))
    .catch(() => undefined);

  const downloads = createDownloadManager({
    store,
    fetchPackage: opts.fetchPackage,
    now,
    estimate: browserEstimate,
    ...(opts.headroomBytes !== undefined ? { headroomBytes: opts.headroomBytes } : {}),
    pinnedKeys,
    ...(opts.fetchSigningKeys ? { fetchSigningKeys: opts.fetchSigningKeys } : {}),
    ...(opts.allowUnsignedForTests ? { allowUnsignedForTests: true as const } : {}),
    ...(opts.subtle ? { subtle: opts.subtle } : {}),
    events: {
      onSignatureFailure: () => void diagnostics.recordSignatureFailure(),
      onIntegrityFailure: () => void diagnostics.recordIntegrityFailure(),
      onEviction: (_lesson, bytes) => void diagnostics.recordEviction(bytes),
    },
    // LRU eviction never removes a lesson an installed curriculum package pins.
    pinned: () => curriculum.pinnedLessons(),
  });
  // Curriculum packages: the same trusted keys, the same lesson install path (`downloads`).
  const curriculum = new CurriculumPackageManager({
    store,
    api: opts.curriculumApi ?? NO_CURRICULUM_API,
    lessons: downloads,
    resolveKey: trustedKeyResolver({
      store,
      configured: pinnedKeys,
      ...(opts.fetchSigningKeys ? { fetchKeys: opts.fetchSigningKeys } : {}),
      ...(opts.subtle ? { subtle: opts.subtle } : {}),
    }),
    ...(opts.subtle ? { subtle: opts.subtle } : {}),
    ...(opts.allowUnsignedForTests ? { allowUnsignedForTests: true as const } : {}),
    estimate: browserEstimate,
    ...(opts.headroomBytes !== undefined ? { headroomBytes: opts.headroomBytes } : {}),
    now,
    events: {
      onSignatureFailure: () => void diagnostics.recordSignatureFailure(),
      onIntegrityFailure: () => void diagnostics.recordIntegrityFailure(),
      onEviction: (_pkg, bytes) => void diagnostics.recordEviction(bytes),
    },
  });
  const progress = new ProgressStore(store, now);
  const checkpoints = new CheckpointStore(store, now);
  const reads = new ReadCache(store, now);
  const purge = new PurgeService(store, diagnostics);

  const queue = new SyncQueue(store, now);
  const acks = new AckLedger(store);
  const homework = new HomeworkResultLedger(store);
  const client = new SyncClient({
    queue,
    store,
    diagnostics,
    acks,
    now,
    postBatch: opts.postBatch,
    ...(opts.refreshSession ? { refreshSession: opts.refreshSession } : {}),
    ...(opts.currentLearner ? { currentLearner: opts.currentLearner } : {}),
    onSettled: async (settled) => {
      await homework.record(settled, now());
      await opts.onSettled?.(settled);
    },
    onPurge: async (refs) => {
      for (const ref of refs) {
        await purge.purgeStudent(ref);
        await acks.forget(ref);
        await homework.forget(ref);
        await replay.removeLearner(ref);
      }
    },
  });
  const drain = () => client.drain();

  const replay = new ReplayQueue(store, now);
  const drainReplay = (force = false): Promise<ReplaySummary> =>
    opts.sendReplay
      ? replay.drain(opts.sendReplay, { owner: opts.currentLearner ? opts.currentLearner() : null, force })
      : Promise.resolve({ sent: 0, applied: 0, duplicate: 0, conflict: 0, held: 0, remaining: 0, blocked: null, nextAttemptAt: null });
  // One pass over both queues. Retry later (backoff + jitter) when the network or the server
  // stopped a drain with work left; auth/permission blocks wait for a session change instead.
  let forceReplay = false;
  const scheduler = new RetryScheduler({
    run: async () => {
      const force = forceReplay;
      forceReplay = false;
      const summary = await drain();
      const replayed = await drainReplay(force);
      const transient = (b: SyncBlock | null | undefined) => b === "offline" || b === "server";
      return (
        (summary.remaining > 0 && transient(summary.blocked)) ||
        (replayed.remaining > 0 && (transient(replayed.blocked) || replayed.nextAttemptAt !== null))
      );
    },
    ...(opts.setTimer ? { setTimer: opts.setTimer } : {}),
    ...(opts.clearTimer ? { clearTimer: opts.clearTimer } : {}),
  });

  const sync: OfflineSync = {
    queue,
    client,
    diagnostics,
    acks,
    homework,
    forgetHomework: async (studentRef: string) => {
      await queue.removeHomework(studentRef);
      await homework.forget(studentRef);
    },
    drain,
    reconcile: (studentRef: string) =>
      reconcileAndResume(studentRef, { progress, checkpoints, queue, drain }),
    // Connectivity regained / tab visible / SW wake-up: reset the backoff and drain both queues now.
    startAutoDrain: () => {
      const stopAuto = startAutoDrain({
        drain: () => {
          forceReplay = true;
          return scheduler.kick();
        },
      });
      return () => {
        stopAuto();
        scheduler.stop();
      };
    },
    registerBackgroundSync: () => registerBackgroundSync(),
    replay,
    drainReplay,
    scheduler,
  };

  return {
    downloads,
    curriculum,
    progress,
    checkpoints,
    reads,
    sync,
    purge,
    purgeStudent: async (studentRef: string) => {
      const result = await purge.purgeStudent(studentRef);
      await homework.forget(studentRef);
      await replay.removeLearner(studentRef);
      return result;
    },
    requestPersistentStorage,
    watchConnectivity: (l: ConnectivityListener) => watchConnectivity(l),
    keyPinning,
    keyPinningRecorded,
    signatureVerifierRecorded,
  };
}

// Register the service worker (app-shell + runtime caching). No-op off the browser / unsupported.
export async function registerServiceWorker(path = "/sw.js"): Promise<void> {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
  try {
    await navigator.serviceWorker.register(path);
  } catch {
    // Registration failure must never break the app; offline simply won't be available.
  }
}
