// Grade / subject packages for offline learning — the HTTP wiring and the chooser's view model.
//
// The manager (lib/offline/curriculumPackages.ts) does the work: verified, resumable, quota-checked
// installs. This module (1) talks to /v1/offline/curriculum with the learner's session, and (2)
// turns the server's package index + this phone's records into what /student/offline/packages
// shows: grades → subjects, each with its size (full and lite), state and the action on offer.
// The view model is pure and tested.

import type { MessageKey } from "../i18n/messages";
import type {
  CurriculumApi,
  CurriculumManifest,
  CurriculumPackageKey,
  CurriculumPackageSummary,
  StoredCurriculumPackage,
} from "../offline";
import { DownloadAbortedError, IntegrityError, packageKeyId, QuotaExceededError, SignatureError } from "../offline";
import { currentAccessToken, withSession } from "../session/store";
import { API_BASE } from "./config";
import { ApiError } from "./types";

// ---- HTTP --------------------------------------------------------------------------------------

async function get(path: string): Promise<Response> {
  const token = currentAccessToken();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      headers: token ? { authorization: `Bearer ${token}` } : {},
    });
  } catch {
    throw new ApiError(0, { code: "OFFLINE", detail: "network unavailable" });
  }
  if (!res.ok) {
    let problem: Record<string, unknown> = { code: res.statusText, status: res.status };
    try {
      problem = { ...(await res.json()), status: res.status };
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, problem);
  }
  return res;
}

const seg = encodeURIComponent;

export function manifestPath(key: CurriculumPackageKey, since?: number): string {
  const base = `/v1/offline/curriculum/${seg(key.pack)}/${seg(key.grade)}/${seg(key.subject)}/${seg(key.locale)}`;
  return since !== undefined && since > 0 ? `${base}?since=${since}` : base;
}

export function mediaChunkPath(assetId: string, offset: number, length: number): string {
  return `/v1/offline/curriculum/media/${seg(assetId)}?offset=${offset}&length=${length}`;
}

export const curriculumHttp: CurriculumApi & { index: () => Promise<{ packages: CurriculumPackageSummary[] }> } = {
  index: () => withSession(async () => (await (await get("/v1/offline/curriculum")).json()) as { packages: CurriculumPackageSummary[] }),
  manifest: (key, since) => withSession(async () => (await (await get(manifestPath(key, since))).json()) as CurriculumManifest),
  mediaChunk: (assetId, offset, length) =>
    withSession(async () => new Uint8Array(await (await get(mediaChunkPath(assetId, offset, length))).arrayBuffer())),
};

/** The media one lesson ships, by lesson id or (the online player) by objective code. */
export function lessonMediaPath(query: { lessonId?: string | null; objectiveCode?: string | null; locale?: string | null }): string {
  const params = new URLSearchParams();
  if (query.lessonId) params.set("lesson_id", query.lessonId);
  else if (query.objectiveCode) params.set("objective_code", query.objectiveCode);
  if (query.locale) params.set("locale", query.locale);
  return `/v1/offline/curriculum/lesson-media?${params.toString()}`;
}

export const lessonMediaHttp = {
  list: (query: { lessonId?: string | null; objectiveCode?: string | null; locale?: string | null }) =>
    withSession(async () => (await (await get(lessonMediaPath(query))).json()) as { lesson_id: string; media: CurriculumManifest["media"] }),
  bytes: (assetId: string) =>
    withSession(async () => new Uint8Array(await (await get(`/v1/offline/curriculum/media/${seg(assetId)}`)).arrayBuffer())),
};

// ---- failures ----------------------------------------------------------------------------------

export type PackageFailure = "signature" | "integrity" | "storage" | "offline" | "gone" | "paused" | "error";

export function classifyPackageError(error: unknown): PackageFailure {
  if (error instanceof DownloadAbortedError) return "paused";
  if (error instanceof SignatureError) return "signature";
  if (error instanceof IntegrityError) return "integrity";
  if (error instanceof QuotaExceededError) return "storage";
  const status = (error as { status?: unknown } | null)?.status;
  if (status === 0) return "offline";
  if (status === 404) return "gone";
  return "error";
}

export const PACKAGE_FAILURE_COPY: Record<PackageFailure, MessageKey> = {
  signature: "offlinePackages.failed.signature",
  integrity: "offlinePackages.failed.integrity",
  storage: "offlinePackages.failed.storage",
  offline: "offlinePackages.failed.offline",
  gone: "offlinePackages.failed.gone",
  paused: "offlinePackages.failed.paused",
  error: "offlinePackages.failed.error",
};

// ---- view model --------------------------------------------------------------------------------

export type Activity =
  | { kind: "idle" }
  | { kind: "downloading"; fraction: number }
  | { kind: "failed"; reason: PackageFailure };

export type PackageStatus =
  | { kind: "available" }
  | { kind: "downloading"; fraction: number }
  | { kind: "interrupted" }
  | { kind: "installed"; updateAvailable: boolean; lite: boolean }
  | { kind: "failed"; reason: PackageFailure; installed: boolean };

export interface PackageRow {
  id: string;
  key: CurriculumPackageKey;
  subjectTitle: Record<string, string>;
  totalBytes: number;
  liteBytes: number;
  audioBytes: number;
  lessonCount: number;
  installedBytes: number;
  status: PackageStatus;
}

export interface GradeGroup {
  grade: string;
  rows: PackageRow[];
}

export interface PackagesModel {
  grades: GradeGroup[];
  /** Packages on this phone that the server no longer lists (still usable offline; removable). */
  orphans: StoredCurriculumPackage[];
  installedBytes: number;
}

/** "KG" < "G1" < … < "G10" < anything else (alphabetical). */
export function gradeOrder(grade: string): number {
  if (/^kg$/i.test(grade)) return 0;
  const m = /^g(\d{1,2})$/i.exec(grade);
  return m ? Number(m[1]) + 1 : 100;
}

export function gradeNumber(grade: string): number | null {
  const m = /^g(\d{1,2})$/i.exec(grade);
  return m ? Number(m[1]) : null;
}

function statusOf(summary: CurriculumPackageSummary | undefined, rec: StoredCurriculumPackage | undefined, activity: Activity | undefined): PackageStatus {
  const installed = rec?.state === "ready";
  if (activity?.kind === "downloading") return { kind: "downloading", fraction: activity.fraction };
  if (activity?.kind === "failed") return { kind: "failed", reason: activity.reason, installed };
  if (rec?.state === "downloading") return { kind: "interrupted" };
  if (rec && installed) {
    const updateAvailable = summary !== undefined && summary.content_hash !== rec.content_hash;
    return { kind: "installed", updateAvailable, lite: rec.lite };
  }
  return { kind: "available" };
}

/**
 * The chooser's model: rows for the given locale (the learner's language of instruction), grouped
 * by grade (KG first) and sorted by subject; installed packages of any locale also appear.
 */
export function packagesModel(input: {
  index: CurriculumPackageSummary[];
  installed: StoredCurriculumPackage[];
  activity: Record<string, Activity>;
  locale: string;
}): PackagesModel {
  const byId = new Map(input.installed.map((r) => [packageKeyId(r), r] as const));
  const listed = new Set<string>();
  const rows: PackageRow[] = [];
  for (const s of input.index) {
    const id = packageKeyId(s);
    listed.add(id);
    const rec = byId.get(id);
    if (s.locale !== input.locale && !rec) continue;
    rows.push({
      id,
      key: { pack: s.pack, grade: s.grade, subject: s.subject, locale: s.locale },
      subjectTitle: s.subject_title ?? {},
      totalBytes: s.totals.total_bytes,
      liteBytes: s.totals.lite_bytes,
      audioBytes: s.totals.audio_bytes,
      lessonCount: s.totals.lesson_count,
      installedBytes: rec?.state === "ready" ? rec.total_bytes : 0,
      status: statusOf(s, rec, input.activity[id]),
    });
  }
  const groups = new Map<string, PackageRow[]>();
  for (const row of rows) {
    const list = groups.get(row.key.grade) ?? [];
    list.push(row);
    groups.set(row.key.grade, list);
  }
  const grades = [...groups.entries()]
    .sort(([a], [b]) => gradeOrder(a) - gradeOrder(b) || (a < b ? -1 : a > b ? 1 : 0))
    .map(([grade, list]) => ({
      grade,
      rows: list.sort((x, y) => (x.key.subject < y.key.subject ? -1 : x.key.subject > y.key.subject ? 1 : x.key.locale < y.key.locale ? -1 : 1)),
    }));
  const orphans = input.installed.filter((r) => !listed.has(packageKeyId(r)));
  const installedBytes = input.installed.filter((r) => r.state === "ready").reduce((n, r) => n + r.total_bytes, 0);
  return { grades, orphans, installedBytes };
}

/** Lite by default on a Save-Data connection (audio is most of a package's size). */
export function preferLite(nav: { connection?: { saveData?: boolean } } | undefined = typeof navigator !== "undefined" ? (navigator as { connection?: { saveData?: boolean } }) : undefined): boolean {
  return nav?.connection?.saveData === true;
}

/** Does a package of `bytes` fit in the space left? null = unknown (the browser decides). */
export function fitsOnPhone(bytes: number, free: number | null): boolean | null {
  return free === null ? null : bytes <= free;
}
