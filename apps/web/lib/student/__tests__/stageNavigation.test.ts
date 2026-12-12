// Grade/subject navigation for any grade in the pack: KG, G7 and G11 fixtures drive the stage, the
// bottom-nav destinations and the subject navigation, with nothing grade- or subject-specific
// compiled into the app (the last suite greps the student code for Grade-4 leftovers).
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SubjectNav } from "@/components/student/SubjectNav";

import { stagePreset } from "../../../design-system/stagePresets";
import { createTranslator, translate } from "../../i18n/translate";
import { pathView } from "../../progression/wire";
import { EARLY_NAV, FULL_NAV, isItemActive, navItemsForStage, STUDY_NAV } from "../navModel";
import { clearPackGrades, loadPackGrade, packGradeFromWire, rememberedPackGrade, rememberPackGrade } from "../packGrade";
import { selectSubject, showsSubjectNav, subjectGlyph, subjectSummaries } from "../subjectNav";
import { stageHandle } from "../useLearnerStage";
import { G11_PATH, G7_PATH, KG_PATH } from "./stageFixtures";

const PREF = ["en", "ur"];

describe("stage from the pack's path data", () => {
  it.each([
    ["KG", KG_PATH, "kindergarten", 0],
    ["G7", G7_PATH, "middle", 7],
    ["G11", G11_PATH, "senior_secondary", 11],
  ] as const)("%s -> %s", (_name, wire, stage, grade) => {
    // An enrolment grade that disagrees: the pack wins once it has loaded.
    const handle = stageHandle(packGradeFromWire(wire), 4);
    expect(handle).toMatchObject({ stage, gradeLevel: grade, source: "pack_grade" });
    expect(handle.preset).toBe(stagePreset(stage));
  });

  it("falls back to the enrolment grade before the path has loaded", () => {
    expect(stageHandle(null, 7).stage).toBe("middle");
    expect(stageHandle(null, 0).stage).toBe("kindergarten");
    expect(stageHandle(null, undefined).stage).toBe("primary");
  });

  it("uses the pack's own stage field as soon as the API sends one", () => {
    expect(stageHandle(packGradeFromWire({ ...G11_PATH, stage: "secondary" }), 11)).toMatchObject({ stage: "secondary", source: "pack_stage" });
  });
});

describe("pack grade memory", () => {
  afterEach(() => clearPackGrades());

  it("shares one request between concurrent callers and remembers the answer", async () => {
    const fetchPath = vi.fn(async () => G7_PATH);
    const [a, b] = await Promise.all([loadPackGrade("s1", fetchPath), loadPackGrade("s1", fetchPath)]);
    expect(a).toEqual({ grade: 7, gradeKey: "G7", stage: null });
    expect(b).toBe(a);
    await loadPackGrade("s1", fetchPath);
    expect(fetchPath).toHaveBeenCalledTimes(1);
    expect(rememberedPackGrade("s1")).toEqual(a);
  });

  it("uses what the Learn screen already fetched", async () => {
    rememberPackGrade("s2", KG_PATH);
    const fetchPath = vi.fn(async () => G11_PATH);
    expect((await loadPackGrade("s2", fetchPath)).gradeKey).toBe("KG");
    expect(fetchPath).not.toHaveBeenCalled();
  });

  it("lets a failed request be retried", async () => {
    const failing = vi.fn(async () => {
      throw new Error("offline");
    });
    await expect(loadPackGrade("s3", failing)).rejects.toThrow("offline");
    expect(rememberedPackGrade("s3")).toBeNull();
    expect((await loadPackGrade("s3", async () => G11_PATH)).grade).toBe(11);
  });
});

describe("bottom navigation by stage", () => {
  it("KG: the three early-years destinations", () => {
    expect(navItemsForStage("kindergarten")).toBe(EARLY_NAV);
    expect(EARLY_NAV.map((i) => translate("en", i.labelKey))).toEqual(["Today", "Progress", "Profile"]);
  });

  it("primary: the full browsing set", () => {
    expect(navItemsForStage("primary")).toBe(FULL_NAV);
  });

  it("G7 and G11: Study replaces Homework, still at most five", () => {
    for (const stage of ["middle", "secondary", "senior_secondary"] as const) {
      const items = navItemsForStage(stage);
      expect(items).toBe(STUDY_NAV);
      expect(items.length).toBeLessThanOrEqual(5);
    }
    expect(STUDY_NAV.map((i) => translate("en", i.labelKey))).toEqual(["Today", "Learn", "Study", "Progress", "Profile"]);
    expect(STUDY_NAV.map((i) => translate("ur", i.labelKey))).toEqual(["آج", "سیکھیں", "مطالعہ", "پیش رفت", "پروفائل"]);
  });

  it("highlights Study on the homework screen it holds", () => {
    const study = STUDY_NAV[2]!;
    expect(isItemActive("/student/study", study)).toBe(true);
    expect(isItemActive("/student/homework", study)).toBe(true);
    expect(isItemActive("/student/subjects", study)).toBe(false);
  });
});

describe("subject navigation from the pack", () => {
  const kg = pathView(KG_PATH, PREF);
  const g7 = pathView(G7_PATH, PREF);
  const g11 = pathView(G11_PATH, PREF);

  it("lists exactly the subjects each grade's pack sends, in its order", () => {
    expect(subjectSummaries(kg).map((s) => s.key)).toEqual(["early-literacy", "early-numeracy"]);
    expect(subjectSummaries(g7).map((s) => s.key)).toEqual(["science", "math", "english"]);
    expect(subjectSummaries(g11).map((s) => s.key)).toEqual(["physics", "chemistry"]);
  });

  it("counts lessons and units per subject", () => {
    const [science] = subjectSummaries(g7);
    expect(science).toMatchObject({ units: 1, lessons: 2, lessonsMastered: 1, lessonsPractised: 1, unitsCompleted: 0 });
    expect(subjectSummaries(g11)[0]).toMatchObject({ unitsCompleted: 1, lessonsMastered: 1 });
  });

  it("narrows the path to one subject, keeping everything for an unknown key", () => {
    expect(selectSubject(g7, "math").subjects.map((s) => s.key)).toEqual(["math"]);
    expect(selectSubject(g7, "history").subjects).toHaveLength(3);
    expect(selectSubject(g7, null)).toBe(g7);
  });

  it("shows subject navigation only when there is more than one subject", () => {
    expect(showsSubjectNav(g7)).toBe(true);
    expect(showsSubjectNav(selectSubject(g7, "math"))).toBe(false);
    expect(showsSubjectNav(null)).toBe(false);
  });

  it("makes a picture tile from the title in any script", () => {
    expect(subjectGlyph({ text: "Counting", locale: "en" })).toBe("C");
    expect(subjectGlyph({ text: "گنتی", locale: "ur" })).toBe("گ");
    expect(subjectGlyph(null)).toBe("•");
    expect(subjectGlyph(null, "🔢")).toBe("🔢");
  });

  it("KG renders big picture tiles; G7/G11 render compact subject tabs with counts", () => {
    const t = createTranslator("en");
    const kgHtml = renderToStaticMarkup(
      createElement(SubjectNav, { subjects: subjectSummaries(kg), selected: null, onSelect: () => {}, variant: stagePreset("kindergarten").subjectNav, ctx: { t } }),
    );
    expect(kgHtml).toContain('data-subject-nav="pictures"');
    expect(kgHtml).toContain("Pick a subject");
    expect(kgHtml).toContain("Letters and sounds");
    expect(kgHtml).not.toContain("lessons mastered");

    const g11Html = renderToStaticMarkup(
      createElement(SubjectNav, { subjects: subjectSummaries(g11), selected: "physics", onSelect: () => {}, variant: stagePreset("senior_secondary").subjectNav, ctx: { t } }),
    );
    expect(g11Html).toContain('data-subject-nav="tabs"');
    expect(g11Html).toContain("All subjects");
    expect(g11Html).toContain("1 of 1 lessons mastered");
    // Exactly one subject is pressed, and "All subjects" is not.
    expect(g11Html.match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(g11Html).toMatch(/aria-pressed="true"[^>]*>.*Physics/);
    // Every control is a real button (keyboard-operable) inside a labelled nav.
    expect(g11Html).toContain('<nav aria-label="Subjects"');
    expect(g11Html.match(/<button type="button"/g)).toHaveLength(3);
  });
});

describe("no Grade-4 hard-coding in the student experience", () => {
  const root = fileURLToPath(new URL("../../../", import.meta.url));
  const dirs = ["app/student", "components/student", "lib/student", "lib/learning"];
  const files = (dir: string): string[] =>
    readdirSync(join(root, dir)).flatMap((name) => {
      const rel = join(dir, name);
      if (name === "__tests__") return [];
      return statSync(join(root, rel)).isDirectory() ? files(rel) : /\.tsx?$/.test(name) ? [rel] : [];
    });

  it.each(dirs.flatMap(files))("%s has no grade-specific copy or subject list", (file) => {
    const source = readFileSync(join(root, file), "utf8");
    expect(source).not.toMatch(/Grade ?4|grade ?4\b|جماعت ?[4۴]|چوتھی جماعت/);
    expect(source).not.toMatch(/\[\s*"(math|maths|english|urdu|science)"\s*,/i);
  });
});
