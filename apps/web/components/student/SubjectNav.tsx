// Subject navigation for the Learn screen, in the learner's stage style (design-system/stagePresets):
//  - "pictures" (kindergarten): big picture tiles, a title and nothing else to read;
//  - "list" (primary): a wrapping row of subject buttons;
//  - "tabs" (middle and up): a compact row with each subject's mastery count, plus "All subjects".
// Every entry is a native <button aria-pressed> inside a labelled <nav>: keyboard- and
// screen-reader-operable with no script beyond the click. Subjects come from the pack (./subjectNav).
// Presentational and server-safe (no hooks); `listen` lets the page add read-aloud per subject.
import type { ReactNode } from "react";

import { LocalText } from "@/components/progression/parts";
import type { SubjectNavStyle } from "@/design-system/stagePresets";
import type { SubjectSummary } from "@/lib/student/subjectNav";
import type { StageViewContext } from "@/lib/student/studyTools";

const base = {
  minHeight: "var(--size-touch-min)",
  minWidth: "var(--size-touch-min)",
  borderRadius: "var(--radius-md)",
  border: "2px solid var(--color-focus-ring)",
  font: "inherit",
  cursor: "pointer",
  padding: "var(--space-2) var(--space-3)",
} as const;

function pressedStyle(pressed: boolean) {
  return pressed
    ? { background: "var(--color-brand)", color: "var(--color-on-brand)", borderColor: "var(--color-brand)", fontWeight: 700 }
    : { background: "var(--color-bg-canvas)", color: "var(--color-text-primary)" };
}

export interface SubjectNavProps {
  subjects: readonly SubjectSummary[];
  selected: string | null;
  onSelect: (key: string | null) => void;
  variant: SubjectNavStyle;
  ctx: Pick<StageViewContext, "t">;
  listen?: (subject: SubjectSummary) => ReactNode;
}

export function SubjectNav({ subjects, selected, onSelect, variant, ctx, listen }: SubjectNavProps) {
  const { t } = ctx;
  const title = (s: SubjectSummary) => (s.title ? <LocalText value={s.title} /> : <span>{t("student.stage.subjects.untitled")}</span>);

  if (variant === "pictures") {
    return (
      <nav aria-label={t("student.stage.subjects.navLabel")} data-subject-nav="pictures">
        <h2 style={{ margin: "0 0 var(--space-2)", fontSize: "var(--font-size-body-min-urdu)" }}>{t("student.stage.subjects.pickTitle")}</h2>
        <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(140px, 1fr))", gap: "var(--space-3)" }}>
          {subjects.map((s) => {
            const pressed = selected === s.key;
            return (
              <li key={s.key} style={{ display: "grid", gap: "var(--space-1)", justifyItems: "center" }}>
                <button
                  type="button"
                  aria-pressed={pressed}
                  onClick={() => onSelect(pressed ? null : s.key)}
                  style={{ ...base, ...pressedStyle(pressed), width: "100%", minHeight: "120px", display: "grid", justifyItems: "center", alignContent: "center", gap: "var(--space-2)" }}
                >
                  <span aria-hidden="true" style={{ fontSize: "48px", lineHeight: 1 }}>
                    {s.glyph}
                  </span>
                  {title(s)}
                </button>
                {listen ? listen(s) : null}
              </li>
            );
          })}
        </ul>
      </nav>
    );
  }

  const compact = variant === "tabs";
  return (
    <nav aria-label={t("student.stage.subjects.navLabel")} data-subject-nav={variant}>
      <ul
        style={{
          listStyle: "none",
          margin: 0,
          padding: 0,
          display: "flex",
          gap: "var(--space-2)",
          // Tabs scroll sideways on a narrow phone instead of wrapping into a tall block.
          flexWrap: compact ? "nowrap" : "wrap",
          overflowX: compact ? "auto" : undefined,
        }}
      >
        <li style={{ flexShrink: 0 }}>
          <button type="button" aria-pressed={selected === null} onClick={() => onSelect(null)} style={{ ...base, ...pressedStyle(selected === null) }}>
            {t("student.stage.subjects.all")}
          </button>
        </li>
        {subjects.map((s) => {
          const pressed = selected === s.key;
          return (
            <li key={s.key} style={{ flexShrink: 0 }}>
              <button
                type="button"
                aria-pressed={pressed}
                onClick={() => onSelect(s.key)}
                style={{ ...base, ...pressedStyle(pressed), display: "inline-grid", gap: "2px", textAlign: "start" }}
              >
                {title(s)}
                {compact ? (
                  <span style={{ fontSize: "var(--font-size-body-min)", fontWeight: 400 }}>
                    {t("student.stage.subjects.lessonsMastered", { mastered: s.lessonsMastered, total: s.lessons })}
                  </span>
                ) : null}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
