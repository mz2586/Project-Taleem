"use client";
// useLearnerStage() — the signed-in learner's school stage and its design-system preset.
//
// Source order (lib/learning/stage.ts `resolveLearnerStage`): the pack's authored `stage` (once the
// API sends it) -> the pack's grade from the path response -> the enrolment `grade_level` in the
// session -> primary. The student layout mounts one `LearnerStageProvider`, so every screen shares a
// single resolution; outside a provider (a page rendered on its own) the hook resolves for itself.
//
// Offline, or when the path cannot load, the enrolment grade is used — the stage never blocks a screen.
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { stagePreset, type StagePreset } from "../../design-system/stagePresets";
import { resolveLearnerStage, type LearnerStage, type StageSource } from "../learning/stage";
import { pathApi } from "../progression/api";
import { useLearner } from "../session/useLearner";
import { loadPackGrade, rememberedPackGrade, type PackGrade } from "./packGrade";

export interface LearnerStageHandle {
  stage: LearnerStage;
  preset: StagePreset;
  /** 0 = KG; null when no grade is known. */
  gradeLevel: number | null;
  source: StageSource;
}

const StageContext = createContext<LearnerStageHandle | null>(null);

export function stageHandle(pack: PackGrade | null, enrolmentGradeLevel: number | null | undefined): LearnerStageHandle {
  const resolved = resolveLearnerStage({
    packStage: pack?.stage,
    gradeKey: pack?.gradeKey,
    grade: pack?.grade,
    enrolmentGradeLevel,
  });
  return { ...resolved, preset: stagePreset(resolved.stage) };
}

function useResolvedStage(enabled: boolean): LearnerStageHandle {
  const { studentRef, learner } = useLearner();
  // Memory only (never device storage), so the first render matches the server's.
  const [pack, setPack] = useState<PackGrade | null>(() => (studentRef ? rememberedPackGrade(studentRef) : null));

  useEffect(() => {
    if (!enabled || !studentRef) return;
    let live = true;
    loadPackGrade(studentRef, pathApi.path)
      .then((value) => live && setPack(value))
      .catch(() => {
        /* offline or unavailable: the enrolment grade stands in */
      });
    return () => {
      live = false;
    };
  }, [enabled, studentRef]);

  const enrolment = learner?.grade_level;
  return useMemo(() => stageHandle(pack, enrolment), [pack, enrolment]);
}

export function LearnerStageProvider({ children }: { children: ReactNode }) {
  const value = useResolvedStage(true);
  return <StageContext.Provider value={value}>{children}</StageContext.Provider>;
}

export function useLearnerStage(): LearnerStageHandle {
  const provided = useContext(StageContext);
  const own = useResolvedStage(provided === null);
  return provided ?? own;
}
