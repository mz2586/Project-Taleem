// Report cards across roles (REPORT_CARD_CONTRACT.md): the demo guardian opens the demo learner's
// report cards (system-issued and seeded by tools/demo_cohort.py), opens one and marks it as seen;
// the learner then finds the very same card under "My report cards". Synthetic data only.
import { DEMO, WEB_URL } from "./support/env";
import { demoFamily, expect, signInGuardian, signInLearner, t, tap, test } from "./support/fixtures";

test("the guardian opens and acknowledges an issued card; the learner sees the same card", async ({ page, browser }) => {
  test.setTimeout(120_000);
  await signInGuardian(page);

  // The demo learner's page (the only child with history has a progress link), then its cards.
  await tap(page.getByRole("link", { name: t("guardian.dashboard.viewProgress") }).first());
  await page.waitForURL("**/guardian/children/**");
  await page.goto(`${new URL(page.url()).pathname}/report-cards`);
  const list = page.getByRole("list", { name: t("guardian.reportCards.listLabel") });
  await expect(list).toBeVisible();
  const cards = list.getByRole("link");
  expect(await cards.count(), "the seeded system-issued cards are listed").toBeGreaterThanOrEqual(2);

  await tap(cards.first());
  await page.waitForURL("**/report-cards/**");
  const cardId = decodeURIComponent(new URL(page.url()).pathname.split("/").pop() ?? "");
  expect(cardId).not.toBe("");
  const acknowledge = page.getByRole("button", { name: t("common.reportCard.acknowledge") });
  if (await acknowledge.isVisible()) {
    await tap(acknowledge);
    await expect(page.getByText(t("common.reportCard.ackDone"))).toBeVisible();
  }
  // Seen either way (now, or by the seeded acknowledgement); the list says so after a reload.
  await page.reload();
  await expect(acknowledge).toHaveCount(0);

  // The learner sees the same card in their own list.
  const { familyCode } = await demoFamily();
  const child = await browser.newContext({ baseURL: WEB_URL });
  await child.addInitScript(() => window.localStorage.setItem("taleem.uiLocale.v1", "en"));
  const learner = await child.newPage();
  try {
    await signInLearner(learner, familyCode, DEMO.learnerName, DEMO.learnerPin);
    await learner.goto("/student/report-cards");
    await expect(learner.getByRole("heading", { name: t("student.reportCards.title"), level: 1 })).toBeVisible();
    const same = learner.locator(`a[href$="/student/report-cards/${encodeURIComponent(cardId)}"]`);
    await expect(same).toHaveCount(1);
    await tap(same);
    await learner.waitForURL(`**/student/report-cards/${encodeURIComponent(cardId)}`);
    await expect(learner.getByRole("button", { name: t("common.reportCard.acknowledge") })).toHaveCount(0);
  } finally {
    await child.close();
  }
});
