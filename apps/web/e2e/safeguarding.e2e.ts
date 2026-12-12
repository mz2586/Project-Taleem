// Safeguarding: a child uses "Tell a grown-up"; the concern reaches the safeguarding lead's queue,
// and only the safeguarding role can open that queue. All accounts are synthetic.
import type { Browser, Page } from "@playwright/test";

import { WEB_URL } from "./support/env";
import { demoFamily, expect, signInLearner, signInStaff, t, tap, test } from "./support/fixtures";

test.describe.configure({ mode: "serial" });

async function freshPage(browser: Browser): Promise<Page> {
  const context = await browser.newContext({ baseURL: WEB_URL });
  await context.addInitScript(() => window.localStorage.setItem("taleem.uiLocale.v1", "en"));
  return context.newPage();
}

test.describe("safeguarding", () => {
  test("a child raises a concern with Tell a grown-up", async ({ browser }) => {
    const child = await freshPage(browser);
    try {
      const { familyCode } = await demoFamily();
      await signInLearner(child, familyCode);
      await tap(child.getByRole("link", { name: t("safeguarding.entry.label") }).first());
      await child.waitForURL("**/student/help**");
      await tap(child.getByRole("button", { name: t("safeguarding.categories.child.bullying") }));
      await expect(child.getByRole("heading", { name: new RegExp(t("safeguarding.child.chosen")) })).toBeVisible();
      await tap(child.getByRole("button", { name: t("safeguarding.child.send"), exact: true }));
      await expect(child.getByRole("heading", { name: t("safeguarding.child.sentTitle") })).toBeVisible();
    } finally {
      await child.context().close();
    }
  });

  test("a non-safeguarding staff account cannot open the queue", async ({ browser }) => {
    const page = await freshPage(browser);
    try {
      await page.goto("/safeguarding");
      await page.getByLabel(t("auth.guardianSignIn.email")).fill("e2e.author@example.org");
      await page.getByLabel(t("auth.guardianSignIn.passphrase")).fill("synthetic e2e studio author passphrase 5150");
      await tap(page.getByRole("button", { name: t("safeguarding.console.signIn") }));
      await expect(page.getByText(t("safeguarding.console.notLead"))).toBeVisible();
      await expect(page.getByRole("heading", { name: t("safeguarding.console.queueHeading") })).toHaveCount(0);
    } finally {
      await page.context().close();
    }
  });

  test("the safeguarding lead sees the child's concern in the queue", async ({ browser }) => {
    const lead = await freshPage(browser);
    try {
      await signInStaff(lead, "/safeguarding", "safeguardingLead");
      await expect(lead.getByRole("heading", { name: t("safeguarding.console.queueHeading") })).toBeVisible();
      const queue = lead.getByRole("table", { name: t("safeguarding.console.queueHeading") });
      const row = queue
        .getByRole("row")
        .filter({ hasText: t("safeguarding.categories.adult.bullying") })
        .filter({ hasText: t("safeguarding.console.raisedBy.student") });
      await expect(row.first()).toBeVisible();
      await tap(row.first().getByRole("link"));
      await lead.waitForURL("**/safeguarding/concerns/**");
      await expect(lead.getByRole("heading", { level: 1 })).toBeVisible();
    } finally {
      await lead.context().close();
    }
  });
});
