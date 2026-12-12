// A lesson's diagrams and recorded explanation audio — from this phone first, the network second
// (OFFLINE_SYNC_SPEC.md §8.1; contract GET /v1/offline/curriculum/lesson-media).
//
// A saved subject package holds every verified media asset its lessons use (IndexedDB, hash-checked
// when it was installed). A lesson player asks here for one lesson's media:
//   1. what is on this phone is used as it is — offline it is all there is, and online it saves
//      the child's data on a slow or metered connection;
//   2. online, the server's list for the lesson fills in anything missing (a lesson not saved, or a
//      "lite" package without audio). Fetched bytes must hash to the listed sha256 or are dropped —
//      the same integrity rule as an install; nothing fetched is stored (saving is the packages
//      screen's job, with its quota and signature checks).
// No network, nothing saved: an empty list — the lesson plays from its text, as before.
//
// Pure apart from the injected dependencies (tested with fakes).

import type { CurriculumMediaEntry, StoredMedia, StoredMediaPin } from "../offline/curriculumTypes";

export type MediaRole = "diagram" | "explanation_audio";

export interface PlayableMedia {
  assetId: string;
  role: MediaRole;
  mime: string;
  /** The text alternative in the package locale (empty for audio). */
  alt: string;
  sha256: string;
  data: Uint8Array;
  /** Where the bytes came from: this phone (a saved package) or the network. */
  source: "phone" | "network";
}

export interface LessonMediaQuery {
  /** The lesson id (the offline player knows it). */
  lessonId?: string | null;
  /** The objective the online player teaches (the server finds its lesson). */
  objectiveCode?: string | null;
  locale?: string | null;
}

export interface LessonMediaList {
  lesson_id: string;
  media: CurriculumMediaEntry[];
}

export interface LessonMediaDeps {
  /** Verified media saved on this phone for a lesson (CurriculumPackageManager.mediaForLesson). */
  local: (lessonId: string) => Promise<Array<StoredMediaPin & { data: StoredMedia }>>;
  online: () => boolean;
  remoteList: (query: LessonMediaQuery) => Promise<LessonMediaList>;
  remoteBytes: (assetId: string) => Promise<Uint8Array>;
  sha256Hex: (bytes: Uint8Array) => Promise<string>;
}

function roleOf(kind: string, role?: string): MediaRole {
  if (role === "diagram" || role === "explanation_audio") return role;
  return kind === "audio" ? "explanation_audio" : "diagram";
}

/** Only kinds a lesson player renders: images (incl. SVG) and audio. */
export function playableMime(mime: string): boolean {
  return /^image\/(svg\+xml|png|jpeg|webp|gif)$/.test(mime) || /^audio\/[a-z0-9.+-]+$/.test(mime);
}

/** Diagrams first, then audio; stable by asset id. */
function ordered(list: PlayableMedia[]): PlayableMedia[] {
  return [...list].sort((a, b) => (a.role === b.role ? (a.assetId < b.assetId ? -1 : 1) : a.role === "diagram" ? -1 : 1));
}

async function fromPhone(deps: LessonMediaDeps, lessonId: string): Promise<PlayableMedia[]> {
  try {
    return (await deps.local(lessonId))
      .filter((m) => playableMime(m.mime || m.data.mime))
      .map((m) => ({
        assetId: m.asset_id,
        role: roleOf(m.kind),
        mime: m.mime || m.data.mime,
        alt: m.alt_text,
        sha256: m.sha256,
        data: m.data.bytes,
        source: "phone" as const,
      }));
  } catch {
    return [];
  }
}

export async function resolveLessonMedia(query: LessonMediaQuery, deps: LessonMediaDeps): Promise<PlayableMedia[]> {
  const known = query.lessonId ? query.lessonId : null;
  let saved = known ? await fromPhone(deps, known) : [];
  if (!deps.online()) return ordered(saved);
  let list: LessonMediaList;
  try {
    list = await deps.remoteList(query);
  } catch {
    return ordered(saved); // offline after all, or the lesson has no packaged media
  }
  if (!known && list.lesson_id) saved = await fromPhone(deps, list.lesson_id);
  const have = new Set(saved.map((m) => m.sha256));
  const out = [...saved];
  for (const entry of list.media) {
    if (have.has(entry.sha256) || !playableMime(entry.mime)) continue;
    try {
      const data = await deps.remoteBytes(entry.asset_id);
      if ((await deps.sha256Hex(data)) !== entry.sha256) continue; // not what the server listed: dropped
      have.add(entry.sha256);
      out.push({
        assetId: entry.asset_id,
        role: roleOf(entry.kind, entry.role),
        mime: entry.mime,
        alt: entry.alt_text,
        sha256: entry.sha256,
        data,
        source: "network",
      });
    } catch {
      // one asset failing never hides the others
    }
  }
  return ordered(out);
}
