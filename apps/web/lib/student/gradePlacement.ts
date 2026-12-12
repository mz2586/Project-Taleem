// Grade placement on the student screens — "Find your level". Pure; tested.
//
// Contract: packages/contracts/learning.openapi.yaml (`GradePlacementView`). The server runs the
// whole placement (which subject, which question, when to stop, the grade and unit, the path seed);
// this module only decides what the child (and a grown-up helping) sees:
//
// - before a placement: the choice of who answers — the child alone (`standard`), or a grown-up
//   helping (`early_years`: read aloud, tap to answer, never written). A mode the server cannot
//   offer (no askable item) is not shown;
// - a question: the subject, "question n of up to max", the prompt in the interface language when
//   authored, and never right or wrong;
// - the result: per subject, the grade to start in (the pack's grade, labelled from the server's
//   `grade_title`), where to start (a lesson link), units that can be skipped, and ideas to look at
//   again first. Grade keys are never interpreted here: labels come from the server or the key.

import { SUPPORTED_LOCALES, type Locale } from "../i18n/config";
import type { MessageKey } from "../i18n/messages";
import { lessonHref } from "./chosenLesson";
import type { InteractiveItem } from "./itemAnswer";

export type GradePlacementStatus = "unavailable" | "not_started" | "in_progress" | "completed";
export type GradePlacementMode = "standard" | "early_years";

export interface GradePlacementItemWire {
  item_ref: string;
  subject_key: string;
  kind?: string;
  left_count?: number;
  prompt: Record<string, string>;
  options: string[];
  read_aloud: boolean;
  position: number;
  max_items: number;
}

export interface GradePlacementSubjectWire {
  subject_key: string;
  done: boolean;
  items_used: number;
  max_items: number;
  stop_reason?: string | null;
  grade_key?: string | null;
  unit_key?: string | null;
  confidence?: number;
}

export interface GradePlacementStepWire {
  kind: "lesson";
  reason: "placement" | "remediation";
  grade_key: string;
  unit_key: string;
  lesson_id: string | null;
  objective_code: string | null;
  title: Record<string, string>;
}

export interface GradePlacementSeedWire {
  subject_key: string;
  grade_key: string | null;
  grade: number | string | null;
  grade_title: Record<string, string>;
  start: GradePlacementStepWire | null;
  placed_out: string[];
  remediation: GradePlacementStepWire[];
}

export interface GradePlacementWire {
  student_ref: string;
  status: GradePlacementStatus;
  pack_id: string;
  grade_order: string[];
  modes_available: GradePlacementMode[];
  /** Subject key -> localized subject name. */
  subject_titles: Record<string, Record<string, string>>;
  placement_id: string | null;
  mode: GradePlacementMode | null;
  assisted: boolean;
  current_subject: string | null;
  next_item: GradePlacementItemWire | null;
  subjects: GradePlacementSubjectWire[];
  path_seed: GradePlacementSeedWire[];
  duplicate?: boolean;
  resumed?: boolean;
}

export const GRADE_PLACEMENT_HREF = "/student/placement/grade";
/** At or above this confidence the result is described as clear; below it, "your teacher will check". */
export const CLEAR_CONFIDENCE = 0.6;

// ---- localized text -----------------------------------------------------------------------------

export interface Localized {
  text: string;
  /** The text's own language (null when unknown, e.g. a bare key). */
  locale: Locale | null;
}

function known(lang: string): Locale | null {
  return (SUPPORTED_LOCALES as readonly string[]).includes(lang) ? (lang as Locale) : null;
}

/** The interface language when authored, else the first authored text, else `fallback`. */
export function localized(texts: Record<string, string> | null | undefined, locale: Locale, fallback = ""): Localized {
  const own = texts?.[locale];
  if (own && own.trim()) return { text: own, locale };
  for (const [lang, text] of Object.entries(texts ?? {})) {
    if (text && text.trim()) return { text, locale: known(lang) };
  }
  return { text: fallback, locale: null };
}

/** A subject's name in the interface language when authored, else its key. */
export function subjectName(wire: GradePlacementWire, subjectKey: string, locale: Locale): Localized {
  return localized(wire.subject_titles?.[subjectKey], locale, subjectKey);
}

// ---- screens ------------------------------------------------------------------------------------

export interface ModeChoice {
  mode: GradePlacementMode;
  label: MessageKey;
  hint: MessageKey;
  /** The body to send to start: early years always has a grown-up helping. */
  body: { mode: GradePlacementMode; assisted: boolean };
}

export interface GradePlacementQuestion {
  itemRef: string;
  subjectKey: string;
  subject: Localized;
  prompt: string;
  promptLocale: Locale | null;
  options: Array<{ index: number; label: string }>;
  interaction?: InteractiveItem & { item_ref: string };
  readAloud: boolean;
  /** Early years: remind the grown-up to read aloud and let the child tap. */
  assisted: boolean;
  number: number;
  max: number;
}

export interface SubjectResult {
  subjectKey: string;
  subject: Localized;
  /** Null when the subject could not be placed (no askable item). */
  grade: Localized | null;
  clear: boolean;
  startHref: string | null;
  startTitle: Localized | null;
  placedOut: number;
  revisit: Array<{ title: Localized; href: string }>;
}

export type GradePlacementScreen =
  | { kind: "unavailable" }
  | { kind: "choose"; choices: ModeChoice[] }
  | { kind: "question"; question: GradePlacementQuestion }
  | { kind: "done"; results: SubjectResult[] };

const MODE_COPY: Record<GradePlacementMode, { label: MessageKey; hint: MessageKey }> = {
  standard: { label: "gradePlacement.modeStandard", hint: "gradePlacement.modeStandardHint" },
  early_years: { label: "gradePlacement.modeEarlyYears", hint: "gradePlacement.modeEarlyYearsHint" },
};

export function modeChoices(wire: GradePlacementWire): ModeChoice[] {
  const order: GradePlacementMode[] = ["standard", "early_years"];
  return order
    .filter((m) => wire.modes_available.includes(m))
    .map((mode) => ({ mode, ...MODE_COPY[mode], body: { mode, assisted: mode === "early_years" } }));
}

function stepHref(step: GradePlacementStepWire | null): string | null {
  if (!step || !step.objective_code) return null;
  return lessonHref(step.objective_code);
}

export function subjectResults(wire: GradePlacementWire, locale: Locale): SubjectResult[] {
  const seeds = new Map(wire.path_seed.map((s) => [s.subject_key, s]));
  return wire.subjects.map((subject) => {
    const seed = seeds.get(subject.subject_key);
    const gradeKey = seed?.grade_key ?? subject.grade_key ?? null;
    return {
      subjectKey: subject.subject_key,
      subject: subjectName(wire, subject.subject_key, locale),
      grade: gradeKey ? localized(seed?.grade_title, locale, gradeKey) : null,
      clear: (subject.confidence ?? 0) >= CLEAR_CONFIDENCE,
      startHref: stepHref(seed?.start ?? null),
      startTitle: seed?.start ? localized(seed.start.title, locale) : null,
      placedOut: seed?.placed_out.length ?? 0,
      revisit: (seed?.remediation ?? [])
        .map((step) => ({ title: localized(step.title, locale, step.objective_code ?? ""), href: stepHref(step) }))
        .filter((r): r is { title: Localized; href: string } => r.href !== null),
    };
  });
}

export function gradePlacementScreen(wire: GradePlacementWire, locale: Locale): GradePlacementScreen {
  if (wire.status === "completed") return { kind: "done", results: subjectResults(wire, locale) };
  if (wire.status === "not_started") {
    const choices = modeChoices(wire);
    return choices.length ? { kind: "choose", choices } : { kind: "unavailable" };
  }
  const item = wire.next_item;
  if (wire.status === "unavailable" || !item) return { kind: "unavailable" };
  const prompt = localized(item.prompt, locale);
  return {
    kind: "question",
    question: {
      itemRef: item.item_ref,
      subjectKey: item.subject_key,
      subject: subjectName(wire, item.subject_key, locale),
      prompt: prompt.text,
      promptLocale: prompt.locale,
      options: (item.options ?? []).map((label, index) => ({ index, label })),
      ...(item.kind !== undefined && item.kind !== "choose"
        ? {
            interaction: {
              item_ref: item.item_ref,
              options: item.options ?? [],
              kind: item.kind,
              ...(item.left_count !== undefined ? { left_count: item.left_count } : {}),
            },
          }
        : {}),
      readAloud: item.read_aloud,
      assisted: wire.mode === "early_years",
      number: Math.max(1, item.position),
      max: Math.max(item.position, item.max_items),
    },
  };
}
