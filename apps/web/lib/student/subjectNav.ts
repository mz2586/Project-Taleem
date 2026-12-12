// Subject navigation for the Learn screen — built only from the path the API returns for the
// learner's grade, so it works for any grade in the pack (KG, G7, G11, ...). No subject list, grade
// number or subject icon is compiled into the app: the subjects, their titles and their order are
// whatever the pack sends. Pure, no React.
import type { LocalizedText } from "../i18n/content";
import type { PathView, SubjectView } from "../progression/wire";

export interface SubjectSummary {
  key: string;
  title: LocalizedText | null;
  /** A picture for the tile: the pack's icon when it sends one, else the title's first letter. */
  glyph: string;
  units: number;
  unitsCompleted: number;
  lessons: number;
  lessonsMastered: number;
  lessonsPractised: number;
}

/** The first visible character of a title (a grapheme-safe enough "letter tile" for any script). */
export function subjectGlyph(title: LocalizedText | null, icon?: string | null): string {
  const fromIcon = typeof icon === "string" ? icon.trim() : "";
  if (fromIcon) return Array.from(fromIcon)[0]!;
  const text = title?.text.trim() ?? "";
  const first = Array.from(text)[0];
  return first ? first.toLocaleUpperCase() : "•";
}

export function subjectSummary(subject: SubjectView & { icon?: string | null }): SubjectSummary {
  const lessons = subject.units.flatMap((u) => u.lessons);
  return {
    key: subject.key,
    title: subject.title,
    glyph: subjectGlyph(subject.title, subject.icon),
    units: subject.units.length,
    unitsCompleted: subject.units.filter((u) => u.state === "completed").length,
    lessons: lessons.length,
    lessonsMastered: lessons.filter((l) => l.state === "mastered").length,
    lessonsPractised: lessons.filter((l) => l.state === "practised").length,
  };
}

export function subjectSummaries(path: PathView | null | undefined): SubjectSummary[] {
  return (path?.subjects ?? []).map(subjectSummary);
}

/** The path narrowed to one subject; an unknown or null key keeps every subject. */
export function selectSubject(path: PathView, key: string | null | undefined): PathView {
  if (!key) return path;
  const subjects = path.subjects.filter((s) => s.key === key);
  return subjects.length ? { ...path, subjects } : path;
}

/** Subject navigation is only worth showing when there is more than one subject to move between. */
export function showsSubjectNav(path: PathView | null | undefined): boolean {
  return (path?.subjects.length ?? 0) > 1;
}
