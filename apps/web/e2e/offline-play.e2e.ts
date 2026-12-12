// Offline play + sync as the synthetic demo learner: a lesson is saved to the phone (signed lesson
// package, verified in the browser), the connection is cut (Playwright offline context), the lesson
// is played from IndexedDB — every answer "saved on this phone", never marked right or wrong (no key
// on the device) — and when the connection returns the sync badge sends the answers and reaches
// "All work sent": the server graded them.
import { DEMO } from "./support/env";
import { demoFamily, expect, pattern, signInLearner, t, tap, test } from "./support/fixtures";
import { answerItem } from "./support/items";

test("plays a saved lesson offline and syncs the answers when back online", async ({ page, context }) => {
  test.setTimeout(180_000);
  const { familyCode } = await demoFamily();
  await signInLearner(page, familyCode, DEMO.learnerName, DEMO.learnerPin);

  // Save one lesson while online (or reuse it if an earlier run in this database saved it).
  await page.goto("/student/offline");
  await expect(page.getByRole("heading", { name: t("student.offline.title"), level: 1 })).toBeVisible();
  const open = page.getByRole("link", { name: t("student.offline.open"), exact: true });
  const save = page.getByRole("button", { name: t("student.offline.save"), exact: true });
  await expect(open.or(save).first()).toBeVisible({ timeout: 30_000 });
  if ((await open.count()) === 0) await tap(save.first());
  await expect(open.first()).toBeVisible({ timeout: 60_000 });
  await tap(open.first());
  await page.waitForURL("**/student/offline/play?lesson=*");

  // The page and its code are loaded: from here on there is no network at all.
  await expect(page.getByText(pattern("student.session.stepOf")).or(page.getByText(t("student.offline.player.resumeTitle")))).toBeVisible();
  await context.setOffline(true);
  await expect(page.getByText(pattern("student.sync.badge.offline")).first()).toBeVisible();

  const resume = page.getByRole("button", { name: t("student.offline.player.resume"), exact: true });
  if (await resume.isVisible()) await tap(resume);

  // Through the steps to the questions.
  const ready = page.getByRole("button", { name: t("student.session.ready"), exact: true });
  const next = page.getByRole("button", { name: t("common.next"), exact: true });
  for (let i = 0; i < 20 && !(await ready.isVisible()); i += 1) {
    if (await next.isVisible()) await tap(next);
  }
  if (await ready.isVisible()) await tap(ready);

  // Answer every question; each is saved on this phone (the screen never says right or wrong).
  const screen = { chooseGroup: t("student.session.answers"), submitLabel: t("student.session.items.save"), chooseSubmits: false };
  const done = page.getByRole("heading", { name: t("student.offline.player.doneTitle") });
  const position = page.getByText(pattern("student.session.questionOf"));
  const where = async () => ((await position.first().isVisible()) ? await position.first().innerText() : "");
  let saved = 0;
  for (let q = 0; q < 30 && !(await done.isVisible()); q += 1) {
    const shown = await where();
    if (await answerItem(page, screen)) {
      saved += 1;
      await expect.poll(async () => (await done.isVisible()) || (await where()) !== shown).toBe(true);
    } else {
      // An item this browser cannot answer through the helper is skipped (nothing is queued).
      const skip = page.getByRole("button", { name: t("student.session.items.skip"), exact: true });
      if (await skip.isVisible()) await tap(skip);
      else await page.waitForTimeout(300);
    }
  }
  await expect(done).toBeVisible();
  expect(saved, "at least one answer was saved offline").toBeGreaterThan(0);
  await expect(page.getByText(t("student.session.correct"))).toHaveCount(0);
  // The badge counts what waits on this phone.
  await expect(page.getByText(pattern("student.sync.badge.offlineSaved", ["count"])).first()).toBeVisible();

  // Back online: the queue drains on its own and the server takes every answer.
  await context.setOffline(false);
  await expect(page.getByText(t("student.sync.badge.allSent")).first()).toBeVisible({ timeout: 60_000 });
});
