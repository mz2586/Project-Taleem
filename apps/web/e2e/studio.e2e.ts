// Curriculum Studio: a subject author creates a draft through the form, completes it through the
// draft editor (prose, details, recorded audio, a diagram, activities, practice questions of every
// kind the learner scorer supports, homework, hints, misconceptions, remediation), and submits it for
// review; a different person (subject expert) reviews it. Staff accounts are synthetic, provisioned
// by global-setup.ts. Everything is created through the UI: no lesson is seeded for this spec.
import type { Browser, Locator, Page } from "@playwright/test";

import { WEB_URL, type StaffKey } from "./support/env";
import { expect, signInStaff, t, tap, test } from "./support/fixtures";

test.describe.configure({ mode: "serial" });

const OUTCOME = "MATH-G4-NB-01";
const LESSON_ID = `E2E-UI-DRAFT-${Date.now().toString(36).toUpperCase()}`;
const SVG = Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>');
const MP3 = Buffer.concat([Buffer.from("ID3"), Buffer.alloc(64)]);

type Both = { ur: string; en: string };
const both = (ur: string, en: string): Both => ({ ur, en });

async function staffPage(browser: Browser, who: StaffKey): Promise<Page> {
  const context = await browser.newContext({ baseURL: WEB_URL });
  await context.addInitScript(() => window.localStorage.setItem("taleem.uiLocale.v1", "en"));
  const page = await context.newPage();
  await signInStaff(page, "/studio", who);
  return page;
}

/** The decision form for one action on the lesson page (each action is its own form). */
function actionForm(page: Page, action: "submit" | "approve" | "request_changes") {
  const button = page.getByRole("button", { name: t(`studio.actions.${action}`), exact: true });
  return { form: page.locator("form").filter({ has: button }), button };
}

/** Fill one localized field (a text input per lesson locale, labelled "<field> · <locale>"). */
async function fillBoth(scope: Locator, field: string, value: Both): Promise<void> {
  for (const locale of ["ur", "en"] as const) {
    await scope.getByLabel(t("studio.sections.inLocale", { field, locale }), { exact: true }).fill(value[locale]);
  }
}

/** Open the add form of one section, let `fill` complete it, save, and wait for the new count. */
async function addEntry(page: Page, section: string, expected: number, fill: (form: Locator) => Promise<void>): Promise<void> {
  const name = t(`studio.sections.names.${section}` as Parameters<typeof t>[0]);
  const region = page.getByRole("region", { name, exact: true });
  await tap(region.getByRole("button", { name: t("studio.sections.addTo", { section: name }) }));
  const form = region.locator("form");
  await fill(form);
  await tap(form.getByRole("button", { name: t("studio.sections.save"), exact: true }));
  await expect(region.getByText(t("studio.sections.count", { count: expected }))).toBeVisible();
}

async function itemBasics(form: Locator, kind: string, stem: Both): Promise<void> {
  await form.getByLabel(t("studio.items.kind"), { exact: true }).selectOption(kind);
  await form.getByLabel(t("studio.items.objective"), { exact: true }).selectOption(OUTCOME);
  await fillBoth(form, t("studio.items.stem"), stem);
}

async function rows(form: Locator, key: "studio.items.option" | "studio.items.step" | "studio.items.left" | "studio.items.card", values: Both[]): Promise<void> {
  for (const [i, v] of values.entries()) await fillBoth(form, t(key, { n: i + 1 }), v);
}

let author: Page;

test.describe("studio author -> review", () => {
  test.afterAll(async () => {
    await author?.context().close();
  });

  test("author signs in and creates a draft through the form", async ({ browser }) => {
    author = await staffPage(browser, "author");
    await expect(author.getByRole("heading", { name: t("studio.queue.heading") })).toBeVisible();
    await expect(author.getByRole("banner")).toContainText(`· ${t("studio.roles.subject_author")}`);

    const form = author.getByRole("region", { name: t("studio.draft.heading") });
    await form.getByLabel(t("studio.draft.lessonId")).fill(LESSON_ID);
    await form.getByLabel(t("studio.draft.pack")).selectOption("PK-NCP"); // the demo cohort's pack
    await form.getByLabel(t("studio.draft.title", { locale: "English · en" })).fill("[E2E synthetic] Draft from the form");
    await form.getByLabel(t("studio.draft.grade")).selectOption("G4");
    await form.getByLabel(t("studio.draft.subject")).selectOption("math");
    await form.getByLabel(t("studio.draft.outcomes")).fill(OUTCOME);
    await tap(form.getByRole("button", { name: t("studio.draft.create") }));
    await expect(form.getByText(t("studio.draft.created", { id: LESSON_ID }))).toBeVisible();

    // A title-only draft is honestly not submittable: the checks fail and Submit is disabled.
    await author.goto(`/studio/lessons/${encodeURIComponent(LESSON_ID)}`);
    await expect(author.getByRole("heading", { name: t("studio.edit.heading") })).toBeVisible();
    await expect(author.getByText(t("studio.sections.draftOnly"))).toBeVisible();
    await tap(author.getByRole("button", { name: t("studio.lesson.validate") }));
    await expect(author.getByText(t("studio.lesson.validationFailed"))).toBeVisible();
    const submit = actionForm(author, "submit");
    await expect(submit.form.getByText(t("studio.actions.reason.validationFailing"))).toBeVisible();
    await expect(submit.button).toBeDisabled();
  });

  test("author completes the draft through the editor", async () => {
    // 1. Localized prose (short sentences: the readability gate measures them).
    const prose = author.getByRole("region", { name: t("studio.edit.heading") });
    const texts: Record<string, Both> = {
      title: both("[E2E مصنوعی] بڑے اعداد", "[E2E synthetic] Draft from the form"),
      description: both("ہم بڑے اعداد پڑھیں گے۔", "We will read big numbers."),
      teacher_script: both("دہائیاں گنیں۔", "Count the tens."),
      student_explanation: both("ہر ہندسے کی ایک قدر ہے۔ دس اکائیاں ایک دہائی ہیں۔", "Each digit has a value. Ten ones make a ten."),
      summary: both("ہم نے مقامی قدر سیکھی۔", "We learned place value."),
      revision_notes: both("مقامی قدر دہرائیں۔", "Revise place value."),
      parent_notes: both("گھر پر اعداد پڑھیں۔", "Read numbers at home."),
      mentor_notes: both("دہائیوں پر دھیان دیں۔", "Watch the tens."),
      accessibility_notes: both("آڈیو موجود ہے۔", "Audio is available."),
    };
    for (const [field, value] of Object.entries(texts)) {
      const group = prose.getByRole("group", { name: t(`studio.edit.fields.${field}` as Parameters<typeof t>[0]), exact: true });
      await group.getByLabel("ur", { exact: true }).fill(value.ur);
      await group.getByLabel("en", { exact: true }).fill(value.en);
    }
    await tap(prose.getByRole("button", { name: t("studio.edit.save") }));
    await expect(prose.getByText(t("studio.edit.saved"), { exact: true })).toBeVisible();

    // 2. Keywords, offline package, AI teaching object; then the Urdu recording.
    const details = author.getByRole("region", { name: t("studio.details.heading") });
    await details.getByLabel(t("studio.details.keywords")).fill("numbers, place value");
    await details.getByLabel(t("studio.details.offlinePackage")).fill(`pkg/${LESSON_ID}`);
    await details.getByLabel(t("studio.details.teachingStrategy")).fill("Concrete first, then symbols.");
    await details.getByLabel(t("studio.details.questioningStrategy")).fill("Ask what each digit is worth.");
    await details.getByLabel(t("studio.details.hintPolicy")).fill("Graduated; never the answer first.");
    await details.getByLabel(t("studio.details.escalationRules")).fill("Distress -> mentor");
    await details.getByLabel(t("studio.details.forbiddenBehaviours")).fill("Give the answer\nClaim to be human");
    await tap(details.getByRole("button", { name: t("studio.details.save") }));
    await expect(details.getByText(t("studio.edit.saved"), { exact: true })).toBeVisible();
    await details.getByLabel(t("studio.details.audioFor", { locale: "ur" }), { exact: true }).setInputFiles({ name: "ur.mp3", mimeType: "audio/mpeg", buffer: MP3 });
    await tap(details.getByRole("button", { name: t("studio.details.audioUploadFor", { locale: "ur" }) }));
    await expect(details.getByText(t("studio.details.audioAttached"), { exact: true })).toBeVisible();

    // 3. A diagram: registered (and scanned) through the media registry, then added.
    await addEntry(author, "visual_concepts", 1, async (form) => {
      await fillBoth(form, t("studio.sections.fields.altText"), both("دس دس کے گروہ", "Groups of ten"));
      await form.getByLabel(t("studio.sections.fields.file"), { exact: true }).setInputFiles({ name: "tens.svg", mimeType: "image/svg+xml", buffer: SVG });
      await tap(form.getByRole("button", { name: t("studio.sections.fields.upload") }));
      await expect(form.getByText(t("studio.sections.uploaded", { id: "" }).trim())).toBeVisible();
    });

    // 4. Items of every kind the scorer supports: sort (activity), choose, fill, order, match
    //    (practice), true/false (homework).
    await addEntry(author, "interactive_activities", 1, async (form) => {
      await itemBasics(form, "sort", both("جفت اور طاق الگ کریں۔", "Sort even and odd."));
      await rows(form, "studio.items.card", [both("۲", "2"), both("۳", "3"), both("۴", "4")]);
      await fillBoth(form, t("studio.items.group", { n: 1 }), both("جفت", "even"));
      await fillBoth(form, t("studio.items.group", { n: 2 }), both("طاق", "odd"));
      await form.getByLabel(t("studio.items.groupOf", { n: 2 }), { exact: true }).selectOption("1");
    });
    await addEntry(author, "practice_questions", 1, async (form) => {
      await itemBasics(form, "mcq", both("سب سے بڑا عدد کون سا ہے؟", "Which number is biggest?"));
      await rows(form, "studio.items.option", [both("۱۲", "12"), both("۴۵", "45"), both("۳۰", "30")]);
      await form.getByLabel(t("studio.items.correct"), { exact: true }).selectOption("1");
    });
    await addEntry(author, "practice_questions", 2, async (form) => {
      await itemBasics(form, "fill", both("۴۰ کے بعد کیا آتا ہے؟", "What comes after 40?"));
      await form.getByLabel(t("studio.items.answer"), { exact: true }).fill("41");
      await form.getByLabel(t("studio.items.variants"), { exact: true }).fill("forty-one");
    });
    await addEntry(author, "practice_questions", 3, async (form) => {
      await itemBasics(form, "order", both("چھوٹے سے بڑا ترتیب دیں۔", "Order from smallest."));
      await rows(form, "studio.items.step", [both("۱۰", "10"), both("۲۰", "20"), both("۳۰", "30")]);
    });
    await addEntry(author, "practice_questions", 4, async (form) => {
      await itemBasics(form, "match", both("جوڑے بنائیں۔", "Match them."));
      await rows(form, "studio.items.left", [both("دس", "ten"), both("بیس", "twenty")]);
      await fillBoth(form, t("studio.items.right", { n: 1 }), both("۱۰", "10"));
      await fillBoth(form, t("studio.items.right", { n: 2 }), both("۲۰", "20"));
    });
    await addEntry(author, "homework", 1, async (form) => {
      await itemBasics(form, "true_false", both("۱۰۰ بڑا ہے ۹۹ سے۔", "100 is bigger than 99."));
      await rows(form, "studio.items.option", [both("درست", "True"), both("غلط", "False")]);
    });

    // 5. Hints, a misconception and a remediation route.
    await addEntry(author, "hints", 1, async (form) => {
      await fillBoth(form, t("studio.sections.fields.hint"), both("دہائیاں گنیں۔", "Count the tens."));
    });
    await addEntry(author, "common_misconceptions", 1, async (form) => {
      await fillBoth(form, t("studio.sections.fields.misconception"), both("لمبا عدد بڑا ہے", "A longer number is bigger"));
      await fillBoth(form, t("studio.sections.fields.correction"), both("قدر دیکھیں", "Compare place values"));
    });
    await addEntry(author, "adaptive_remediation", 1, async (form) => {
      await form.getByLabel(t("studio.sections.fields.signal"), { exact: true }).fill("misses_prerequisite:MATH-G3-N-01");
      await form.getByLabel(t("studio.sections.fields.remediationRef"), { exact: true }).fill("MATH-G3-N-01");
    });

    // 6. A wording edit keeps the hidden answer key.
    const practice = author.getByRole("region", { name: t("studio.sections.names.practice_questions"), exact: true });
    await tap(practice.getByRole("button", { name: t("studio.sections.editEntry", { section: t("studio.sections.names.practice_questions"), n: 1 }) }));
    await expect(practice.getByText(t("studio.items.keyHidden"))).toBeVisible();
    await fillBoth(practice.locator("form"), t("studio.items.stem"), both("کون سا عدد سب سے بڑا ہے؟", "Which is the biggest number?"));
    await tap(practice.locator("form").getByRole("button", { name: t("studio.sections.save"), exact: true }));
    await expect(practice.getByText("Which is the biggest number?")).toBeVisible();
  });

  test("author submits the completed draft for review", async () => {
    await expect(author.getByText(`${t("studio.lesson.stage")}: ${t("studio.stages.draft")}`)).toBeVisible();
    await tap(author.getByRole("button", { name: t("studio.lesson.validate") }));
    await expect(author.getByText(t("studio.lesson.validationOk"))).toBeVisible();
    const submit = actionForm(author, "submit");
    await submit.form.getByLabel(t("studio.actions.noteOptional")).fill("E2E synthetic submission.");
    await tap(submit.button);
    await expect(author.getByText(t("studio.actions.done"))).toBeVisible();
    await expect(author.getByText(`${t("studio.lesson.stage")}: ${t("studio.stages.subject_expert")}`)).toBeVisible();
    // Submitted, not approved: the editors are gone and nothing was certified by a human.
    await expect(author.getByRole("heading", { name: t("studio.sections.heading") })).toBeHidden();
  });

  test("subject expert finds it in their queue and approves the stage", async ({ browser }) => {
    const reviewer = await staffPage(browser, "reviewer");
    try {
      // The queue opens on the reviewer's own stage.
      await expect(reviewer.getByRole("button", { name: new RegExp(`^${t("studio.stages.subject_expert")} \\(1\\)`) })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
      await tap(reviewer.getByRole("link", { name: LESSON_ID }));
      await reviewer.waitForURL(`**/studio/lessons/${LESSON_ID}`);
      // Reviewers never get the draft editors.
      await expect(reviewer.getByRole("heading", { name: t("studio.sections.heading") })).toBeHidden();

      const approve = actionForm(reviewer, "approve");
      await expect(approve.button).toBeEnabled();
      // A human decision needs a written reason: an empty one is refused in the form.
      await tap(approve.button);
      await expect(approve.form.getByText(t("studio.actions.noteRequired"))).toBeVisible();
      await approve.form.getByLabel(t("studio.actions.note")).fill("E2E synthetic review: content checked against the SLO.");
      await tap(approve.button);
      await expect(reviewer.getByText(t("studio.actions.done"))).toBeVisible();
      await expect(reviewer.getByText(`${t("studio.lesson.stage")}: ${t("studio.stages.educational_qa")}`)).toBeVisible();
    } finally {
      await reviewer.context().close();
    }
  });
});
