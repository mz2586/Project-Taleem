// A lesson's media: the saved package's copy first, the network only for what is missing and only
// online, every fetched byte checked against the listed sha256.
import { describe, expect, it } from "vitest";

import type { CurriculumMediaEntry, StoredMedia, StoredMediaPin } from "@/lib/offline/curriculumTypes";
import { sha256Hex } from "@/lib/offline/sha256";

import { lessonMediaPath } from "../offlineCurriculum";
import { playableMime, resolveLessonMedia, type LessonMediaDeps } from "../lessonMedia";

const enc = new TextEncoder();
const SVG = enc.encode("<svg xmlns='http://www.w3.org/2000/svg'/>");
const MP3 = new Uint8Array([0xff, 0xfb, 1, 2, 3]);

async function pin(assetId: string, bytes: Uint8Array, kind = "diagram", mime = "image/svg+xml"): Promise<StoredMediaPin & { data: StoredMedia }> {
  const sha256 = await sha256Hex(bytes);
  return {
    asset_id: assetId,
    sha256,
    bytes: bytes.byteLength,
    kind,
    mime,
    alt_text: kind === "audio" ? "" : "Half of a circle",
    lesson_ids: ["L1"],
    data: { sha256, mime, bytes, size: bytes.byteLength },
  };
}

async function entry(assetId: string, bytes: Uint8Array, kind: CurriculumMediaEntry["kind"] = "diagram", mime = "image/svg+xml"): Promise<CurriculumMediaEntry> {
  return {
    asset_id: assetId,
    kind,
    role: kind === "audio" ? "explanation_audio" : "diagram",
    mime,
    sha256: await sha256Hex(bytes),
    bytes: bytes.byteLength,
    alt_text: kind === "audio" ? "" : "آدھا دائرہ",
    lesson_ids: ["L1"],
  };
}

function deps(over: Partial<LessonMediaDeps> & { calls?: string[] } = {}): LessonMediaDeps {
  const calls = over.calls ?? [];
  return {
    local: async () => [],
    online: () => true,
    remoteList: async () => {
      calls.push("list");
      return { lesson_id: "L1", media: [] };
    },
    remoteBytes: async (id) => {
      calls.push(`bytes:${id}`);
      throw new Error("not served");
    },
    sha256Hex: (b) => sha256Hex(b),
    ...over,
  };
}

describe("lesson media", () => {
  it("plays from this phone with no network, and asks the network nothing", async () => {
    const calls: string[] = [];
    const saved = [await pin("audio-1", MP3, "audio", "audio/mpeg"), await pin("d-1", SVG)];
    const out = await resolveLessonMedia({ lessonId: "L1" }, deps({ calls, local: async () => saved, online: () => false }));
    expect(out.map((m) => [m.assetId, m.role, m.source])).toEqual([
      ["d-1", "diagram", "phone"],
      ["audio-1", "explanation_audio", "phone"],
    ]);
    expect(out[0]!.alt).toBe("Half of a circle");
    expect(calls).toEqual([]);
  });

  it("online, fetches only what the phone is missing (a lite package's audio)", async () => {
    const calls: string[] = [];
    const saved = [await pin("d-1", SVG)];
    const list = { lesson_id: "L1", media: [await entry("d-1", SVG), await entry("audio-1", MP3, "audio", "audio/mpeg")] };
    const out = await resolveLessonMedia(
      { lessonId: "L1", locale: "ur" },
      deps({ calls, local: async () => saved, remoteList: async () => list, remoteBytes: async (id) => (calls.push(id), MP3) }),
    );
    expect(out.map((m) => [m.assetId, m.source])).toEqual([
      ["d-1", "phone"],
      ["audio-1", "network"],
    ]);
    expect(calls).toEqual(["audio-1"]); // the diagram on the phone was not downloaded again
  });

  it("drops bytes that do not match the listed hash, and keeps the rest", async () => {
    const list = { lesson_id: "L1", media: [await entry("d-1", SVG), await entry("d-2", SVG)] };
    const out = await resolveLessonMedia(
      { lessonId: "L1" },
      deps({ remoteList: async () => list, remoteBytes: async (id) => (id === "d-1" ? enc.encode("<svg>tampered</svg>") : SVG) }),
    );
    expect(out.map((m) => m.assetId)).toEqual(["d-2"]);
  });

  it("finds the lesson by objective online and still prefers the phone's copy", async () => {
    const calls: string[] = [];
    const seen: string[] = [];
    const saved = [await pin("d-1", SVG)];
    const out = await resolveLessonMedia(
      { objectiveCode: "MATH-G4-FR-01" },
      deps({
        calls,
        local: async (id) => (seen.push(id), saved),
        remoteList: async (q) => (calls.push(`list:${q.objectiveCode}`), { lesson_id: "L1", media: [await entry("d-1", SVG)] }),
      }),
    );
    expect(seen).toEqual(["L1"]);
    expect(calls).toEqual(["list:MATH-G4-FR-01"]);
    expect(out.map((m) => m.source)).toEqual(["phone"]);
  });

  it("falls back to what is saved when the network fails, and to nothing without either", async () => {
    const saved = [await pin("d-1", SVG)];
    const failing = async () => Promise.reject(Object.assign(new Error("offline"), { status: 0 }));
    expect((await resolveLessonMedia({ lessonId: "L1" }, deps({ local: async () => saved, remoteList: failing }))).length).toBe(1);
    expect(await resolveLessonMedia({ objectiveCode: "X" }, deps({ online: () => false }))).toEqual([]);
    expect(await resolveLessonMedia({ lessonId: "L1" }, deps({ local: failing, online: () => false }))).toEqual([]);
  });

  it("renders only images and audio", () => {
    expect(playableMime("image/svg+xml")).toBe(true);
    expect(playableMime("audio/mpeg")).toBe(true);
    expect(playableMime("text/html")).toBe(false);
    expect(playableMime("application/javascript")).toBe(false);
  });

  it("asks the server by lesson id, else by objective", () => {
    expect(lessonMediaPath({ lessonId: "L 1", locale: "ur" })).toBe("/v1/offline/curriculum/lesson-media?lesson_id=L+1&locale=ur");
    expect(lessonMediaPath({ objectiveCode: "MATH-G4" })).toBe("/v1/offline/curriculum/lesson-media?objective_code=MATH-G4");
  });
});
