// Curriculum package manager: verification (signature, identity, document hash — cross-checked
// against the backend's hash), quota pre-flight, resumable chunked media with integrity checks,
// lite installs, delta updates and refcounted eviction.
import { describe, expect, it } from "vitest";

import {
  CurriculumPackageManager,
  curriculumContentHash,
  DownloadAbortedError,
  packageKeyId,
} from "../curriculumPackages";
import type { CurriculumApi, LessonInstaller } from "../curriculumPackages";
import type { CurriculumManifest, CurriculumMediaEntry, CurriculumPackageKey, MediaChunkState } from "../curriculumTypes";
import { MemoryStore, STORES } from "../kv";
import { IntegrityError, QuotaExceededError, SignatureError } from "../packages";
import { sha256Hex } from "../sha256";
import { signingMessage } from "../signature";
import type { StoredPackage } from "../types";

const subtle = globalThis.crypto.subtle;
const KEY: CurriculumPackageKey = { pack: "PK-NCP", grade: "G4", subject: "math", locale: "ur" };

function hex(buf: ArrayBuffer): string {
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function bytesOf(n: number, seed: number): Uint8Array {
  return Uint8Array.from({ length: n }, (_, i) => (i * 31 + seed) % 251);
}

interface Signer {
  keyId: string;
  publicKeyHex: string;
  sign: (m: CurriculumManifest) => Promise<CurriculumManifest>;
}

async function makeSigner(keyId = "k-cur"): Promise<Signer> {
  const pair = (await subtle.generateKey({ name: "Ed25519" }, true, ["sign", "verify"])) as CryptoKeyPair;
  return {
    keyId,
    publicKeyHex: hex(await subtle.exportKey("raw", pair.publicKey)),
    sign: async (m) => {
      const sig = await subtle.sign({ name: "Ed25519" }, pair.privateKey, signingMessage(m.package_id, m.version, m.content_hash));
      return { ...m, signature: hex(sig), signing_key_id: keyId };
    },
  };
}

async function resolverFor(signer: Signer) {
  const key = await subtle.importKey("raw", Uint8Array.from(signer.publicKeyHex.match(/../g)!.map((h) => parseInt(h, 16))), { name: "Ed25519" }, false, ["verify"]);
  return async (id: string) => (id === signer.keyId ? key : null);
}

interface Asset {
  entry: CurriculumMediaEntry;
  data: Uint8Array;
}

async function asset(id: string, kind: CurriculumMediaEntry["kind"], size: number, lessons: string[], seed = 1): Promise<Asset> {
  const data = bytesOf(size, seed);
  return {
    data,
    entry: {
      asset_id: id,
      kind,
      role: kind === "audio" ? "explanation_audio" : "diagram",
      mime: kind === "audio" ? "audio/mpeg" : "image/svg+xml",
      sha256: await sha256Hex(data, subtle),
      bytes: size,
      alt_text: kind === "audio" ? "" : "کسر",
      lesson_ids: lessons,
    },
  };
}

async function manifest(
  signer: Signer,
  release: number,
  lessons: Array<{ id: string; hash: string; bytes: number }>,
  media: Asset[],
): Promise<CurriculumManifest> {
  const lessonEntries = lessons.map((l) => ({
    lesson_id: l.id,
    package_id: `pkg/${l.id}`,
    content_hash: l.hash,
    bytes: l.bytes,
    objective_code: `O-${l.id}`,
    lesson_version: null,
  }));
  const mediaEntries = media.map((a) => a.entry);
  const audio = mediaEntries.filter((e) => e.kind === "audio").reduce((n, e) => n + e.bytes, 0);
  const visual = mediaEntries.filter((e) => e.kind !== "audio").reduce((n, e) => n + e.bytes, 0);
  const lessonBytes = lessonEntries.reduce((n, e) => n + e.bytes, 0);
  const base = {
    package_id: "cpkg/PK-NCP/G4/math/ur",
    lessons: lessonEntries,
    media: mediaEntries,
  };
  return signer.sign({
    ...base,
    ...KEY,
    subject_title: { en: "Mathematics", ur: "ریاضی" },
    version: String(release),
    release,
    content_hash: await curriculumContentHash(base, subtle),
    totals: {
      lesson_count: lessonEntries.length,
      media_count: mediaEntries.length,
      lesson_bytes: lessonBytes,
      visual_bytes: visual,
      audio_bytes: audio,
      media_bytes: visual + audio,
      total_bytes: lessonBytes + visual + audio,
      lite_bytes: lessonBytes + visual,
    },
    excluded_media: 0,
    created_at_ms: 0,
    delta: null,
    signature: "",
    signing_key_id: "",
  });
}

class FakeLessons implements LessonInstaller {
  readonly installedMap = new Map<string, StoredPackage>();
  readonly removed: string[] = [];
  downloads = 0;
  constructor(public hashes: Record<string, string>) {}
  async installed(id: string) {
    return this.installedMap.get(id);
  }
  async download(id: string) {
    this.downloads++;
    const rec = { lesson_id: id, content_hash: this.hashes[id] ?? "?", total_bytes: 10 } as unknown as StoredPackage;
    this.installedMap.set(id, rec);
    return rec;
  }
  async remove(id: string) {
    this.removed.push(id);
    this.installedMap.delete(id);
  }
}

class FakeApi implements CurriculumApi {
  current: CurriculumManifest | null = null;
  readonly blobs = new Map<string, Uint8Array>();
  readonly chunkCalls: Array<{ id: string; offset: number; length: number }> = [];
  sinceSeen: Array<number | undefined> = [];
  failAfterChunks: number | null = null;
  corrupt: string | null = null;
  async manifest(_key: CurriculumPackageKey, since?: number) {
    this.sinceSeen.push(since);
    if (!this.current) throw Object.assign(new Error("nope"), { status: 404 });
    return this.current;
  }
  async mediaChunk(id: string, offset: number, length: number) {
    if (this.failAfterChunks !== null && this.chunkCalls.length >= this.failAfterChunks) {
      throw Object.assign(new Error("offline"), { status: 0 });
    }
    this.chunkCalls.push({ id, offset, length });
    const data = this.blobs.get(id)!;
    const out = data.slice(offset, offset + length);
    if (this.corrupt === id) out[0] = (out[0]! + 1) % 256;
    return out;
  }
  add(...assets: Asset[]) {
    for (const a of assets) this.blobs.set(a.entry.asset_id, a.data);
  }
}

async function setup(opts: { quota?: number; usage?: number; chunkBytes?: number } = {}) {
  const signer = await makeSigner();
  const store = new MemoryStore();
  const api = new FakeApi();
  const lessons = new FakeLessons({ L1: "h1", L2: "h2", L3: "h3" });
  const manager = new CurriculumPackageManager({
    store,
    api,
    lessons,
    resolveKey: await resolverFor(signer),
    subtle,
    chunkBytes: opts.chunkBytes ?? 4,
    ...(opts.quota !== undefined ? { estimate: async () => ({ quota: opts.quota!, usage: opts.usage ?? 0 }) } : {}),
    now: () => 1_000,
  });
  return { signer, store, api, lessons, manager };
}

describe("curriculum manifest verification", () => {
  it("hashes the document exactly like the backend (contexts/offline_packages/domain.py)", async () => {
    // Vector computed with taleem_core.contexts.offline_packages.domain.document_hash for the same
    // entries (unsorted input, non-ASCII alt text, lesson_ids out of order).
    const hash = await curriculumContentHash(
      {
        package_id: "cpkg/PK-NCP/G4/math/ur",
        lessons: [
          { lesson_id: "L2", package_id: "pkg/L2", content_hash: "h2", bytes: 20, objective_code: "O2", lesson_version: 3 },
          { lesson_id: "L1", package_id: "pkg/L1", content_hash: "h1", bytes: 10, objective_code: "O1", lesson_version: null },
        ],
        media: [
          { asset_id: "a2", kind: "audio", role: "explanation_audio", mime: "audio/mpeg", sha256: "s2", bytes: 5, alt_text: "آواز", lesson_ids: ["L2", "L1"] },
          { asset_id: "a1", kind: "svg", role: "diagram", mime: "image/svg+xml", sha256: "s1", bytes: 7, alt_text: 'كسر "x"', lesson_ids: ["L1"] },
        ],
      },
      subtle,
    );
    expect(hash).toBe("6c9e8a983f42dfea94518877309fb4f02cc728ad0dd03cab644b70170b71da95");
  });

  it("refuses an unsigned manifest, a wrong signature, and an unknown key (fail closed)", async () => {
    const { signer, api, manager } = await setup();
    const good = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }], []);
    api.current = { ...good, signature: undefined } as unknown as CurriculumManifest;
    await expect(manager.install(KEY)).rejects.toBeInstanceOf(SignatureError);
    api.current = { ...good, signature: "00".repeat(64) };
    await expect(manager.install(KEY)).rejects.toBeInstanceOf(SignatureError);
    const other = await makeSigner("k-other");
    api.current = await other.sign(good);
    await expect(manager.install(KEY)).rejects.toBeInstanceOf(SignatureError);
    expect(await manager.installed()).toEqual([]);
  });

  it("refuses a signed manifest whose entries were altered, or that names another package", async () => {
    const { signer, api, manager } = await setup();
    const good = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }], []);
    // Signature still valid over (id, version, hash) but an entry was swapped in transit.
    api.current = { ...good, lessons: [{ ...good.lessons[0]!, content_hash: "evil" }] };
    await expect(manager.install(KEY)).rejects.toBeInstanceOf(IntegrityError);
    // A genuine signed manifest for G4 served when G5 was asked for.
    api.current = good;
    await expect(manager.install({ ...KEY, grade: "G5" })).rejects.toBeInstanceOf(IntegrityError);
    expect(await manager.installed()).toEqual([]);
  });
});

describe("installing a package", () => {
  it("installs lessons and verified media; nothing is ready before everything verifies", async () => {
    const { signer, api, lessons, manager, store } = await setup();
    const svg = await asset("a1", "svg", 10, ["L1"]);
    const mp3 = await asset("a2", "audio", 9, ["L1", "L2"], 7);
    api.add(svg, mp3);
    api.current = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }, { id: "L2", hash: "h2", bytes: 10 }], [svg, mp3]);
    const fractions: number[] = [];
    const rec = await manager.install(KEY, { onProgress: (p) => fractions.push(p.fraction) });
    expect(rec.state).toBe("ready");
    expect(rec.release).toBe(1);
    expect(lessons.downloads).toBe(2);
    expect(fractions.at(-1)).toBe(1);
    expect(api.chunkCalls.filter((c) => c.id === "a1").map((c) => c.offset)).toEqual([0, 4, 8]);
    const media = await manager.mediaForLesson("L2");
    expect(media.map((m) => m.asset_id)).toEqual(["a2"]);
    expect([...media[0]!.data.bytes]).toEqual([...mp3.data]);
    // No leftover chunk state.
    expect(await store.getAll(STORES.mediaChunks)).toEqual([]);
    expect([...(await manager.pinnedLessons())].sort()).toEqual(["L1", "L2"]);
  });

  it("lite skips recorded audio", async () => {
    const { signer, api, manager } = await setup();
    const svg = await asset("a1", "svg", 6, ["L1"]);
    const mp3 = await asset("a2", "audio", 6, ["L1"], 3);
    api.add(svg, mp3);
    api.current = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }], [svg, mp3]);
    const rec = await manager.install(KEY, { lite: true });
    expect(rec.lite).toBe(true);
    expect(rec.media.map((m) => m.asset_id)).toEqual(["a1"]);
    expect(api.chunkCalls.some((c) => c.id === "a2")).toBe(false);
  });

  it("refuses a corrupted asset, keeps nothing of it, and is not ready (integrity failure)", async () => {
    const { signer, api, manager, store } = await setup();
    const svg = await asset("a1", "svg", 10, ["L1"]);
    api.add(svg);
    api.corrupt = "a1";
    api.current = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }], [svg]);
    await expect(manager.install(KEY)).rejects.toBeInstanceOf(IntegrityError);
    expect(await store.get(STORES.media, svg.entry.sha256)).toBeUndefined();
    expect(await store.getAll(STORES.mediaChunks)).toEqual([]);
    expect((await manager.record(KEY))?.state).toBe("downloading");
    // The next (honest) attempt starts clean and succeeds.
    api.corrupt = null;
    expect((await manager.install(KEY)).state).toBe("ready");
  });

  it("refuses a lesson whose installed content differs from what the manifest pins", async () => {
    const { signer, api, lessons, manager } = await setup();
    lessons.hashes.L1 = "changed-after-signing";
    api.current = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }], []);
    await expect(manager.install(KEY)).rejects.toBeInstanceOf(IntegrityError);
  });

  it("checks the whole remaining size against the quota before the first byte", async () => {
    const { signer, api, lessons, manager, store } = await setup({ quota: 100, usage: 90 });
    const svg = await asset("a1", "svg", 20, ["L1"]);
    api.add(svg);
    api.current = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }], [svg]);
    await expect(manager.install(KEY)).rejects.toBeInstanceOf(QuotaExceededError);
    expect(lessons.downloads).toBe(0);
    expect(api.chunkCalls).toEqual([]);
    expect(await store.getAll(STORES.curriculumPackages)).toEqual([]);
  });

  it("resumes an interrupted media download from the last stored chunk", async () => {
    const { signer, api, manager, store } = await setup({ chunkBytes: 4 });
    const svg = await asset("a1", "svg", 14, ["L1"]);
    api.add(svg);
    api.current = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }], [svg]);
    api.failAfterChunks = 2; // the network drops after 8 bytes
    await expect(manager.install(KEY)).rejects.toMatchObject({ status: 0 });
    expect(await manager.interrupted()).toHaveLength(1);
    const partial = await store.get<MediaChunkState>(STORES.mediaChunks, svg.entry.sha256);
    expect(partial?.received).toBe(8);

    api.failAfterChunks = null;
    const plan = await manager.check(KEY);
    expect(plan.bytesToFetch).toBe(6); // only the remainder
    const rec = await manager.install(KEY);
    expect(rec.state).toBe("ready");
    expect(api.chunkCalls.map((c) => c.offset)).toEqual([0, 4, 8, 12]);
    expect([...(await manager.mediaForLesson("L1"))[0]!.data.bytes]).toEqual([...svg.data]);
  });

  it("pauses on abort without losing what was saved", async () => {
    const { signer, api, manager } = await setup();
    const svg = await asset("a1", "svg", 8, ["L1"]);
    api.add(svg);
    api.current = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }], [svg]);
    const controller = new AbortController();
    controller.abort();
    await expect(manager.install(KEY, { signal: controller.signal })).rejects.toBeInstanceOf(DownloadAbortedError);
    expect((await manager.record(KEY))?.state).toBe("downloading");
    expect((await manager.install(KEY)).state).toBe("ready");
  });
});

describe("updating and evicting", () => {
  it("updates to a new release: asks with since, fetches only what changed, drops what left", async () => {
    const { signer, api, lessons, manager, store } = await setup();
    const a1 = await asset("a1", "svg", 6, ["L1"]);
    const a2 = await asset("a2", "svg", 6, ["L2"], 9);
    api.add(a1, a2);
    api.current = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }, { id: "L2", hash: "h2", bytes: 10 }], [a1, a2]);
    await manager.install(KEY);
    const before = api.chunkCalls.length;

    const a3 = await asset("a3", "svg", 5, ["L3"], 4);
    api.add(a3);
    api.current = await manifest(signer, 2, [{ id: "L1", hash: "h1", bytes: 10 }, { id: "L3", hash: "h3", bytes: 10 }], [a1, a3]);
    const rec = await manager.install(KEY);
    expect(api.sinceSeen.at(-1)).toBe(1);
    expect(rec.release).toBe(2);
    expect(api.chunkCalls.slice(before).every((c) => c.id === "a3")).toBe(true);
    expect(lessons.removed).toEqual(["L2"]);
    expect(await store.get(STORES.media, a2.entry.sha256)).toBeUndefined();
    expect(await store.get(STORES.media, a1.entry.sha256)).toBeDefined();
  });

  it("evicts a package but keeps lessons and media another installed package still pins", async () => {
    const { signer, api, lessons, manager, store } = await setup();
    const shared = await asset("a1", "svg", 6, ["L1"]);
    api.add(shared);
    api.current = await manifest(signer, 1, [{ id: "L1", hash: "h1", bytes: 10 }], [shared]);
    await manager.install(KEY);
    // A second package (another locale) pinning the same lesson + diagram.
    const urdu = (await manager.record(KEY))!;
    const english = { ...urdu, locale: "en", package_id: "cpkg/PK-NCP/G4/math/en" };
    await store.put(STORES.curriculumPackages, packageKeyId(english), english);

    expect(await manager.evict(KEY)).toBe(16);
    expect(lessons.removed).toEqual([]);
    expect(await store.get(STORES.media, shared.entry.sha256)).toBeDefined();

    await manager.evict({ ...KEY, locale: "en" });
    expect(lessons.removed).toEqual(["L1"]);
    expect(await store.get(STORES.media, shared.entry.sha256)).toBeUndefined();
    expect(await manager.installed()).toEqual([]);
  });
});
