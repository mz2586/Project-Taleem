// Wire shapes for end-of-grade examinations (docs/05-education/EXAMINATION_CONTRACT.md; contract:
// packages/contracts/learning.openapi.yaml `Exam*`). Read loosely (every field optional) and
// normalised in exactly one place — ./wire.ts.
import type { CheckItemWire, LocalizedWire, ObjectiveResultWire, RemediationWire, TimeWire } from "../progression/types";

export type ExamStatus = "not_examinable" | "not_ready" | "available" | "in_progress" | "passed" | "retake_later" | "busy";

export interface ExamLabelsWire {
  label?: string | null;
  label_localized?: Record<string, string> | null;
  notice?: string | null;
  accredited?: boolean | null;
  online_only?: boolean | null;
}

export interface ExamTimingWire {
  time_limit_s?: number | null;
  time_used_s?: number | null;
  elapsed_s?: number | null;
  over_time?: boolean | null;
}

export interface ExamBlueprintWire {
  item_count?: number | null;
  time_limit_s?: number | null;
  pass_mark?: number | null;
  window_s?: number | null;
  uncovered_objectives?: string[] | null;
}

export interface ExamSubjectWire {
  subject_key?: string | null;
  title?: LocalizedWire | null;
  status?: string | null;
  can_start?: boolean | null;
  open_sitting_id?: string | null;
  last_sitting_id?: string | null;
  best_score?: number | null;
  passed?: boolean | null;
  retake_after?: TimeWire | null;
  blueprint?: ExamBlueprintWire | null;
}

export interface ExamPromotionWire {
  promotion_id?: string | null;
  grade_key?: string | null;
  promoted_at?: TimeWire | null;
  overall_percent?: number | null;
  accredited?: boolean | null;
  label?: LocalizedWire | null;
}

export interface ExamOverviewWire extends ExamLabelsWire {
  grade_key?: string | null;
  grade_label?: LocalizedWire | null;
  open_sitting_id?: string | null;
  open_subject_key?: string | null;
  subjects?: ExamSubjectWire[] | null;
  promotion?: ExamPromotionWire | null;
}

export interface ExamSittingWire extends ExamLabelsWire {
  sitting_id: string;
  subject_key?: string | null;
  subject_title?: LocalizedWire | null;
  status?: string | null;
  started_at?: TimeWire | null;
  expires_at?: TimeWire | null;
  total?: number | null;
  answered?: number | null;
  pass_mark?: number | null;
  timing?: ExamTimingWire | null;
  resumed?: boolean | null;
  item?: CheckItemWire | null;
  /** Present when the sitting is already submitted (a resume returns the result). */
  score_percent?: number | null;
}

export interface ExamReviewWire {
  position?: number | null;
  item_ref?: string | null;
  objective_code?: string | null;
  kind?: string | null;
  prompt?: LocalizedWire | null;
  options?: string[] | null;
  left_count?: number | null;
  your_answer?: { option?: number; text?: string; order?: number[]; pairs?: number[][] } | null;
  correct?: boolean | null;
  withdrawn?: boolean | null;
  correct_answer?: { option?: number; text?: string; order?: number[]; texts?: string[]; pairs?: number[][] } | null;
}

export interface ExamResultWire extends ExamLabelsWire {
  sitting_id?: string | null;
  subject_key?: string | null;
  subject_title?: LocalizedWire | null;
  status?: string | null;
  finished_at?: TimeWire | null;
  score_percent?: number | null;
  passed?: boolean | null;
  pass_mark?: number | null;
  correct?: number | null;
  total?: number | null;
  per_objective?: ObjectiveResultWire[] | null;
  timing?: ExamTimingWire | null;
  review?: ExamReviewWire[] | null;
  remediation?: RemediationWire[] | null;
  can_retake?: boolean | null;
  retake_after?: TimeWire | null;
  promotion?: ExamPromotionWire | null;
}

export interface ExamRecordEntryWire {
  sitting_id?: string | null;
  grade_key?: string | null;
  subject_key?: string | null;
  subject_title?: LocalizedWire | null;
  finished_at?: TimeWire | null;
  started_at?: TimeWire | null;
  state?: string | null;
  score_percent?: number | null;
  passed?: boolean | null;
  pass_mark?: number | null;
}

export interface ExamResultsWire extends ExamLabelsWire {
  examinations?: ExamRecordEntryWire[] | null;
  promotions?: ExamPromotionWire[] | null;
}
