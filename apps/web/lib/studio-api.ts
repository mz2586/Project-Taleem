// Typed client for the Curriculum Studio API (internal authoring and review tool).
// Mirrors packages/contracts/curriculum-studio.openapi.yaml.
//
// Every call carries the staff member's bearer token (lib/studio/session.ts). The actor's role and
// identity come from that verified token server-side — never from a request body. The old client
// sent `actor_role` in bodies, which the server ignored; that misleading field is gone.
//
// A single-lesson read returns the full content (domain `Lesson` field names), tags, author and
// reviewer subjects, workflow history and an `etag`. Answer keys are included only for review-stage
// roles and the architect (`answer_keys_included`). Content fields stay optional because list and
// mutation responses and older servers may omit them; the UI says so rather than showing blanks.

import { ApiError } from "./student/types";
import { API_BASE } from "./session/config";
import { refreshStaffSession } from "./studio/sessionSignIn";
import { studioSession } from "./studio/session";

export interface GateView {
  gate: string;
  passed: boolean;
  mode?: "auto" | "human" | string;
  /** The certifying reviewer's role and pseudonymous staff id (human gates). */
  reviewer_role?: string;
  reviewer_subject?: string;
  /** Unix seconds. */
  at?: number;
}

/** A localized field as the domain serialises it: `{ text: {locale: string}, audio_ref: {...} }`. */
export interface LocalizedTextView {
  text: Record<string, string>;
  audio_ref?: Record<string, string>;
}

export interface HintView {
  trigger?: string;
  hint: LocalizedTextView;
}

export interface AssessmentItemView {
  item_id: string;
  type?: string;
  objective_ref?: string;
  stem: LocalizedTextView;
  options?: LocalizedTextView[];
  hints?: HintView[];
  explanation?: LocalizedTextView;
  competency?: string;
  /** Present only for reviewer and architect roles on a single-lesson read. */
  answer_key?: Record<string, unknown>;
}

export interface MediaRefView {
  media_id: string;
  kind?: string;
  alt_text?: LocalizedTextView;
}

export interface MisconceptionView {
  misconception: LocalizedTextView;
  correction: LocalizedTextView;
}

export interface RemediationView {
  signal: string;
  remediation_ref: string;
}

export interface AITeachingView {
  learning_goals?: string[];
  teaching_strategy?: string;
  questioning_strategy?: string;
  hint_policy?: string;
  escalation_rules?: string[];
  forbidden_behaviours?: string[];
  misconception_detectors?: string[];
}

export interface WorkedExampleView {
  prompt: LocalizedTextView;
  steps?: LocalizedTextView[];
}

export interface ProvenanceView {
  derivation: string;
  source: string;
  license: string;
  aligned_slo_codes?: string[];
  permission_ref?: string | null;
}

export interface TransitionView {
  from_state: string;
  to_state: string;
  action: string;
  actor_role: string;
  /** Pseudonymous staff id of the actor. */
  actor_subject?: string;
  at: number;
  note?: string;
}

export interface LessonView {
  lesson_id: string;
  title: Record<string, string>;
  grade: string;
  subject: string;
  curriculum_pack?: string;
  instructional_locales?: string[];
  state: string;
  version: number;
  learning_outcomes: string[];
  gates: GateView[];
  title_audio?: Record<string, string>;
  metadata?: { tags?: string[]; author_role?: string; author_subject?: string; languages?: string[] };
  provenance?: ProvenanceView;
  description?: LocalizedTextView;
  teacher_script?: LocalizedTextView;
  student_explanation?: LocalizedTextView;
  summary?: LocalizedTextView;
  revision_notes?: LocalizedTextView;
  parent_notes?: LocalizedTextView;
  mentor_notes?: LocalizedTextView;
  accessibility_notes?: LocalizedTextView;
  worked_examples?: WorkedExampleView[];
  practice_questions?: AssessmentItemView[];
  interactive_activities?: AssessmentItemView[];
  homework?: AssessmentItemView[];
  visual_concepts?: MediaRefView[];
  common_misconceptions?: MisconceptionView[];
  adaptive_remediation?: RemediationView[];
  hints?: HintView[];
  keywords?: string[];
  offline_package?: string;
  ai_teaching_object?: AITeachingView;
  workflow?: { state: string; history: TransitionView[] };
  /** If-Match precondition for PATCH. */
  etag?: string;
  answer_keys_included?: boolean;
}

export interface Finding {
  severity: "blocker" | "major" | "minor" | string;
  message: string;
  field: string;
}

export interface ValidationResult {
  ok: boolean;
  structural: Finding[];
  gates: { gate: string; passed: boolean; findings: string[] }[];
}

export interface VersionView {
  version: number;
  content_hash: string;
  change_summary: string;
  author_role: string;
  created_at?: number;
}

/** One published version with the lesson body as published (for diffing). */
export interface VersionWithBody extends VersionView {
  body: Record<string, unknown>;
  answer_keys_included?: boolean;
}

/** The localized draft fields PATCH accepts, as `{locale: text}` maps merged per locale. */
export const PATCHABLE_LOCALIZED = [
  "title",
  "description",
  "teacher_script",
  "student_explanation",
  "summary",
  "revision_notes",
  "parent_notes",
  "mentor_notes",
  "accessibility_notes",
] as const;
export type PatchableLocalized = (typeof PATCHABLE_LOCALIZED)[number];

/** LessonPatchIn: partial; omitted fields unchanged; an empty string removes that locale. */
export type LessonPatchIn = Partial<Record<PatchableLocalized, Record<string, string>>> & {
  learning_outcomes?: string[];
  keywords?: string[];
  offline_package?: string;
  /** Recorded-audio refs per localized field: `{field: {locale: storage_key}}`; "" removes one. */
  audio?: Partial<Record<PatchableLocalized, Record<string, string>>>;
  ai_teaching?: AITeachingPatchIn;
};

/** The AI teaching object fields the draft editor sets (AITeachingPatchIn; omitted = unchanged). */
export interface AITeachingPatchIn {
  learning_goals?: string[];
  teaching_strategy?: string;
  questioning_strategy?: string;
  hint_policy?: string;
  escalation_rules?: string[];
  forbidden_behaviours?: string[];
  misconception_detectors?: string[];
}

/** A draft's list sections, edited one entry at a time (add / replace / remove). */
export const SECTIONS = [
  "visual_concepts",
  "interactive_activities",
  "practice_questions",
  "homework",
  "hints",
  "common_misconceptions",
  "adaptive_remediation",
  "worked_examples",
] as const;
export type Section = (typeof SECTIONS)[number];
export const ITEM_SECTIONS = ["interactive_activities", "practice_questions", "homework"] as const;
export type ItemSection = (typeof ITEM_SECTIONS)[number];

type Loc = Record<string, string>;

/** ItemIn: one assessment item. On replace, omitting `answer_key` keeps the stored key. */
export interface ItemIn {
  item_id?: string;
  type: string;
  objective_ref: string;
  competency?: string;
  stem: Loc;
  options?: Loc[];
  answer_key?: Record<string, unknown>;
  accepted_variants?: string[];
  hints?: { trigger?: string; hint: Loc }[];
  explanation?: Loc;
}
export interface VisualIn {
  media_id: string;
  alt_text?: Loc;
}
export interface HintIn {
  trigger?: string;
  hint: Loc;
}
export interface MisconceptionIn {
  misconception: Loc;
  correction: Loc;
}
export interface RemediationIn {
  signal: string;
  remediation_ref: string;
}
export interface WorkedExampleIn {
  prompt: Loc;
  steps?: Loc[];
}
export type SectionEntryIn = ItemIn | VisualIn | HintIn | MisconceptionIn | RemediationIn | WorkedExampleIn;

export interface MediaIn {
  kind: "svg" | "diagram" | "image" | "audio";
  mime: string;
  content_base64: string;
  origin: "authored" | "cc0" | "licensed";
  license: string;
  alt_text?: Loc;
  pack?: string;
}

export interface MediaAsset {
  id: string;
  kind: string;
  storage_key: string;
  mime: string;
  scan_status: string;
  scan_reasons?: string[];
  alt_text?: Loc;
}

export interface PackLocale {
  tag: string;
  name: string;
  direction: "ltr" | "rtl";
}

export interface CurriculumPackSummary {
  pack_id: string;
  version: string;
  country: string;
  education_system: string;
  language_of_instruction: string;
  instructional_locales: string[];
  locales: PackLocale[];
}

export interface LessonDraftIn {
  lesson_id: string;
  /** Title keyed by locale; every key must be a locale of the lesson's pack. */
  title: Record<string, string>;
  grade: string;
  subject: string;
  curriculum_pack?: string;
  instructional_locales?: string[];
  learning_outcomes: string[];
  provenance?: { aligned_slo_codes: string[] };
}

async function send(path: string, init?: RequestInit, retried = false): Promise<Response> {
  const token = studioSession.token();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        "content-type": "application/json",
        ...(token ? { authorization: `Bearer ${token}` } : {}),
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new ApiError(0, { code: "OFFLINE", detail: "network unavailable" });
  }
  if (!res.ok) {
    let problem: Record<string, unknown> = { code: res.statusText };
    try {
      problem = (await res.json()) as Record<string, unknown>;
    } catch {
      /* non-JSON error body */
    }
    if (res.status === 401) {
      // Expired access token: rotate once through the staff refresh token, then retry. If the
      // session is over (revoked, suspended, idle-expired) refreshStaffSession signs the tab out.
      if (!retried && (await refreshStaffSession())) return send(path, init, true);
      studioSession.clear();
    }
    throw new ApiError(res.status, { ...problem, status: res.status });
  }
  return res;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  return (await (await send(path, init)).json()) as T;
}

/** The authenticated Studio request helper, for sibling Studio clients (lib/studio/transcriptReview.ts). */
export const studioRequest = req;

const post = <T>(path: string, body: unknown = {}): Promise<T> =>
  req<T>(path, { method: "POST", body: JSON.stringify(body) });

export const studioApi = {
  packs: () => req<{ packs: CurriculumPackSummary[] }>("/v1/studio/curriculum-packs"),
  hierarchy: (pack?: string) =>
    req<{ system: string; grades: string[]; subjects_by_grade: Record<string, string[]> }>(
      `/v1/studio/hierarchy${pack ? `?pack=${encodeURIComponent(pack)}` : ""}`,
    ),
  list: () => req<{ lessons: LessonView[] }>("/v1/studio/lessons"),
  get: (id: string) => req<LessonView>(`/v1/studio/lessons/${encodeURIComponent(id)}`),
  version: (id: string, version: number) =>
    req<VersionWithBody>(`/v1/studio/lessons/${encodeURIComponent(id)}/versions/${version}`),
  /** Edit a draft. `etag` is the lesson's current ETag; a 412 means someone changed it since. */
  patch: (id: string, body: LessonPatchIn, etag: string) =>
    req<LessonView>(`/v1/studio/lessons/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
      headers: { "if-match": etag },
    }),
  /** Section edits: guarded by If-Match like `patch`; the response carries the new etag. */
  addEntry: (id: string, section: Section, body: SectionEntryIn, etag: string) =>
    req<LessonView>(`/v1/studio/lessons/${encodeURIComponent(id)}/sections/${section}`, {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "if-match": etag },
    }),
  replaceEntry: (id: string, section: Section, index: number, body: SectionEntryIn, etag: string) =>
    req<LessonView>(`/v1/studio/lessons/${encodeURIComponent(id)}/sections/${section}/${index}`, {
      method: "PUT",
      body: JSON.stringify(body),
      headers: { "if-match": etag },
    }),
  removeEntry: (id: string, section: Section, index: number, etag: string) =>
    req<LessonView>(`/v1/studio/lessons/${encodeURIComponent(id)}/sections/${section}/${index}`, {
      method: "DELETE",
      headers: { "if-match": etag },
    }),
  /** Register a diagram or recording (scanned server-side; the same bytes register once). */
  registerMedia: (body: MediaIn) => post<MediaAsset>("/v1/studio/media", body),
  /** The bytes of a clean registered asset (flagged or unknown: 404), for the draft diagram preview. */
  mediaContent: async (assetId: string): Promise<{ mime: string; data: Uint8Array }> => {
    const res = await send(`/v1/studio/media/${encodeURIComponent(assetId)}/content`);
    return { mime: res.headers.get("content-type") ?? "", data: new Uint8Array(await res.arrayBuffer()) };
  },
  versions: (id: string) => req<{ versions: VersionView[] }>(`/v1/studio/lessons/${encodeURIComponent(id)}/versions`),
  create: (body: LessonDraftIn) => post<LessonView>("/v1/studio/lessons", body),
  validate: (id: string) => post<ValidationResult>(`/v1/studio/lessons/${encodeURIComponent(id)}:validate`),
  submit: (id: string, note: string) => post<LessonView>(`/v1/studio/lessons/${encodeURIComponent(id)}:submit`, { note }),
  review: (id: string, action: "approve" | "request_changes", note: string) =>
    post<LessonView>(`/v1/studio/lessons/${encodeURIComponent(id)}:review`, { action, note }),
  publish: (id: string, changeSummary: string) =>
    post<LessonView>(`/v1/studio/lessons/${encodeURIComponent(id)}:publish`, { change_summary: changeSummary }),
  rollback: (id: string, targetVersion: number, note: string) =>
    post<LessonView>(`/v1/studio/lessons/${encodeURIComponent(id)}:rollback`, {
      target_version: targetVersion,
      note,
    }),
};
