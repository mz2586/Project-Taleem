// Curriculum Studio: a subject author creates a draft and submits a complete one for review; a
// different person (subject expert) reviews it. Staff accounts are synthetic, provisioned by
// global-setup.ts; the complete draft comes from e2e/support/seed_studio_draft.py because no UI or
// API route can add visuals, activities or practice questions to a draft (see that file).
import type { Browser, Page } from "@playwright/test";

import { STUDIO_DRAFT_ID, WEB_URL, type StaffKey } from "./support/env";
import { expect, signInStaff, t, tap, test } from "./support/fixtures";

test.describe.configure({ mode: "serial" });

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

let author: Page;

test.describe("studio author -> review", () => {
  test.afterAll(async () => {
    await author?.context().close();
  });

  test("author signs in and creates a draft through the form", async ({ browser }) => {
    author = await staffPage(browser, "author");
    await expect(author.getByRole("heading", { name: t("studio.queue.heading") })).toBeVisible();
    await expect(author.getByRole("banner")).toContainText(`· ${t("studio.roles.subject_author")}`);

    const id = `E2E-UI-DRAFT-${Date.now().toString(36).toUpperCase()}`;
    const form = author.getByRole("region", { name: t("studio.draft.heading") });
    await form.getByLabel(t("studio.draft.lessonId")).fill(id);
    const pack = form.getByLabel(t("studio.draft.pack"));
    await pack.selectOption("PK-NCP"); // the demo cohort's pack (Pakistan National Curriculum)
    await form.getByLabel(t("studio.draft.title", { locale: "English · en" })).fill("[E2E synthetic] Draft from the form");
    await form.getByLabel(t("studio.draft.grade")).selectOption("G4");
    await form.getByLabel(t("studio.draft.subject")).selectOption("math");
    await form.getByLabel(t("studio.draft.outcomes")).fill("MATH-G4-NB-01");
    await tap(form.getByRole("button", { name: t("studio.draft.create") }));
    await expect(form.getByText(t("studio.draft.created", { id }))).toBeVisible();

    // A title-only draft is honestly not submittable: the checks fail and Submit is disabled.
    await author.goto(`/studio/lessons/${encodeURIComponent(id)}`);
    await expect(author.getByRole("heading", { name: t("studio.edit.heading") })).toBeVisible();
    await tap(author.getByRole("button", { name: t("studio.lesson.validate") }));
    await expect(author.getByText(t("studio.lesson.validationFailed"))).toBeVisible();
    const submit = actionForm(author, "submit");
    await expect(submit.form.getByText(t("studio.actions.reason.validationFailing"))).toBeVisible();
    await expect(submit.button).toBeDisabled();
  });

  test("author submits a complete draft for review", async () => {
    await author.goto(`/studio/lessons/${encodeURIComponent(STUDIO_DRAFT_ID)}`);
    await expect(author.getByText(`${t("studio.lesson.stage")}: ${t("studio.stages.draft")}`)).toBeVisible();
    await tap(author.getByRole("button", { name: t("studio.lesson.validate") }));
    await expect(author.getByText(t("studio.lesson.validationOk"))).toBeVisible();
    const submit = actionForm(author, "submit");
    await submit.form.getByLabel(t("studio.actions.noteOptional")).fill("E2E synthetic submission.");
    await tap(submit.button);
    await expect(author.getByText(t("studio.actions.done"))).toBeVisible();
    await expect(author.getByText(`${t("studio.lesson.stage")}: ${t("studio.stages.subject_expert")}`)).toBeVisible();
  });

  test("subject expert finds it in their queue and approves the stage", async ({ browser }) => {
    const reviewer = await staffPage(browser, "reviewer");
    try {
      // The queue opens on the reviewer's own stage.
      await expect(reviewer.getByRole("button", { name: new RegExp(`^${t("studio.stages.subject_expert")} \\(1\\)`) })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
      await tap(reviewer.getByRole("link", { name: STUDIO_DRAFT_ID }));
      await reviewer.waitForURL(`**/studio/lessons/${STUDIO_DRAFT_ID}`);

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
