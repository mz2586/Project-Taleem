import { describe, expect, it } from "vitest";

import { STAGE_PRESETS, stagePreset, stageStyle } from "../../../design-system/stagePresets";
import { translate } from "../../i18n/translate";
import {
  DEFAULT_STAGE,
  gradeLevelFromKey,
  isLearnerStage,
  isStudyStage,
  LEARNER_STAGES,
  resolveLearnerStage,
  stageForGradeLevel,
} from "../stage";

describe("stageForGradeLevel (the one temporary grade -> stage table)", () => {
  it.each([
    [0, "kindergarten"],
    [1, "primary"],
    [4, "primary"],
    [5, "primary"],
    [6, "middle"],
    [7, "middle"],
    [8, "middle"],
    [9, "secondary"],
    [10, "secondary"],
    [11, "senior_secondary"],
    [12, "senior_secondary"],
  ] as const)("grade %i -> %s", (grade, stage) => {
    expect(stageForGradeLevel(grade)).toBe(stage);
  });

  it("treats below-KG as kindergarten and beyond G12 as senior secondary", () => {
    expect(stageForGradeLevel(-1)).toBe("kindergarten");
    expect(stageForGradeLevel(13)).toBe("senior_secondary");
  });

  it("is null for an unknown grade", () => {
    expect(stageForGradeLevel(null)).toBeNull();
    expect(stageForGradeLevel(undefined)).toBeNull();
    expect(stageForGradeLevel(Number.NaN)).toBeNull();
  });
});

describe("gradeLevelFromKey", () => {
  it("reads the pack grade keys", () => {
    expect(gradeLevelFromKey("KG")).toBe(0);
    expect(gradeLevelFromKey("kg")).toBe(0);
    expect(gradeLevelFromKey("G7")).toBe(7);
    expect(gradeLevelFromKey("G11")).toBe(11);
  });

  it("rejects anything else", () => {
    expect(gradeLevelFromKey("Grade 7")).toBeNull();
    expect(gradeLevelFromKey("PK-NCP/G4")).toBeNull();
    expect(gradeLevelFromKey(7)).toBeNull();
    expect(gradeLevelFromKey(null)).toBeNull();
  });
});

describe("resolveLearnerStage", () => {
  it("prefers the pack's authored stage once the API sends it", () => {
    expect(resolveLearnerStage({ packStage: "secondary", gradeKey: "G11", enrolmentGradeLevel: 4 })).toEqual({
      stage: "secondary",
      gradeLevel: 11,
      source: "pack_stage",
    });
  });

  it("ignores an unknown pack stage and falls back to the pack grade", () => {
    expect(resolveLearnerStage({ packStage: "university", gradeKey: "G7" })).toMatchObject({ stage: "middle", source: "pack_grade" });
  });

  it("uses the pack grade (key first, then number) over the enrolment", () => {
    expect(resolveLearnerStage({ gradeKey: "KG", grade: 3, enrolmentGradeLevel: 4 })).toMatchObject({ stage: "kindergarten", gradeLevel: 0 });
    expect(resolveLearnerStage({ grade: 11, enrolmentGradeLevel: 4 })).toMatchObject({ stage: "senior_secondary", source: "pack_grade" });
    expect(resolveLearnerStage({ grade: "G7" })).toMatchObject({ stage: "middle", gradeLevel: 7 });
  });

  it("uses the enrolment grade until the pack data has loaded", () => {
    expect(resolveLearnerStage({ enrolmentGradeLevel: 9 })).toEqual({ stage: "secondary", gradeLevel: 9, source: "enrolment" });
  });

  it("defaults to primary (the original design) with no grade at all", () => {
    expect(resolveLearnerStage({})).toEqual({ stage: DEFAULT_STAGE, gradeLevel: null, source: "default" });
    expect(DEFAULT_STAGE).toBe("primary");
  });

  it("knows which stages are study stages", () => {
    expect(LEARNER_STAGES.filter(isStudyStage)).toEqual(["middle", "secondary", "senior_secondary"]);
    expect(isLearnerStage("primary")).toBe(true);
    expect(isLearnerStage("Primary")).toBe(false);
  });
});

describe("stage presets (design system)", () => {
  it("has a preset for every stage", () => {
    expect(Object.keys(STAGE_PRESETS).sort()).toEqual([...LEARNER_STAGES].sort());
    for (const stage of LEARNER_STAGES) expect(stagePreset(stage).stage).toBe(stage);
  });

  it("never takes a touch target below the 44px WCAG floor", () => {
    for (const stage of LEARNER_STAGES) {
      const size = STAGE_PRESETS[stage].tokens["--size-touch-min"];
      if (size !== undefined) expect(parseInt(size, 10)).toBeGreaterThanOrEqual(44);
    }
  });

  it("early years: audio-first, large targets, picture choices, minimal text, grown-up hints", () => {
    const early = stagePreset("kindergarten");
    expect(early).toMatchObject({ audioFirst: true, pictureChoices: true, minimalText: true, guardianAssist: true, subjectNav: "pictures", studyTools: false });
    expect(parseInt(early.tokens["--size-touch-min"]!, 10)).toBeGreaterThanOrEqual(56);
    expect(parseInt(early.tokens["--font-size-body-min-urdu"]!, 10)).toBeGreaterThan(18);
  });

  it("primary is the original design: no token overrides", () => {
    expect(stagePreset("primary").tokens).toEqual({});
    expect(stageStyle("primary")).toEqual({});
    expect(stagePreset("primary").shellMaxWidth).toBe(720);
  });

  it("middle and up: denser layout with subject tabs and study tools", () => {
    for (const stage of ["middle", "secondary", "senior_secondary"] as const) {
      const p = stagePreset(stage);
      expect(p).toMatchObject({ density: "compact", studyTools: true, subjectNav: "tabs", audioFirst: false });
      expect(parseInt(p.tokens["--space-4"]!, 10)).toBeLessThan(16);
      expect(p.shellMaxWidth).toBeGreaterThan(720);
    }
  });

  it("names every stage in en and ur", () => {
    for (const stage of LEARNER_STAGES) {
      for (const locale of ["en", "ur"] as const) {
        const name = translate(locale, `student.stage.name.${stage}`);
        expect(name).not.toBe(`student.stage.name.${stage}`);
        expect(name.trim()).not.toBe("");
      }
    }
  });
});
