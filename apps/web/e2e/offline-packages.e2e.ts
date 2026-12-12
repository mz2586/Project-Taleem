// Offline curriculum packages ("Save a whole subject", /student/offline/packages) as the synthetic
// demo learner: the grade's subjects are listed from the API, one is downloaded through the package
// manager (signed manifest checked in the browser: trust-on-first-use, as no key is pinned in this
// build), shown as on this phone, then removed again.
import { DEMO } from "./support/env";
import { demoFamily, expect, prefix, signInLearner, t, tap, test } from "./support/fixtures";

test("saves a whole subject to the phone and removes it", async ({ page }) => {
  test.setTimeout(180_000);
  const { familyCode } = await demoFamily();
  await signInLearner(page, familyCode, DEMO.learnerName, DEMO.learnerPin);

  await page.goto("/student/offline/packages");
  await expect(page.getByRole("heading", { name: t("offlinePackages.title"), level: 1 })).toBeVisible();
  await expect(page.getByText(t("offlinePackages.nothingTitle"))).toHaveCount(0);
  // The demo learner is in grade 4: its packages are grouped under that grade's heading.
  await expect(page.getByRole("heading", { name: t("offlinePackages.grade", { grade: "4" }), level: 2 })).toBeVisible();

  const save = page.getByRole("button", { name: t("offlinePackages.save"), exact: true });
  await expect(save.first()).toBeVisible();
  const available = await save.count();
  await tap(save.first());

  const saved = page.getByText(t("offlinePackages.saved"), { exact: false });
  await expect(saved.first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(save).toHaveCount(available - 1);
  await expect(page.getByText(prefix("offlinePackages.storageUsed"))).toBeVisible();

  // Still there after a reload: it lives in this browser's storage, not in page state.
  await page.reload();
  await expect(saved.first()).toBeVisible();

  await tap(page.getByRole("button", { name: t("offlinePackages.remove"), exact: true }).first());
  await expect(page.getByText(t("offlinePackages.removed"))).toBeVisible();
  await expect(save).toHaveCount(available);
});
