// Learner school stage — which presentation a learner gets (early years, primary, middle, secondary,
// senior secondary). Pure, no React.
//
// The stage is derived from the ENROLMENT's grade as the curriculum pack data reports it: the path
// API (`GET /v1/learning/students/{ref}/path`) returns `grade` (0 = KG, n = Gn) and `grade_key`
// ("KG", "G7", ...). Until that has loaded, the learner's enrolment `grade_level` from the session is
// used; with neither, the primary presentation (the original design) is the safe default.
//
// The grade -> stage table lives in exactly ONE function, `stageForGradeLevel`, which is marked for
// replacement: the curriculum pack is gaining an authored `stage` field, and once the API returns it
// `resolveLearnerStage` already prefers it (`packStage`) over the table.

export const LEARNER_STAGES = ["kindergarten", "primary", "middle", "secondary", "senior_secondary"] as const;

export type LearnerStage = (typeof LEARNER_STAGES)[number];

/** The stage used when no grade is known at all: the original (primary) design. */
export const DEFAULT_STAGE: LearnerStage = "primary";

export function isLearnerStage(value: unknown): value is LearnerStage {
  return typeof value === "string" && (LEARNER_STAGES as readonly string[]).includes(value);
}

/**
 * TEMPORARY grade -> stage table.
 *
 * REPLACE with the curriculum pack's `stage` field (being added to the pack by another workstream).
 * When the path API returns `stage`, `resolveLearnerStage` uses it and this table becomes the
 * fallback for older servers only; delete it once every server sends `stage`.
 *
 *   KG        -> kindergarten
 *   G1 – G5   -> primary
 *   G6 – G8   -> middle
 *   G9 – G10  -> secondary
 *   G11 – G12 -> senior_secondary
 */
export function stageForGradeLevel(level: number | null | undefined): LearnerStage | null {
  if (level === null || level === undefined || !Number.isFinite(level)) return null;
  const grade = Math.floor(level);
  if (grade <= 0) return "kindergarten";
  if (grade <= 5) return "primary";
  if (grade <= 8) return "middle";
  if (grade <= 10) return "secondary";
  return "senior_secondary";
}

/** The enrolment grade level of a pack grade key: "KG" -> 0, "G7" -> 7; null for anything else. */
export function gradeLevelFromKey(key: unknown): number | null {
  if (typeof key !== "string") return null;
  const k = key.trim().toUpperCase();
  if (k === "KG" || k === "K") return 0;
  const m = /^G(\d{1,2})$/.exec(k);
  return m ? Number(m[1]) : null;
}

/** The pack fields the stage is derived from, as the path API sends them (all optional). */
export interface PackGradeInput {
  /** The pack's authored stage — not sent yet; preferred as soon as it is. */
  packStage?: unknown;
  /** The pack grade key ("KG", "G7"). */
  gradeKey?: unknown;
  /** The pack grade as a number (0 = KG), or a non-numeric grade key. */
  grade?: unknown;
  /** The enrolment's grade level from the session (used until the pack data has loaded). */
  enrolmentGradeLevel?: unknown;
}

export type StageSource = "pack_stage" | "pack_grade" | "enrolment" | "default";

export interface ResolvedStage {
  stage: LearnerStage;
  /** 0 = KG; null when no grade is known. */
  gradeLevel: number | null;
  source: StageSource;
}

function numericGrade(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return Math.floor(value);
  return gradeLevelFromKey(value);
}

export function resolveLearnerStage(input: PackGradeInput): ResolvedStage {
  const packGrade = gradeLevelFromKey(input.gradeKey) ?? numericGrade(input.grade);
  const enrolment = numericGrade(input.enrolmentGradeLevel);
  const gradeLevel = packGrade ?? enrolment;
  if (isLearnerStage(input.packStage)) return { stage: input.packStage, gradeLevel, source: "pack_stage" };
  const fromPack = stageForGradeLevel(packGrade);
  if (fromPack) return { stage: fromPack, gradeLevel, source: "pack_grade" };
  const fromEnrolment = stageForGradeLevel(enrolment);
  if (fromEnrolment) return { stage: fromEnrolment, gradeLevel, source: "enrolment" };
  return { stage: DEFAULT_STAGE, gradeLevel: null, source: "default" };
}

/** Stages that get the study tools (planner, revision queue, exam preparation). */
export function isStudyStage(stage: LearnerStage): boolean {
  return stage === "middle" || stage === "secondary" || stage === "senior_secondary";
}
