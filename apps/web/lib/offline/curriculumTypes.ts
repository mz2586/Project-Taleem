// Curriculum package types. Mirrors packages/contracts/offline.openapi.yaml (CurriculumPackage*).
//
// A curriculum package is every PUBLISHED lesson of one (pack, grade, subject, locale) — each pinned
// by the content_hash of its own signed lesson package — plus the registered, scan-clean media those
// lessons use (diagrams; the locale's recorded explanation audio), each pinned by SHA-256. C0
// curriculum only: no child data lives in any of these records.

export interface CurriculumPackageKey {
  pack: string;
  grade: string;
  subject: string;
  locale: string;
}

export interface CurriculumTotals {
  lesson_count: number;
  media_count: number;
  lesson_bytes: number;
  visual_bytes: number;
  audio_bytes: number;
  media_bytes: number;
  total_bytes: number;
  /** Everything except recorded audio — the default on a Save-Data connection. */
  lite_bytes: number;
}

export interface CurriculumPackageSummary extends CurriculumPackageKey {
  package_id: string;
  subject_title?: Record<string, string>;
  content_hash: string;
  release: number | null;
  totals: CurriculumTotals;
}

export interface CurriculumLessonEntry {
  lesson_id: string;
  package_id: string;
  content_hash: string;
  bytes: number;
  objective_code: string;
  lesson_version: number | null;
}

export interface CurriculumMediaEntry {
  asset_id: string;
  kind: "svg" | "diagram" | "image" | "audio";
  role: "diagram" | "explanation_audio";
  mime: string;
  sha256: string;
  bytes: number;
  alt_text: string;
  lesson_ids: string[];
}

export interface CurriculumDelta {
  since: number;
  added: string[];
  changed: string[];
  removed: string[];
  bytes: number;
}

export interface CurriculumManifest extends CurriculumPackageKey {
  package_id: string;
  subject_title?: Record<string, string>;
  /** The release number as a string (this is what is signed). */
  version: string;
  release: number;
  /** SHA-256 of canonical {package_id, lessons, media}. */
  content_hash: string;
  lessons: CurriculumLessonEntry[];
  media: CurriculumMediaEntry[];
  totals: CurriculumTotals;
  excluded_media: number;
  created_at_ms: number;
  signature: string;
  signing_key_id: string;
  delta: CurriculumDelta | null;
}

// "downloading" — started or interrupted: resumable, never offered as usable
// "ready"       — every wanted entry of `release` is on the device and verified
export type CurriculumInstallState = "downloading" | "ready";

export interface StoredLessonPin {
  lesson_id: string;
  content_hash: string;
  bytes: number;
}

export interface StoredMediaPin {
  asset_id: string;
  sha256: string;
  bytes: number;
  kind: string;
  mime: string;
  alt_text: string;
  lesson_ids: string[];
}

export interface StoredCurriculumPackage extends CurriculumPackageKey {
  package_id: string;
  subject_title?: Record<string, string>;
  state: CurriculumInstallState;
  /** The release fully installed (null until a first install completes). */
  release: number | null;
  content_hash: string | null;
  /** The release being installed while `state` is "downloading" (equals `release` when ready). */
  target_release: number;
  target_hash: string;
  /** Lite: recorded audio skipped (diagrams kept). */
  lite: boolean;
  /** What this package pins: the target release's entries (minus audio when lite). */
  lessons: StoredLessonPin[];
  media: StoredMediaPin[];
  total_bytes: number;
  installed_at: number | null;
  last_used_at: number;
}

export interface StoredMedia {
  sha256: string;
  mime: string;
  bytes: Uint8Array;
  size: number;
}

// Resume state of one partially downloaded asset. Chunks are stored under `${sha256}:${index}`.
export interface MediaChunkState {
  sha256: string;
  asset_id: string;
  size: number;
  received: number;
  chunks: number;
}
