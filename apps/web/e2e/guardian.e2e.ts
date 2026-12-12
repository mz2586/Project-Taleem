// Guardian: sign in, enrol a synthetic child and give consent, then read a child's progress.
// The demo guardian and "Demo Learner" (with eight lessons of seeded history) come from
// tools/demo_cohort.py; the child enrolled here is new on every run (fresh database).
import { DEMO } from "./support/env";
import { expect, signInGuardian, t, tap, test } from "./support/fixtures";

test.describe.configure({ mode: "serial" });

test.describe("guardian", () => {
  test.beforeEach(async ({ page }) => {
    await signInGuardian(page);
  });

  test("signs in and sees the family dashboard", async ({ page }) => {
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByText(DEMO.learnerName, { exact: true }).first()).toBeVisible();
    await expect(page.getByRole("link", { name: t("guardian.dashboard.viewProgress") }).first()).toBeVisible();
  });

  test("enrols a synthetic child and gives consent", async ({ page }) => {
    const name = `E2E Child ${Date.now().toString(36)}`;
    await page.goto("/guardian/family");
    await expect(page.getByRole("heading", { name: t("guardian.enrol.title") })).toBeVisible();
    await page.getByLabel(t("guardian.enrol.name")).fill(name);
    await page.getByLabel(t("guardian.enrol.pin")).fill("5831");
    await tap(page.getByRole("button", { name: t("guardian.enrol.submit") }));

    const child = page.getByRole("region", { name, exact: true });
    await expect(child).toBeVisible();
    await expect(child).toContainText(t("guardian.consent.status.notGiven"));

    // The scope needed to learn is the one that unlocks sign-in; it may already be pre-ticked.
    const required = child.getByRole("group", { name: t("guardian.consent.requiredLegend") }).getByRole("checkbox");
    for (const box of await required.all()) if (!(await box.isChecked())) await box.check();
    await tap(child.getByRole("button", { name: t("guardian.consent.give") }));

    await expect(child).toContainText(t("guardian.consent.status.given"));
    await expect(child).toContainText(t("guardian.access.given"));
    await expect(child.getByRole("button", { name: t("guardian.consent.stop") })).toBeEnabled();
  });

  test("reads the demo learner's progress", async ({ page }) => {
    // Only a child with learning history has a progress link: the seeded demo learner. (The child
    // enrolled above has none yet.) Cards are plain containers, so the link is found page-wide.
    await expect(page.getByRole("heading", { name: DEMO.learnerName, exact: true })).toBeVisible();
    const progress = page.getByRole("link", { name: t("guardian.dashboard.viewProgress") });
    await expect(progress).toHaveCount(1);
    await tap(progress);
    await page.waitForURL("**/guardian/children/**");
    await expect(page.getByRole("heading", { level: 1, name: t("guardian.child.title", { name: DEMO.learnerName }) })).toBeVisible();
    // Seeded history (16 sessions in Sept-Oct 2026): the timeline is not the empty state.
    await expect(page.getByRole("heading", { name: t("guardian.child.timelineTitle") })).toBeVisible();
    await expect(page.getByText(t("guardian.child.timelineEmpty"))).toHaveCount(0);
    await expect(page.getByText(t("guardian.child.noDataTitle"))).toHaveCount(0);
    await expect(page.getByText(prefixOf("guardian.child.timelineEntry")).first()).toBeVisible();
  });
});

function prefixOf(key: "guardian.child.timelineEntry"): string {
  // "{date} — answers: {attempts}, …": the stable middle part of every timeline row.
  return t(key, { date: "", attempts: "", correct: "" }).split(",")[0]!.replace(/^\s*—\s*/, "").trim();
}
