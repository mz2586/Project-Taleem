// Grade placement ("Find your level", /student/placement/grade) as the synthetic demo learner: choose
// who is answering, answer every subject's short adaptive run through the real controls, and see a
// starting point per subject. The server decides when each subject stops; the suite only answers.
//
// Runs after learner.e2e.ts (files run in name order, one worker): finishing placement seeds where
// each subject's path starts, which must not move the learner spec's seeded math unit first.
import { DEMO } from "./support/env";
import { apiGet, demoFamily, expect, pattern, readSession, signInLearner, t, tap, test } from "./support/fixtures";
import { answerItem } from "./support/items";

interface GradePlacement {
  status: string;
  subjects: { subject_key: string; done?: boolean }[];
}

test("finds the learner's level in each subject", async ({ page }) => {
  test.setTimeout(300_000);
  const { familyCode } = await demoFamily();
  await signInLearner(page, familyCode, DEMO.learnerName, DEMO.learnerPin);
  const session = await readSession(page);
  const url = `/v1/learning/students/${encodeURIComponent(session.subject)}/grade-placement`;
  expect((await apiGet<GradePlacement>(url, session.accessToken)).body.status, "seeded state: not started").toBe("not_started");

  await page.goto("/student/placement/grade");
  await expect(page.getByRole("heading", { name: t("gradePlacement.chooseTitle") })).toBeVisible();
  await tap(page.getByRole("button", { name: t("gradePlacement.modeStandard"), exact: true }));

  const screen = { chooseGroup: t("gradePlacement.answersLabel"), submitLabel: t("student.session.items.save"), chooseSubmits: false };
  const done = page.getByText(t("gradePlacement.doneTitle"));
  const position = page.getByText(pattern("gradePlacement.questionOf"));
  const subject = page.getByRole("heading", { name: pattern("gradePlacement.subjectHeading", ["subject"]) });
  const where = async () =>
    (await position.first().isVisible()) ? `${await subject.first().innerText()} ${await position.first().innerText()}` : "";
  let answered = 0;
  let idle = 0;
  for (let q = 0; q < 150 && !(await done.isVisible()); q += 1) {
    const shown = await where();
    if (shown && (await answerItem(page, screen))) {
      answered += 1;
      await expect.poll(async () => (await done.isVisible()) || (await where()) !== shown, { timeout: 20_000 }).toBe(true);
      idle = 0;
    } else {
      idle += 1;
      expect(idle, "placement stalled: no question and no result for 15s").toBeLessThan(50);
      await page.waitForTimeout(300);
    }
  }
  await expect(done).toBeVisible();
  expect(answered, "placement asked questions and the server graded them").toBeGreaterThan(0);

  // One line per subject: placed at a grade, or left to the AI teacher.
  const results = page.getByText(pattern("gradePlacement.subjectPlaced", ["subject", "grade"])).or(page.getByText(pattern("gradePlacement.subjectNotPlaced", ["subject"])));
  await expect(results.first()).toBeVisible();

  const after = (await apiGet<GradePlacement>(url, session.accessToken)).body;
  expect(after.status).toBe("completed");
  expect(after.subjects.length).toBeGreaterThan(0);
  expect(await results.count()).toBe(after.subjects.length);
});
