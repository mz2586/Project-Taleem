// Curriculum package manager — download / update / evict whole (pack, grade, subject, locale)
// packages for offline learning on every grade.
//
// Trust chain (fail closed at every step):
//   1. the manifest's Ed25519 signature verifies against a trusted key (same keys as lesson
//      packages: pinned at build time, else trust-on-first-use — lib/offline/keys.ts);
//   2. the manifest names the package that was asked for (no swapping a signed G5 manifest in for
//      G4), and its content_hash recomputes from the lessons + media it lists;
//   3. every lesson is installed through the ONE DownloadManager (its own signature + content hash)
//      and must match the content_hash this manifest pins;
//   4. every media asset is reassembled from chunks and must hash to the sha256 this manifest pins.
// Nothing is offered as usable ("ready") until all four hold for every wanted entry.
//
// Storage: the WHOLE remaining size is checked against the quota before the first byte (no
// half-installed package because the phone filled up), with headroom; lessons are installed without
// evicting anything (DownloadManager allowEviction:false), and LRU eviction elsewhere skips lessons a
// package pins. Eviction of a package removes only lessons/media no other installed package pins.
// Never touches the sync queue, checkpoints or any learner data (C0 curriculum only).
//
// Resumable: media is fetched in chunks (`offset`/`length`), each chunk persisted with its resume
// point; an interrupted download (tab closed, network gone, Abort) continues from the last stored
// chunk. Content addressing makes re-runs idempotent: present + verified entries are skipped.

import { canonicalJson, sha256Hex, sha256Text } from "./sha256";
import type { KVStore } from "./kv";
import { STORES } from "./kv";
import { fitsInQuota, IntegrityError, QuotaExceededError, SignatureError, unsignedAllowedForTests } from "./packages";
import type { DownloadOptions } from "./packages";
import { verifyManifestSignature } from "./signature";
import type { KeyResolver } from "./signature";
import type { StorageEstimate, StoredPackage } from "./types";
import type {
  CurriculumLessonEntry,
  CurriculumManifest,
  CurriculumMediaEntry,
  CurriculumPackageKey,
  MediaChunkState,
  StoredCurriculumPackage,
  StoredMedia,
  StoredMediaPin,
} from "./curriculumTypes";

export const DEFAULT_CHUNK_BYTES = 256 * 1024;

export interface CurriculumApi {
  manifest: (key: CurriculumPackageKey, since?: number) => Promise<CurriculumManifest>;
  /** Bytes [offset, offset + length) of a shipped asset (the server caps one chunk at 1 MiB). */
  mediaChunk: (assetId: string, offset: number, length: number) => Promise<Uint8Array>;
}

/** The slice of DownloadManager the curriculum manager uses (one verified lesson install path). */
export interface LessonInstaller {
  installed: (lessonId: string) => Promise<StoredPackage | undefined>;
  download: (lessonId: string, onProgress?: (f: number) => void, options?: DownloadOptions) => Promise<StoredPackage>;
  remove: (lessonId: string) => Promise<void>;
}

export interface CurriculumEvents {
  onSignatureFailure?: (packageId: string, keyId: string) => void;
  onIntegrityFailure?: (ref: string) => void;
  onEviction?: (packageId: string, bytes: number) => void;
}

export interface CurriculumDeps {
  store: KVStore;
  api: CurriculumApi;
  lessons: LessonInstaller;
  resolveKey?: KeyResolver;
  subtle?: SubtleCrypto;
  /** Test-only, honoured only under Vitest (see packages.ts unsignedAllowedForTests). */
  allowUnsignedForTests?: true;
  estimate?: () => Promise<StorageEstimate>;
  headroomBytes?: number;
  chunkBytes?: number;
  now?: () => number;
  events?: CurriculumEvents;
}

export interface InstallProgress {
  doneBytes: number;
  totalBytes: number;
  fraction: number;
}

export interface InstallOptions {
  /** Skip recorded audio (keep diagrams). Defaults to the package's previous choice, else false. */
  lite?: boolean;
  onProgress?: (p: InstallProgress) => void;
  signal?: AbortSignal;
}

export interface InstallPlan {
  manifest: CurriculumManifest;
  lite: boolean;
  missingLessons: CurriculumLessonEntry[];
  missingMedia: CurriculumMediaEntry[];
  /** Bytes still to fetch (a partially downloaded asset counts only its remainder). */
  bytesToFetch: number;
  /** Lessons / media the previous install held that this release no longer has. */
  dropLessons: string[];
  dropMedia: string[];
}

export class DownloadAbortedError extends Error {
  constructor() {
    super("download paused");
    this.name = "DownloadAbortedError";
  }
}

/** The store key of a package: one record per (pack, grade, subject, locale) on this device. */
export function packageKeyId(key: CurriculumPackageKey): string {
  return `${key.pack}/${key.grade}/${key.subject}/${key.locale}`;
}

/** The hashed document the server signs over (contexts/offline_packages/domain.py). */
export function curriculumDocument(m: Pick<CurriculumManifest, "package_id" | "lessons" | "media">): unknown {
  const lessons = [...m.lessons]
    .sort((a, b) => (a.lesson_id < b.lesson_id ? -1 : a.lesson_id > b.lesson_id ? 1 : 0))
    .map((e) => ({
      lesson_id: e.lesson_id,
      package_id: e.package_id,
      content_hash: e.content_hash,
      bytes: e.bytes,
      objective_code: e.objective_code,
      lesson_version: e.lesson_version ?? null,
    }));
  const media = [...m.media]
    .sort((a, b) => (a.asset_id < b.asset_id ? -1 : a.asset_id > b.asset_id ? 1 : 0))
    .map((e) => ({
      asset_id: e.asset_id,
      kind: e.kind,
      role: e.role,
      mime: e.mime,
      sha256: e.sha256,
      bytes: e.bytes,
      alt_text: e.alt_text,
      lesson_ids: [...e.lesson_ids].sort(),
    }));
  return { package_id: m.package_id, lessons, media };
}

export async function curriculumContentHash(
  m: Pick<CurriculumManifest, "package_id" | "lessons" | "media">,
  subtle: SubtleCrypto = globalThis.crypto.subtle,
): Promise<string> {
  return sha256Text(canonicalJson(curriculumDocument(m)), subtle);
}

/** The entries a device wants from a manifest: everything, or everything but audio (lite). */
export function wantedEntries(m: CurriculumManifest, lite: boolean): { lessons: CurriculumLessonEntry[]; media: CurriculumMediaEntry[] } {
  return { lessons: m.lessons, media: lite ? m.media.filter((e) => e.kind !== "audio") : m.media };
}

/** Bytes a choice would occupy (for the chooser: full vs lite). */
export function packageBytes(m: Pick<CurriculumManifest, "totals">, lite: boolean): number {
  return lite ? m.totals.lite_bytes : m.totals.total_bytes;
}

function chunkKey(sha: string, index: number): string {
  return `${sha}:${index}`;
}

export class CurriculumPackageManager {
  constructor(private readonly deps: CurriculumDeps) {}

  private now(): number {
    return (this.deps.now ?? Date.now)();
  }

  async installed(): Promise<StoredCurriculumPackage[]> {
    return (await this.deps.store.getAll<StoredCurriculumPackage>(STORES.curriculumPackages)).filter(
      (r) => typeof r?.package_id === "string",
    );
  }

  async record(key: CurriculumPackageKey): Promise<StoredCurriculumPackage | undefined> {
    return this.deps.store.get<StoredCurriculumPackage>(STORES.curriculumPackages, packageKeyId(key));
  }

  /** Packages left mid-download (closed tab, lost network): resume with `install(key)`. */
  async interrupted(): Promise<StoredCurriculumPackage[]> {
    return (await this.installed()).filter((r) => r.state === "downloading");
  }

  /** Every lesson some installed package pins (LRU eviction must skip these). */
  async pinnedLessons(): Promise<ReadonlySet<string>> {
    const pinned = new Set<string>();
    for (const r of await this.installed()) for (const l of r.lessons) pinned.add(l.lesson_id);
    return pinned;
  }

  // ---------------------------------------------------------------- verification

  /** Signature, identity and document hash of a manifest; throws SignatureError / IntegrityError. */
  async verify(m: CurriculumManifest, key: CurriculumPackageKey): Promise<boolean> {
    const signed = await this.verifySignature(m);
    const expectedPrefix = `cpkg/${packageKeyId(key)}`;
    const sameKey =
      m.pack === key.pack &&
      m.grade === key.grade &&
      m.subject === key.subject &&
      m.locale === key.locale &&
      (m.package_id === expectedPrefix || m.package_id.startsWith(`${expectedPrefix}~`)) &&
      String(m.release) === m.version;
    const hashOk = sameKey && (await curriculumContentHash(m, this.subtle())) === m.content_hash;
    if (!hashOk) {
      this.deps.events?.onIntegrityFailure?.(m.package_id);
      throw new IntegrityError(m.package_id);
    }
    return signed;
  }

  private subtle(): SubtleCrypto {
    return this.deps.subtle ?? globalThis.crypto.subtle;
  }

  private async verifySignature(m: CurriculumManifest): Promise<boolean> {
    const keyId = m.signing_key_id ?? "";
    const reject = (): never => {
      this.deps.events?.onSignatureFailure?.(m.package_id, keyId);
      throw new SignatureError(m.package_id, keyId);
    };
    if (!m.signature || !keyId || !this.deps.resolveKey) {
      if (unsignedAllowedForTests(this.deps)) return false;
      return reject();
    }
    const key = await this.deps.resolveKey(keyId);
    const ok = key !== null && (await verifyManifestSignature(m, key, this.deps.subtle ?? globalThis.crypto?.subtle));
    if (!ok) return reject();
    return true;
  }

  // ---------------------------------------------------------------- planning

  private async mediaPresent(sha: string): Promise<boolean> {
    return (await this.deps.store.get<StoredMedia>(STORES.media, sha)) !== undefined;
  }

  private async lessonPresent(entry: CurriculumLessonEntry): Promise<boolean> {
    return (await this.deps.lessons.installed(entry.lesson_id))?.content_hash === entry.content_hash;
  }

  /** What installing `m` would fetch and drop, given what is already on the device. */
  async plan(m: CurriculumManifest, lite: boolean, previous?: StoredCurriculumPackage): Promise<InstallPlan> {
    const wanted = wantedEntries(m, lite);
    const missingLessons: CurriculumLessonEntry[] = [];
    const missingMedia: CurriculumMediaEntry[] = [];
    let bytesToFetch = 0;
    for (const entry of wanted.lessons) {
      if (!(await this.lessonPresent(entry))) {
        missingLessons.push(entry);
        bytesToFetch += entry.bytes;
      }
    }
    for (const entry of wanted.media) {
      if (await this.mediaPresent(entry.sha256)) continue;
      missingMedia.push(entry);
      const partial = await this.deps.store.get<MediaChunkState>(STORES.mediaChunks, entry.sha256);
      const received = partial && partial.size === entry.bytes ? partial.received : 0;
      bytesToFetch += Math.max(0, entry.bytes - received);
    }
    const keepLessons = new Set(wanted.lessons.map((e) => e.lesson_id));
    const keepMedia = new Set(wanted.media.map((e) => e.sha256));
    return {
      manifest: m,
      lite,
      missingLessons,
      missingMedia,
      bytesToFetch,
      dropLessons: (previous?.lessons ?? []).map((l) => l.lesson_id).filter((id) => !keepLessons.has(id)),
      dropMedia: (previous?.media ?? []).map((p) => p.sha256).filter((sha) => !keepMedia.has(sha)),
    };
  }

  /** Refuse (QuotaExceededError) when `bytes` + headroom does not fit. Unknown quota (0) passes. */
  async checkQuota(bytes: number): Promise<void> {
    if (!this.deps.estimate || bytes <= 0) return;
    const est = await this.deps.estimate();
    if (est.quota <= 0) return;
    if (!fitsInQuota(bytes, est, this.deps.headroomBytes ?? 0)) {
      throw new QuotaExceededError(bytes, Math.max(0, est.quota - est.usage));
    }
  }

  /** Fetch + verify the current manifest and plan against this device (nothing is written). */
  async check(key: CurriculumPackageKey, lite?: boolean): Promise<InstallPlan> {
    const previous = await this.record(key);
    const manifest = await this.deps.api.manifest(key, previous?.release ?? undefined);
    await this.verify(manifest, key);
    return this.plan(manifest, lite ?? previous?.lite ?? false, previous);
  }

  // ---------------------------------------------------------------- install / update

  /** Download (or update, or resume) one package. Resolves with the ready record. */
  async install(key: CurriculumPackageKey, opts: InstallOptions = {}): Promise<StoredCurriculumPackage> {
    const previous = await this.record(key);
    const manifest = await this.deps.api.manifest(key, previous?.release ?? undefined);
    await this.verify(manifest, key);
    const lite = opts.lite ?? previous?.lite ?? false;
    const plan = await this.plan(manifest, lite, previous);
    await this.checkQuota(plan.bytesToFetch);

    const wanted = wantedEntries(manifest, lite);
    const id = packageKeyId(key);
    const pins: StoredMediaPin[] = wanted.media.map((e) => ({
      asset_id: e.asset_id,
      sha256: e.sha256,
      bytes: e.bytes,
      kind: e.kind,
      mime: e.mime,
      alt_text: e.alt_text,
      lesson_ids: [...e.lesson_ids],
    }));
    const totalBytes = wanted.lessons.reduce((n, e) => n + e.bytes, 0) + wanted.media.reduce((n, e) => n + e.bytes, 0);
    // Pin the union of old and new entries while downloading, so nothing either release needs is
    // evicted by another package meanwhile; the old-only entries are released at the end.
    const pending: StoredCurriculumPackage = {
      pack: key.pack,
      grade: key.grade,
      subject: key.subject,
      locale: key.locale,
      package_id: manifest.package_id,
      ...(manifest.subject_title ? { subject_title: manifest.subject_title } : {}),
      state: "downloading",
      release: previous?.release ?? null,
      content_hash: previous?.content_hash ?? null,
      target_release: manifest.release,
      target_hash: manifest.content_hash,
      lite,
      lessons: unionBy(
        wanted.lessons.map((e) => ({ lesson_id: e.lesson_id, content_hash: e.content_hash, bytes: e.bytes })),
        previous?.lessons ?? [],
        (l) => l.lesson_id,
      ),
      media: unionBy(pins, previous?.media ?? [], (p) => p.sha256),
      total_bytes: totalBytes,
      installed_at: previous?.installed_at ?? null,
      last_used_at: this.now(),
    };
    await this.deps.store.put(STORES.curriculumPackages, id, pending);

    let done = 0;
    const report = () =>
      opts.onProgress?.({
        doneBytes: done,
        totalBytes: plan.bytesToFetch,
        fraction: plan.bytesToFetch > 0 ? Math.min(1, done / plan.bytesToFetch) : 1,
      });
    report();

    for (const entry of plan.missingLessons) {
      if (opts.signal?.aborted) throw new DownloadAbortedError();
      const rec = await this.deps.lessons.download(entry.lesson_id, undefined, { allowEviction: false });
      if (rec.content_hash !== entry.content_hash) {
        // The lesson changed after this manifest was signed: refuse; the next attempt fetches a
        // fresh manifest that pins the new content.
        this.deps.events?.onIntegrityFailure?.(entry.lesson_id);
        throw new IntegrityError(entry.lesson_id);
      }
      done += entry.bytes;
      report();
    }
    for (const entry of plan.missingMedia) {
      await this.fetchMedia(entry, opts.signal, (n) => {
        done += n;
        report();
      });
    }

    const ready: StoredCurriculumPackage = {
      ...pending,
      state: "ready",
      release: manifest.release,
      content_hash: manifest.content_hash,
      lessons: wanted.lessons.map((e) => ({ lesson_id: e.lesson_id, content_hash: e.content_hash, bytes: e.bytes })),
      media: pins,
      installed_at: this.now(),
      last_used_at: this.now(),
    };
    await this.deps.store.put(STORES.curriculumPackages, id, ready);
    await this.release(plan.dropLessons, plan.dropMedia);
    return ready;
  }

  // Download one asset in chunks (resuming from the stored point), then verify and store it.
  private async fetchMedia(entry: CurriculumMediaEntry, signal: AbortSignal | undefined, progressed: (n: number) => void): Promise<void> {
    const store = this.deps.store;
    const chunkBytes = Math.max(1, this.deps.chunkBytes ?? DEFAULT_CHUNK_BYTES);
    let state = await store.get<MediaChunkState>(STORES.mediaChunks, entry.sha256);
    if (!state || state.size !== entry.bytes) {
      if (state) await this.dropChunks(state);
      state = { sha256: entry.sha256, asset_id: entry.asset_id, size: entry.bytes, received: 0, chunks: 0 };
      await store.put(STORES.mediaChunks, entry.sha256, state);
    }
    while (state.received < state.size) {
      if (signal?.aborted) throw new DownloadAbortedError();
      const want = Math.min(chunkBytes, state.size - state.received);
      const chunk = await this.deps.api.mediaChunk(entry.asset_id, state.received, want);
      if (chunk.byteLength === 0 || chunk.byteLength > want) {
        await this.failMedia(state);
        throw new IntegrityError(entry.asset_id);
      }
      await store.put(STORES.mediaChunks, chunkKey(entry.sha256, state.chunks), chunk);
      state = { ...state, received: state.received + chunk.byteLength, chunks: state.chunks + 1 };
      await store.put(STORES.mediaChunks, entry.sha256, state);
      progressed(chunk.byteLength);
    }
    const bytes = new Uint8Array(state.size);
    let at = 0;
    for (let i = 0; i < state.chunks; i++) {
      const part = await store.get<Uint8Array>(STORES.mediaChunks, chunkKey(entry.sha256, i));
      if (!part || at + part.byteLength > bytes.byteLength) {
        await this.failMedia(state);
        throw new IntegrityError(entry.asset_id);
      }
      bytes.set(part, at);
      at += part.byteLength;
    }
    if (at !== state.size || (await sha256Hex(bytes, this.subtle())) !== entry.sha256) {
      await this.failMedia(state);
      throw new IntegrityError(entry.asset_id);
    }
    const media: StoredMedia = { sha256: entry.sha256, mime: entry.mime, bytes, size: bytes.byteLength };
    await store.put(STORES.media, entry.sha256, media);
    await this.dropChunks(state);
  }

  // A corrupt asset: discard what was received (the next attempt starts clean) and report it.
  private async failMedia(state: MediaChunkState): Promise<void> {
    this.deps.events?.onIntegrityFailure?.(state.asset_id);
    await this.dropChunks(state);
  }

  private async dropChunks(state: MediaChunkState): Promise<void> {
    for (let i = 0; i < state.chunks; i++) await this.deps.store.delete(STORES.mediaChunks, chunkKey(state.sha256, i));
    await this.deps.store.delete(STORES.mediaChunks, state.sha256);
  }

  // Remove lessons / media no installed package pins any more.
  private async release(lessonIds: string[], shas: string[]): Promise<void> {
    if (lessonIds.length === 0 && shas.length === 0) return;
    const records = await this.installed();
    const stillLessons = new Set(records.flatMap((r) => r.lessons.map((l) => l.lesson_id)));
    const stillMedia = new Set(records.flatMap((r) => r.media.map((p) => p.sha256)));
    for (const id of lessonIds) if (!stillLessons.has(id)) await this.deps.lessons.remove(id);
    for (const sha of shas) {
      if (stillMedia.has(sha)) continue;
      await this.deps.store.delete(STORES.media, sha);
      const partial = await this.deps.store.get<MediaChunkState>(STORES.mediaChunks, sha);
      if (partial) await this.dropChunks(partial);
    }
  }

  /** Remove one package from this phone. Returns the bytes it pinned. Learner data is untouched. */
  async evict(key: CurriculumPackageKey): Promise<number> {
    const id = packageKeyId(key);
    const rec = await this.record(key);
    if (!rec) return 0;
    await this.deps.store.delete(STORES.curriculumPackages, id);
    await this.release(
      rec.lessons.map((l) => l.lesson_id),
      rec.media.map((p) => p.sha256),
    );
    this.deps.events?.onEviction?.(rec.package_id, rec.total_bytes);
    return rec.total_bytes;
  }

  // ---------------------------------------------------------------- reading media offline

  /** The verified media of one lesson (diagrams, and its explanation audio unless lite). */
  async mediaForLesson(lessonId: string): Promise<Array<StoredMediaPin & { data: StoredMedia }>> {
    const out: Array<StoredMediaPin & { data: StoredMedia }> = [];
    const seen = new Set<string>();
    for (const rec of await this.installed()) {
      for (const pin of rec.media) {
        if (seen.has(pin.sha256) || !pin.lesson_ids.includes(lessonId)) continue;
        const data = await this.deps.store.get<StoredMedia>(STORES.media, pin.sha256);
        if (data) {
          seen.add(pin.sha256);
          out.push({ ...pin, data });
        }
      }
    }
    return out;
  }
}

function unionBy<T>(first: T[], second: T[], key: (t: T) => string): T[] {
  const out = new Map<string, T>();
  for (const t of first) out.set(key(t), t);
  for (const t of second) if (!out.has(key(t))) out.set(key(t), t);
  return [...out.values()];
}
