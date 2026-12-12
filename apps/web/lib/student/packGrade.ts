// The learner's grade as the curriculum pack reports it — the input to the stage presentation
// (lib/learning/stage.ts). Read from the path response the API already returns; no new endpoint.
//
// Kept in memory per learner for the life of the tab, so moving between student screens costs no
// extra request: the Learn screen stores what it already fetched, and the stage provider fetches the
// path at most once (concurrent callers share one request) when nothing is stored yet. Nothing is
// written to device storage.
import type { PathWire } from "../progression/types";

/** The path response plus the pack fields this client reads but `PathWire` does not (yet) name. */
export type PackGradeWire = PathWire & { grade_key?: string | null; stage?: string | null };

export interface PackGrade {
  grade: number | string | null;
  gradeKey: string | null;
  /** The pack's authored stage, once the server sends it. */
  stage: string | null;
}

export function packGradeFromWire(wire: PackGradeWire | null | undefined): PackGrade {
  const w = wire ?? {};
  const grade = typeof w.grade === "number" && Number.isFinite(w.grade) ? w.grade : null;
  return {
    grade,
    gradeKey: typeof w.grade_key === "string" && w.grade_key.trim() ? w.grade_key.trim() : null,
    stage: typeof w.stage === "string" && w.stage.trim() ? w.stage.trim() : null,
  };
}

const memory = new Map<string, PackGrade>();
const inflight = new Map<string, Promise<PackGrade>>();

export function rememberPackGrade(studentRef: string, wire: PackGradeWire | null | undefined): PackGrade {
  const value = packGradeFromWire(wire);
  if (studentRef) memory.set(studentRef, value);
  return value;
}

export function rememberedPackGrade(studentRef: string): PackGrade | null {
  return memory.get(studentRef) ?? null;
}

/** The pack grade, from memory or one shared request. Rejects only when the request fails. */
export function loadPackGrade(
  studentRef: string,
  fetchPath: (studentRef: string) => Promise<PackGradeWire>,
): Promise<PackGrade> {
  const known = memory.get(studentRef);
  if (known) return Promise.resolve(known);
  const pending = inflight.get(studentRef);
  if (pending) return pending;
  const request = fetchPath(studentRef)
    .then((wire) => rememberPackGrade(studentRef, wire))
    .finally(() => inflight.delete(studentRef));
  inflight.set(studentRef, request);
  return request;
}

/** Test hook: forget every remembered grade. */
export function clearPackGrades(): void {
  memory.clear();
  inflight.clear();
}
