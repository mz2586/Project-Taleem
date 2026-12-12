// What works without a connection, and what honestly needs one (AI_TEACHER_OFFLINE.md §1).
//
// Three tiers:
//   deterministic — templated, curriculum-grounded teaching from the signed package on the phone
//                   (explanation, worked examples, hints, practice). Fully available offline.
//   server        — the answer is captured on the phone and confirmed by the server later
//                   (grading, homework sent to a teacher, unit-check answers): "saved for later".
//   generative    — the CLOUD-ONLY tier: a model call ("explain it another way", "ask your
//                   teacher", a tutoring turn). There is no generative model on the phone, ever
//                   (AR-C-06); offline this is "needs connection" and is labelled as such.
// The adaptive plan is server-derived and shown from cache ("as of …") when offline.
//
// Pure + framework-free so every screen (and its tests) reads the same answer.

export type FeatureTier = "deterministic" | "server" | "generative";

export type LiveFeature =
  | "lesson_explanation"
  | "worked_examples"
  | "hints"
  | "practice"
  | "lesson_media"
  | "grading"
  | "homework_send"
  | "unit_check_answer"
  | "adaptive_plan"
  | "explain_another_way"
  | "ask_teacher"
  | "tutoring_turn";

/** available: works now · saved_for_later: captured here, confirmed online · cached: last copy ·
 * needs_connection: cannot run without the internet (the cloud AI tier). */
export type FeatureState = "available" | "saved_for_later" | "cached" | "needs_connection";

interface FeatureSpec {
  tier: FeatureTier;
  offline: FeatureState;
}

export const FEATURES: Readonly<Record<LiveFeature, FeatureSpec>> = {
  lesson_explanation: { tier: "deterministic", offline: "available" },
  worked_examples: { tier: "deterministic", offline: "available" },
  hints: { tier: "deterministic", offline: "available" },
  practice: { tier: "deterministic", offline: "available" },
  lesson_media: { tier: "deterministic", offline: "available" },
  grading: { tier: "server", offline: "saved_for_later" },
  homework_send: { tier: "server", offline: "saved_for_later" },
  unit_check_answer: { tier: "server", offline: "saved_for_later" },
  adaptive_plan: { tier: "server", offline: "cached" },
  explain_another_way: { tier: "generative", offline: "needs_connection" },
  ask_teacher: { tier: "generative", offline: "needs_connection" },
  tutoring_turn: { tier: "generative", offline: "needs_connection" },
};

export function featureTier(feature: LiveFeature): FeatureTier {
  return FEATURES[feature].tier;
}

/** True for the cloud-only generative tier (always labelled as such, online or not). */
export function isCloudOnly(feature: LiveFeature): boolean {
  return FEATURES[feature].tier === "generative";
}

/** The state of a feature given connectivity. Online, everything is available. */
export function featureState(feature: LiveFeature, online: boolean): FeatureState {
  return online ? "available" : FEATURES[feature].offline;
}

/** Whether a control for `feature` should be enabled (a needs-connection control is disabled,
 * never hidden: the child sees it exists and why it waits). */
export function featureEnabled(feature: LiveFeature, online: boolean): boolean {
  return featureState(feature, online) !== "needs_connection";
}

/** Features grouped for a "what works offline" panel, in a stable order. */
export function offlineMatrix(online: boolean): Array<{ feature: LiveFeature; tier: FeatureTier; state: FeatureState }> {
  return (Object.keys(FEATURES) as LiveFeature[]).map((feature) => ({
    feature,
    tier: FEATURES[feature].tier,
    state: featureState(feature, online),
  }));
}
