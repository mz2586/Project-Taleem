// Completing a draft: the author's forms for a lesson's list sections (diagrams, activities,
// practice questions, homework, hints, misconceptions, remediation routes, worked examples) and its
// remaining details (keywords, offline package, AI teaching object, recorded audio), and the request
// bodies they become. Pure; unit-tested.
//
// Items are written in the canonical answer-key shapes of ITEM_INTERACTION_CONTRACT §1, one form per
// kind the learner scorer supports (choose, true/false, fill, order, match, sort). The author types
// an ordering in its *correct* order and a matching as left/right rows; the display order the
// learner sees is derived here (rotated by one, so the answer is never the order shown). The server
// checks every key again on save and every gate again at submit: this only spares a round trip.

import type { MessageKey } from "../i18n/messages";
import type {
  AITeachingPatchIn,
  AssessmentItemView,
  HintIn,
  ItemIn,
  LessonPatchIn,
  LessonView,
  LocalizedTextView,
  MediaIn,
  MisconceptionIn,
  RemediationIn,
  Section,
  VisualIn,
  WorkedExampleIn,
} from "../studio-api";

export type Loc = Record<string, string>;

export const ITEM_KINDS = ["mcq", "true_false", "fill", "order", "match", "sort"] as const;
export type ItemKind = (typeof ITEM_KINDS)[number];

/** The author's working copy of a new item. Which lists are used depends on `kind`. */
export interface ItemDraft {
  kind: ItemKind;
  objective: string;
  stem: Loc;
  /** choose: the options · order: the steps in their CORRECT order · match: left items · sort: cards. */
  entries: Loc[];
  /** match: partners[i] is the right item that belongs with entries[i]. */
  partners: Loc[];
  /** sort: the group labels; groupOf[i] is the group of card entries[i]. */
  groups: Loc[];
  groupOf: number[];
  /** choose: index of the correct option. */
  correct: number;
  /** fill: the canonical answer and other accepted answers (comma or new line separated). */
  answer: string;
  variants: string;
  /** Optional: one hint and an explanation shown after answering. */
  hint: Loc;
  explanation: Loc;
}

const blanks = (n: number): Loc[] => Array.from({ length: n }, () => ({}));

export function emptyItemDraft(kind: ItemKind, objective = ""): ItemDraft {
  const entries = kind === "true_false" || kind === "match" ? 2 : kind === "fill" ? 0 : 3;
  return {
    kind,
    objective,
    stem: {},
    entries: blanks(entries),
    partners: blanks(kind === "match" ? 2 : 0),
    groups: blanks(kind === "sort" ? 2 : 0),
    groupOf: kind === "sort" ? [0, 0, 0] : [],
    correct: 0,
    answer: "",
    variants: "",
    hint: {},
    explanation: {},
  };
}

/** `text` trimmed, without blank locales. */
export function clean(text: Loc): Loc {
  return Object.fromEntries(
    Object.entries(text)
      .map(([k, v]) => [k, v.trim()] as const)
      .filter(([, v]) => v !== ""),
  );
}

const complete = (text: Loc, locales: readonly string[]) => locales.every((l) => (text[l] ?? "").trim() !== "");
const anyText = (text: Loc) => Object.values(text).some((v) => v.trim() !== "");

/** Display order for a list typed in its correct order: rotated left by one. */
export function rotate<T>(list: readonly T[]): T[] {
  return list.length < 2 ? [...list] : [...list.slice(1), list[0]!];
}

/** Where `rotate` moved index `i` of a list of length `n`. */
export const rotatedIndex = (i: number, n: number) => (i - 1 + n) % n;

/** The first problem with an item draft (every text is needed in every lesson locale), or null. */
export function itemDraftErrors(d: ItemDraft, locales: readonly string[]): MessageKey | null {
  if (!d.objective.trim()) return "studio.items.errors.objective";
  if (!complete(d.stem, locales)) return "studio.items.errors.text";
  const n = d.entries.length;
  switch (d.kind) {
    case "mcq":
    case "true_false":
      if (d.kind === "true_false" ? n !== 2 : n < 2) return "studio.items.errors.options";
      if (!(d.correct >= 0 && d.correct < n)) return "studio.items.errors.correct";
      break;
    case "fill":
      if (!d.answer.trim()) return "studio.items.errors.answer";
      break;
    case "order":
      if (n < 2) return "studio.items.errors.options";
      break;
    case "match":
      if (n < 2 || d.partners.length !== n) return "studio.items.errors.options";
      if (!d.partners.every((p) => complete(p, locales))) return "studio.items.errors.text";
      break;
    case "sort":
      if (n < 2 || d.groups.length < 2) return "studio.items.errors.options";
      if (!d.groups.every((g) => complete(g, locales))) return "studio.items.errors.text";
      if (d.groupOf.length !== n || d.groupOf.some((g) => !(g >= 0 && g < d.groups.length))) return "studio.items.errors.groups";
      break;
  }
  if (!d.entries.every((e) => complete(e, locales))) return "studio.items.errors.text";
  return null;
}

/** The ItemIn for a valid draft (call `itemDraftErrors` first). */
export function toItemIn(d: ItemDraft): ItemIn {
  const n = d.entries.length;
  const entries = d.entries.map(clean);
  let type: string;
  let options: Loc[] = [];
  let answerKey: Record<string, unknown>;
  let variants: string[] | undefined;
  switch (d.kind) {
    case "mcq":
    case "true_false":
      type = d.kind;
      options = entries;
      answerKey = { correct_option: d.correct };
      break;
    case "fill":
      type = "fill_blank";
      answerKey = { answer: d.answer.trim() };
      variants = parseList(d.variants);
      break;
    case "order":
      type = "ordering";
      options = rotate(entries);
      answerKey = { order: entries.map((_, i) => rotatedIndex(i, n)) };
      break;
    case "match":
      type = "matching";
      options = [...entries, ...rotate(d.partners.map(clean))];
      answerKey = { left_count: n, pairs: entries.map((_, i) => [i, n + rotatedIndex(i, n)]) };
      break;
    case "sort":
      type = "interactive";
      options = [...entries, ...d.groups.map(clean)];
      answerKey = { mode: "sort", left_count: n, pairs: d.groupOf.map((g, i) => [i, n + g]) };
      break;
  }
  const hint = clean(d.hint);
  const explanation = clean(d.explanation);
  return {
    type,
    objective_ref: d.objective.trim(),
    competency: "application",
    stem: clean(d.stem),
    options,
    answer_key: answerKey,
    ...(variants && variants.length > 0 ? { accepted_variants: variants } : {}),
    ...(anyText(hint) ? { hints: [{ trigger: "first_wrong_attempt", hint }] } : {}),
    ...(anyText(explanation) ? { explanation } : {}),
  };
}

/** Rewording an existing item: same type, objective and option count; the stored answer key is
 *  kept (no `answer_key` is sent), because authors do not read answer keys back. */
export interface ItemWording {
  stem: Loc;
  options: Loc[];
  hint: Loc;
  explanation: Loc;
}

export function itemWording(item: AssessmentItemView): ItemWording {
  return {
    stem: { ...item.stem.text },
    options: (item.options ?? []).map((o) => ({ ...o.text })),
    hint: { ...(item.hints?.[0]?.hint.text ?? {}) },
    explanation: { ...(item.explanation?.text ?? {}) },
  };
}

export function rewordErrors(w: ItemWording, locales: readonly string[]): MessageKey | null {
  if (!complete(w.stem, locales) || !w.options.every((o) => complete(o, locales))) return "studio.items.errors.text";
  return null;
}

export function rewordedItemIn(item: AssessmentItemView, w: ItemWording): ItemIn {
  const hint = clean(w.hint);
  const explanation = clean(w.explanation);
  const otherHints = (item.hints ?? []).slice(1).map((h) => ({ trigger: h.trigger, hint: clean(h.hint.text) }));
  const firstTrigger = item.hints?.[0]?.trigger ?? "first_wrong_attempt";
  return {
    item_id: item.item_id,
    type: item.type ?? "mcq",
    objective_ref: item.objective_ref ?? "",
    ...(item.competency ? { competency: item.competency } : {}),
    stem: clean(w.stem),
    options: w.options.map(clean),
    hints: [...(anyText(hint) ? [{ trigger: firstTrigger, hint }] : []), ...otherHints],
    ...(anyText(explanation) ? { explanation } : {}),
  };
}

// ---- the other sections -------------------------------------------------------------------------

export interface SimpleDraft {
  /** hints: the hint · misconceptions: the misconception · worked examples: the prompt · visuals: alt text. */
  a: Loc;
  /** misconceptions: the correction. */
  b: Loc;
  /** worked examples: one step per entry. */
  steps: Loc[];
  /** remediation: signal and target · hints: trigger · visuals: asset id. */
  key: string;
  ref: string;
}

export const emptySimple = (): SimpleDraft => ({ a: {}, b: {}, steps: [], key: "", ref: "" });

export type SimpleSection = Exclude<Section, "interactive_activities" | "practice_questions" | "homework">;

/** The author's form for an existing entry of a simple section. */
export function simpleDraftOf(section: SimpleSection, entry: unknown): SimpleDraft {
  const d = emptySimple();
  const lt = (v: LocalizedTextView | undefined) => ({ ...(v?.text ?? {}) });
  const e = entry as Record<string, unknown>;
  switch (section) {
    case "visual_concepts":
      return { ...d, a: lt(e.alt_text as LocalizedTextView), key: String(e.media_id ?? "") };
    case "hints":
      return { ...d, a: lt(e.hint as LocalizedTextView), key: String(e.trigger ?? "") };
    case "common_misconceptions":
      return { ...d, a: lt(e.misconception as LocalizedTextView), b: lt(e.correction as LocalizedTextView) };
    case "adaptive_remediation":
      return { ...d, key: String(e.signal ?? ""), ref: String(e.remediation_ref ?? "") };
    case "worked_examples":
      return { ...d, a: lt(e.prompt as LocalizedTextView), steps: ((e.steps as LocalizedTextView[]) ?? []).map(lt) };
  }
}

export function simpleDraftErrors(section: SimpleSection, d: SimpleDraft, locales: readonly string[]): MessageKey | null {
  switch (section) {
    case "visual_concepts":
      if (!d.key.trim()) return "studio.sections.errors.asset";
      return complete(d.a, locales) ? null : "studio.sections.errors.altText";
    case "hints":
      return complete(d.a, locales) ? null : "studio.items.errors.text";
    case "common_misconceptions":
      return complete(d.a, locales) && complete(d.b, locales) ? null : "studio.items.errors.text";
    case "adaptive_remediation":
      return d.key.trim() && d.ref.trim() ? null : "studio.sections.errors.remediation";
    case "worked_examples":
      return complete(d.a, locales) && d.steps.every((s) => complete(s, locales)) ? null : "studio.items.errors.text";
  }
}

export function toSimpleIn(section: SimpleSection, d: SimpleDraft): VisualIn | HintIn | MisconceptionIn | RemediationIn | WorkedExampleIn {
  switch (section) {
    case "visual_concepts":
      return { media_id: d.key.trim(), alt_text: clean(d.a) };
    case "hints":
      return { trigger: d.key.trim() || "on_request", hint: clean(d.a) };
    case "common_misconceptions":
      return { misconception: clean(d.a), correction: clean(d.b) };
    case "adaptive_remediation":
      return { signal: d.key.trim(), remediation_ref: d.ref.trim() };
    case "worked_examples":
      return { prompt: clean(d.a), steps: d.steps.map(clean).filter(anyText) };
  }
}

/** One line naming an entry in `locale` (falls back to any locale, then to an id). */
export function entryLabel(section: Section, entry: unknown, locale: string): string {
  const e = entry as Record<string, unknown>;
  const pick = (v: unknown): string => {
    const text = (v as LocalizedTextView | undefined)?.text ?? {};
    return (text[locale] ?? Object.values(text).find((s) => s.trim() !== "") ?? "").trim();
  };
  switch (section) {
    case "visual_concepts":
      return pick(e.alt_text) || String(e.media_id ?? "");
    case "hints":
      return pick(e.hint);
    case "common_misconceptions":
      return `${pick(e.misconception)} → ${pick(e.correction)}`;
    case "adaptive_remediation":
      return `${String(e.signal ?? "")} → ${String(e.remediation_ref ?? "")}`;
    case "worked_examples":
      return pick(e.prompt);
    default:
      return pick(e.stem) || String(e.item_id ?? "");
  }
}

// ---- details: keywords, offline package, AI teaching object ---------------------------------------

export interface DetailsDraft {
  keywords: string;
  offlinePackage: string;
  learningGoals: string;
  teachingStrategy: string;
  questioningStrategy: string;
  hintPolicy: string;
  escalationRules: string;
  forbiddenBehaviours: string;
  misconceptionDetectors: string;
}

/** Items separated by commas or new lines, trimmed, without blanks or repeats. */
export function parseList(text: string): string[] {
  return [...new Set(text.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean))];
}

/** Lines, trimmed, without blanks (rules may contain commas). */
export function parseLines(text: string): string[] {
  return text.split("\n").map((s) => s.trim()).filter(Boolean);
}

/** The details as stored (what a PATCH is diffed against). */
export function detailsOf(lesson: LessonView): DetailsDraft {
  const ai = lesson.ai_teaching_object ?? {};
  return {
    keywords: (lesson.keywords ?? []).join(", "),
    offlinePackage: lesson.offline_package ?? "",
    learningGoals: (ai.learning_goals ?? []).join(", "),
    teachingStrategy: ai.teaching_strategy ?? "",
    questioningStrategy: ai.questioning_strategy ?? "",
    hintPolicy: ai.hint_policy ?? "",
    escalationRules: (ai.escalation_rules ?? []).join("\n"),
    forbiddenBehaviours: (ai.forbidden_behaviours ?? []).join("\n"),
    misconceptionDetectors: (ai.misconception_detectors ?? []).join("\n"),
  };
}

/** The form's starting point: the stored details, with empty AI learning goals suggested from the
 *  lesson's outcomes (sent on save like any other edit, since they differ from what is stored). */
export function prefilledDetails(lesson: LessonView): DetailsDraft {
  const stored = detailsOf(lesson);
  return stored.learningGoals ? stored : { ...stored, learningGoals: lesson.learning_outcomes.join(", ") };
}

const sameList =(a: string[], b: string[]) => a.length === b.length && a.every((v, i) => v === b[i]);

/** The PATCH for what changed between two details drafts, or null when nothing did. */
export function detailsPatch(before: DetailsDraft, after: DetailsDraft): LessonPatchIn | null {
  const patch: LessonPatchIn = {};
  if (!sameList(parseList(before.keywords), parseList(after.keywords))) patch.keywords = parseList(after.keywords);
  if (before.offlinePackage.trim() !== after.offlinePackage.trim()) patch.offline_package = after.offlinePackage.trim();
  const ai: AITeachingPatchIn = {};
  const text = [
    ["teachingStrategy", "teaching_strategy"],
    ["questioningStrategy", "questioning_strategy"],
    ["hintPolicy", "hint_policy"],
  ] as const;
  for (const [k, field] of text) if (before[k].trim() !== after[k].trim()) ai[field] = after[k].trim();
  const lists = [
    ["learningGoals", "learning_goals", parseList],
    ["escalationRules", "escalation_rules", parseLines],
    ["forbiddenBehaviours", "forbidden_behaviours", parseLines],
    ["misconceptionDetectors", "misconception_detectors", parseLines],
  ] as const;
  for (const [k, field, parse] of lists) if (!sameList(parse(before[k]), parse(after[k]))) ai[field] = parse(after[k]);
  if (Object.keys(ai).length > 0) patch.ai_teaching = ai;
  return Object.keys(patch).length > 0 ? patch : null;
}

// ---- media uploads ------------------------------------------------------------------------------

/** The registry kind for an uploaded file's MIME type, or null when it is not accepted. */
export function mediaKindFor(mime: string, purpose: "visual" | "audio"): MediaIn["kind"] | null {
  if (purpose === "audio") return ["audio/mpeg", "audio/ogg", "audio/mp4"].includes(mime) ? "audio" : null;
  if (["image/svg+xml", "image/png", "image/webp"].includes(mime)) return "diagram";
  if (mime === "image/jpeg") return "image";
  return null;
}

/** Standard base64 of raw bytes (chunked, so large files do not overflow the call stack). */
export function bytesToBase64(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}
