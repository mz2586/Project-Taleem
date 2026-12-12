// Pure navigation model for the student bottom nav — no React, unit-testable.
//
// Destinations follow the learner's school stage (lib/learning/stage.ts): kindergarten sees the
// fewest (less to reason about for the youngest learners); primary gets the full browsing set;
// middle, secondary and senior secondary swap Homework for "Study" — the hub that holds the study
// planner, revision queue, exam preparation and homework. Always ≤5 (STUDENT_EXPERIENCE §3).
// Active-state detection is a prefix match so a nested route (e.g. /student/today/detail) still
// highlights its top-level destination.

import type { MessageKey } from "../i18n/messages";
import type { LearnerStage } from "../learning/stage";
import type { GradeBand } from "./config";

// Icons are decorative (aria-hidden; the visible label carries the meaning, so WCAG 1.4.11 does not
// apply to them). The BMP symbols still carry U+FE0E (text presentation) so they render as glyphs in
// the CSS colour — ink 16.96:1, brand 4.96:1 (high-contrast 7.35:1) on canvas — rather than as a
// platform emoji whose colours we do not control. 📚 and 👤 have no text presentation and render as
// emoji on every platform; they are decorative in the same way.
export interface NavItem {
  href: string;
  /** Catalog key of the visible label (translated by the view). */
  labelKey: MessageKey;
  symbol: string;
  /** Other routes that belong to this destination (highlight it there too). */
  also?: readonly string[];
}

export const FULL_NAV: readonly NavItem[] = [
  { href: "/student/today", labelKey: "student.nav.today", symbol: "\u2600\uFE0E" },
  { href: "/student/subjects", labelKey: "student.nav.learn", symbol: "📚" },
  { href: "/student/homework", labelKey: "student.nav.homework", symbol: "\u270E\uFE0E" },
  { href: "/student/progress", labelKey: "student.nav.progress", symbol: "\u25B2\uFE0E" },
  { href: "/student/profile", labelKey: "student.nav.profile", symbol: "👤" },
];

// Early band: Today / Progress / Profile only (a subset of FULL, same objects so labels stay in sync).
export const EARLY_NAV: readonly NavItem[] = [FULL_NAV[0]!, FULL_NAV[3]!, FULL_NAV[4]!];

export const STUDY_ITEM: NavItem = {
  href: "/student/study",
  labelKey: "student.stage.nav.study",
  symbol: "☷︎",
  also: ["/student/homework"],
};

// Middle and up: Today / Learn / Study / Progress / Profile (Homework is reached from the Study hub).
export const STUDY_NAV: readonly NavItem[] = [FULL_NAV[0]!, FULL_NAV[1]!, STUDY_ITEM, FULL_NAV[3]!, FULL_NAV[4]!];

/** Legacy navigation by the server's coarse grade band. Screens use `navItemsForStage`. */
export function navItemsFor(band: GradeBand): readonly NavItem[] {
  return band === "early" ? EARLY_NAV : FULL_NAV;
}

export function navItemsForStage(stage: LearnerStage): readonly NavItem[] {
  if (stage === "kindergarten") return EARLY_NAV;
  if (stage === "primary") return FULL_NAV;
  return STUDY_NAV;
}

export function isActive(pathname: string | null | undefined, href: string): boolean {
  return pathname ? pathname.startsWith(href) : false;
}

/** Whether a destination is the current one: its own route or one of the routes it holds. */
export function isItemActive(pathname: string | null | undefined, item: NavItem): boolean {
  return isActive(pathname, item.href) || (item.also ?? []).some((href) => isActive(pathname, href));
}
