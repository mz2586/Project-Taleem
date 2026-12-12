// Learning history — lessons completed, mastery per subject and revision due. Pure, no React.
//
// Built from what the API already returns, nothing invented:
//  - lessons completed  <- the academic record's `lessons_mastered` plus the path's mastered lessons
//  - mastery by subject <- the path (lesson states per subject) + progress `objective_mastery`
//  - revision due       <- knowledge states + Today's `revision_due_count` (./studyTools.ts)
//
// Each source can be missing (not loaded, or not exposed). A missing source is `null` and the view
// says "not available" for that section — distinct from a loaded source that is simply empty, which
// gets an honest empty state. Dates a learner might expect (when a lesson was mastered, when a review
// falls due) are not in the normalised read models yet, so the model reports them as gaps.
import type { LocalizedText } from "../i18n/content";
import type { AcademicRecord } from "../progression/wire";
import type { PathView } from "../progression/wire";
import { revisionQueue, type RevisionQueue } from "./studyTools";
import type { KnowledgeView, ProgressView, TodayView } from "./types";

export interface CompletedLesson {
  key: string;
  objectiveCode: string;
  title: LocalizedText | null;
  subjectTitle: LocalizedText | null;
}

export interface SubjectMastery {
  key: string;
  title: LocalizedText | null;
  lessons: number;
  mastered: number;
  practised: number;
  /** mastered / lessons, 0..1 (0 for a subject with no lessons yet). */
  ratio: number;
  /** Mean of the engine's per-objective mastery for this subject's objectives; null when unknown. */
  averageMastery: number | null;
}

export interface HistoryModel {
  /** null: neither the record nor the path could be read. */
  lessons: CompletedLesson[] | null;
  /** The record's count can exceed the lessons it lists (a count-only server). */
  lessonsCount: number;
  /** null: the path could not be read. */
  subjects: SubjectMastery[] | null;
  /** null: knowledge could not be read. */
  revision: RevisionQueue | null;
}

export interface HistoryInput {
  path: PathView | null;
  record: AcademicRecord | null;
  knowledge: KnowledgeView | null;
  today: TodayView | null;
  progress: ProgressView | null;
}

function lessonsCompleted(path: PathView | null, record: AcademicRecord | null): CompletedLesson[] | null {
  if (!path && !record) return null;
  const subjectOf = new Map<string, LocalizedText | null>();
  const out: CompletedLesson[] = [];
  const seen = new Set<string>();
  for (const s of path?.subjects ?? []) {
    for (const u of s.units) for (const l of u.lessons) if (l.objectiveCode) subjectOf.set(l.objectiveCode, s.title);
  }
  for (const l of record?.lessonsMastered ?? []) {
    const key = l.objectiveCode || l.lessonId;
    if (!key || seen.has(key)) continue;
    seen.add(key);
    out.push({ key, objectiveCode: l.objectiveCode, title: l.title, subjectTitle: subjectOf.get(l.objectiveCode) ?? null });
  }
  for (const s of path?.subjects ?? []) {
    for (const u of s.units) {
      for (const l of u.lessons) {
        const key = l.objectiveCode || l.lessonId;
        if (l.state !== "mastered" || seen.has(key)) continue;
        seen.add(key);
        out.push({ key, objectiveCode: l.objectiveCode, title: l.title, subjectTitle: s.title });
      }
    }
  }
  return out;
}

function subjectMastery(path: PathView | null, progress: ProgressView | null): SubjectMastery[] | null {
  if (!path) return null;
  const engine = progress?.objective_mastery ?? {};
  return path.subjects.map((s) => {
    const lessons = s.units.flatMap((u) => u.lessons);
    const mastered = lessons.filter((l) => l.state === "mastered").length;
    const known = lessons.map((l) => engine[l.objectiveCode]).filter((v): v is number => typeof v === "number" && Number.isFinite(v));
    return {
      key: s.key,
      title: s.title,
      lessons: lessons.length,
      mastered,
      practised: lessons.filter((l) => l.state === "practised").length,
      ratio: lessons.length ? mastered / lessons.length : 0,
      averageMastery: known.length ? Math.max(0, Math.min(1, known.reduce((a, b) => a + b, 0) / known.length)) : null,
    };
  });
}

export function historyModel(input: HistoryInput): HistoryModel {
  const lessons = lessonsCompleted(input.path, input.record);
  return {
    lessons,
    lessonsCount: Math.max(lessons?.length ?? 0, input.record?.lessonsMasteredCount ?? 0),
    subjects: subjectMastery(input.path, input.progress),
    revision: input.knowledge ? revisionQueue(input.knowledge, input.today) : null,
  };
}
