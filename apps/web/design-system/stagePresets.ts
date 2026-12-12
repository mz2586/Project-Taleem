// Stage presets — the design system's per-school-stage overlay (STUDENT_EXPERIENCE §3 "grade-band
// presets as token overlays"). One information architecture, five presentations.
//
// A preset has two halves:
//  - `tokens`: CSS custom-property overrides applied on the student shell's root, so every token-only
//    component below it (Button, Card, nav) scales without knowing about stages. Primary has none:
//    it IS the original design. Touch targets never drop below the 44px WCAG floor in any stage.
//  - behaviour flags the screens read: audio-first, minimal text, picture choices, grown-up hints,
//    study tools, and how subjects are navigated.
//
// No library, no runtime cost beyond one style object: low-end phones get the same lightweight markup.
import type { CSSProperties } from "react";

import type { LearnerStage } from "../lib/learning/stage";

export type Density = "spacious" | "comfortable" | "compact";

/** How the Learn screen lets a learner move between subjects. */
export type SubjectNavStyle = "pictures" | "list" | "tabs";

export interface StagePreset {
  stage: LearnerStage;
  density: Density;
  /** Read-aloud leads: a listen button sits before the words on headings and cards. */
  audioFirst: boolean;
  /** Secondary explanatory copy is left out; one clear action per screen. */
  minimalText: boolean;
  /** Choices (subjects, destinations) are big picture tiles rather than text rows. */
  pictureChoices: boolean;
  /** Show "a grown-up helps you sign in / stays nearby" hints. */
  guardianAssist: boolean;
  /** Study planner, revision queue and exam preparation in the navigation. */
  studyTools: boolean;
  subjectNav: SubjectNavStyle;
  /** The shell's widest content column, in CSS px (denser stages use more of a tablet/laptop). */
  shellMaxWidth: number;
  /** Size of decorative nav/tile symbols, in CSS px. */
  symbolSize: number;
  tokens: Readonly<Record<`--${string}`, string>>;
}

const EARLY_TOKENS = {
  "--size-touch-min": "64px",
  "--font-size-body-min": "20px",
  "--font-size-body-min-urdu": "24px",
  "--space-4": "20px",
  "--space-6": "28px",
  "--radius-md": "16px",
} as const;

const MIDDLE_TOKENS = {
  "--space-4": "14px",
  "--space-6": "20px",
} as const;

const SENIOR_TOKENS = {
  "--space-3": "10px",
  "--space-4": "12px",
  "--space-6": "18px",
  "--radius-md": "8px",
} as const;

export const STAGE_PRESETS: Readonly<Record<LearnerStage, StagePreset>> = {
  kindergarten: {
    stage: "kindergarten",
    density: "spacious",
    audioFirst: true,
    minimalText: true,
    pictureChoices: true,
    guardianAssist: true,
    studyTools: false,
    subjectNav: "pictures",
    shellMaxWidth: 640,
    symbolSize: 32,
    tokens: EARLY_TOKENS,
  },
  primary: {
    stage: "primary",
    density: "comfortable",
    audioFirst: false,
    minimalText: false,
    pictureChoices: false,
    guardianAssist: false,
    studyTools: false,
    subjectNav: "list",
    shellMaxWidth: 720,
    symbolSize: 20,
    tokens: {},
  },
  middle: {
    stage: "middle",
    density: "compact",
    audioFirst: false,
    minimalText: false,
    pictureChoices: false,
    guardianAssist: false,
    studyTools: true,
    subjectNav: "tabs",
    shellMaxWidth: 880,
    symbolSize: 18,
    tokens: MIDDLE_TOKENS,
  },
  secondary: {
    stage: "secondary",
    density: "compact",
    audioFirst: false,
    minimalText: false,
    pictureChoices: false,
    guardianAssist: false,
    studyTools: true,
    subjectNav: "tabs",
    shellMaxWidth: 960,
    symbolSize: 18,
    tokens: SENIOR_TOKENS,
  },
  senior_secondary: {
    stage: "senior_secondary",
    density: "compact",
    audioFirst: false,
    minimalText: false,
    pictureChoices: false,
    guardianAssist: false,
    studyTools: true,
    subjectNav: "tabs",
    shellMaxWidth: 960,
    symbolSize: 18,
    tokens: SENIOR_TOKENS,
  },
};

export function stagePreset(stage: LearnerStage): StagePreset {
  return STAGE_PRESETS[stage];
}

/** The inline style that applies a stage's token overlay to a subtree. */
export function stageStyle(stage: LearnerStage): CSSProperties {
  return { ...STAGE_PRESETS[stage].tokens } as CSSProperties;
}
