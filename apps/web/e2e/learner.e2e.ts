// Learner ("Demo Learner", synthetic): family code + PIN sign-in, a lesson with the deterministic
// AI Teacher, homework (contact-details redaction note), a unit check and the end-of-grade math
// examination (gated until every math lesson's practice is done). One page for the whole
// describe: the child signs in once, like a child does.
//
// Seeded state (tools/demo_cohort.py): every math lesson but MATH-G4-GE-01 is complete, so finishing
// that lesson's practice here is what opens the math unit check for the next test.
import type { Page } from "@playwright/test";

import { WEB_URL } from "./support/env";
import { apiGet, apiPost, demoFamily, expect, pattern, readSession, signInLearner, t, tap, test } from "./support/fixtures";
import { answerItem } from "./support/items";

test.describe.configure({ mode: "serial" });

const CHOSEN_LESSON = "MATH-G4-GE-01";
const MATH_UNIT = "math._unplaced";

interface Path {
  subjects: { units: { unit_key: string; state: string; check: { available: boolean } }[] }[];
}

let page: Page;

interface TaughtItem {
  item_ref: string;
  kind: string;
  options?: string[];
  left_count?: number;
}

/** Any answer that fits the item's kind (right or wrong does not matter to the journey). */
function fittingAnswer(item: TaughtItem): Record<string, unknown> {
  const options = item.options ?? [];
  if (item.kind === "choose") return { option: 0 };
  if (item.kind === "fill") return { text: "3" };
  if (item.kind === "order") return { order: options.map((_, i) => i) };
  const left = item.left_count ?? 1;
  const right = Math.max(options.length - left, 1);
  return { pairs: Array.from({ length: left }, (_, i) => [i, left + (i % right)]) };
}

/** One learning session on `objective` with every practice item answered once (sessions API). */
async function finishPracticeByApi(studentRef: string, token: string, objective: string): Promise<void> {
  const base = "/v1/learning/sessions";
  const started = await apiPost<{ session_id: string }>(base, token, { student_ref: studentRef });
  expect(started.status).toBe(201);
  const sid = started.body.session_id;
  const taught = await apiPost<{ items: TaughtItem[] }>(`${base}/${sid}:teach`, token, { objective_code: objective, learner_chosen: true });
  expect(taught.status).toBe(200);
  for (const item of taught.body.items) {
    const answered = await apiPost(`${base}/${sid}:answer`, token, { objective_code: objective, item_ref: item.item_ref, ...fittingAnswer(item) });
    expect(answered.status).toBe(200);
  }
  expect((await apiPost(`${base}/${sid}:end`, token)).status).toBe(200);
}

/** The math card on /student/exams (subject titles are server text; the key is "math"). */
function mathExamCard() {
  return page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: /^math$/i, level: 3 }) });
}

async function mathCheckOpen(): Promise<boolean> {
  const session = await readSession(page);
  const path = await apiGet<Path>(`/v1/learning/students/${encodeURIComponent(session.subject)}/path`, session.accessToken);
  const unit = path.body.subjects?.flatMap((s) => s.units).find((u) => u.unit_key === MATH_UNIT);
  return Boolean(unit?.check.available);
}

test.describe("learner", () => {
  test.beforeAll(async ({ browser }) => {
    const context = await browser.newContext({ baseURL: WEB_URL });
    await context.addInitScript(() => window.localStorage.setItem("taleem.uiLocale.v1", "en"));
    page = await context.newPage();
  });

  test.afterAll(async () => {
    await page.context().close();
  });

  test("signs in with the family code and PIN", async () => {
    const { familyCode } = await demoFamily();
    await signInLearner(page, familyCode);
    await expect(page.getByRole("link", { name: t("student.today.start"), exact: true })).toBeVisible();
    expect(await mathCheckOpen(), "seeded state: the math unit check is not open yet").toBe(false);
  });

  test("sees its examinations: internal, online only, closed until practice is done", async () => {
    await page.goto("/student/exams");
    await expect(page.getByText(t("examination.claim")).first()).toBeVisible();
    await expect(page.getByText(t("examination.onlineOnly")).first()).toBeVisible();
    const math = mathExamCard();
    await expect(math).toBeVisible();
    await expect(math).toHaveAttribute("data-status", "not_ready");
    await expect(math.getByText(t("examination.status.not_ready"))).toBeVisible();
    await expect(math.getByRole("link")).toHaveCount(0);
  });

  test("learns a chosen lesson with the deterministic AI Teacher", async () => {
    test.setTimeout(240_000);
    const session = await readSession(page);
    const before = await apiGet<{ total_attempts?: number }>(
      `/v1/learning/students/${encodeURIComponent(session.subject)}/progress`,
      session.accessToken,
    );

    await page.goto(`/student/session?lesson=${CHOSEN_LESSON}`);
    await expect(page.getByText(t("student.session.error"))).toHaveCount(0);

    // "Explain it another way": the deterministic engine re-explains from the lesson itself, so the
    // panel opens and never shows the "Written by a computer" (generated text) frame.
    const explain = page.getByRole("button", { name: t("student.aiTeacher.explainAnother") }).first();
    await expect(explain).toBeVisible({ timeout: 30_000 });
    await tap(explain);
    await expect(page.getByRole("heading", { name: t("student.aiTeacher.title") })).toBeVisible();
    await expect(page.getByRole("complementary", { name: t("student.aiTeacher.generated.label") })).toHaveCount(0);
    await tap(page.getByRole("button", { name: t("student.aiTeacher.close"), exact: true }).first());

    // "Ask your teacher": answers are quoted from the lesson.
    await tap(page.getByRole("button", { name: t("student.askTeacher.open") }));
    const ask = page.getByRole("region", { name: t("student.askTeacher.title") });
    await tap(ask.getByRole("button", { name: t("student.askTeacher.intent.recap") }));
    await expect(ask.getByText(t("student.askTeacher.fromLesson"))).toBeVisible();
    await tap(ask.getByRole("button", { name: t("student.aiTeacher.close"), exact: true }));

    // Work through the lesson until every practice item has an answer (the unit becomes ready).
    const screen = { chooseGroup: t("student.session.answers"), submitLabel: t("student.session.items.check"), chooseSubmits: false };
    const cont = page.getByRole("button", { name: t("common.continue"), exact: true });
    const again = page.getByRole("button", { name: t("common.tryAgain"), exact: true });
    const ready = page.getByRole("button", { name: t("student.session.ready") });
    const next = page.getByRole("button", { name: t("common.next"), exact: true });
    const finished = page.getByRole("heading", { name: t("student.session.endings.finishedTitle") });
    let answered = 0;
    let idle = 0;
    for (let step = 0; step < 120; step += 1) {
      if (answered > 0 && (await mathCheckOpen())) break;
      if (await finished.isVisible()) break;
      if (await cont.isVisible()) await tap(cont);
      else if (await again.isVisible()) await tap(again);
      else if (await ready.isVisible()) await tap(ready);
      else if ((await next.isVisible()) && (await next.isEnabled())) await tap(next);
      else if (await answerItem(page, screen)) {
        answered += 1;
        await expect(cont.or(again)).toBeVisible();
      } else {
        idle += 1;
        expect(idle, "the lesson stalled: no answer, next or continue control for 15s").toBeLessThan(50);
        await page.waitForTimeout(300);
        continue;
      }
      idle = 0;
    }
    expect(answered, "the lesson reached questions and the server graded the answers").toBeGreaterThan(0);

    // The suite has no answer key. After repeated misses the AI teacher steps back and re-plans (by
    // design), so a learner who is always wrong never reaches the lesson's last items in the UI.
    // Finish the remaining practice through the same session API the page uses, so the next tests
    // start from "every math lesson practised".
    if (!(await mathCheckOpen())) await finishPracticeByApi(session.subject, session.accessToken, CHOSEN_LESSON);
    expect(await mathCheckOpen(), `finishing ${CHOSEN_LESSON} practice opens the math unit check`).toBe(true);

    const after = await apiGet<{ total_attempts?: number }>(
      `/v1/learning/students/${encodeURIComponent(session.subject)}/progress`,
      session.accessToken,
    );
    expect(after.body.total_attempts ?? 0).toBeGreaterThan(before.body.total_attempts ?? 0);
  });

  test("submits homework and is told contact details were not saved", async () => {
    await page.goto("/student/homework");
    const answer = page.getByLabel(t("student.homework.answerLabel"), { exact: true }).first();
    await expect(answer).toBeVisible();
    const item = page.getByRole("article").filter({ has: answer }).first();
    // Synthetic text with a fake phone number in it: the server strips it before storing.
    await answer.fill("Hard things keep their shape and soft things squash. Call me on 0300 1234567.");
    await tap(item.locator("form").getByRole("button").last());
    await expect(item.getByRole("note")).toHaveText(t("student.homework.contactRemoved"));
    await expect(item).not.toContainText("1234567");
  });

  test("takes the math unit check and sees the result", async () => {
    await page.goto("/student/subjects");
    const entry = page.getByRole("link", { name: t("progression.check.entryStart") });
    await expect(entry.first()).toBeVisible();
    await tap(entry.first());
    await page.waitForURL("**/check");
    await expect(page.getByText(t("progression.check.claim"))).toBeVisible();
    await tap(page.getByRole("button", { name: t("progression.check.start"), exact: true }));

    const screen = { chooseGroup: t("progression.check.answers"), submitLabel: t("progression.check.save"), chooseSubmits: true };
    const finish = page.getByRole("button", { name: t("progression.check.finish") });
    let idle = 0;
    const position = page.getByText(pattern("progression.check.questionOf"));
    const where = async () => ((await position.first().isVisible()) ? await position.first().innerText() : "");

    // The connection drops mid-check: the child carries on from the questions kept on the phone.
    // The answer waits in the replay queue ("saved on this phone") and is sent — once — when the
    // connection returns; the server alone marks it.
    await expect(position.first()).toBeVisible();
    await page.context().setOffline(true);
    const offlineQuestion = await where();
    expect(await answerItem(page, screen), "a question can be answered offline").toBe(true);
    await expect(page.getByText(t("progression.check.savedOnPhone"))).toBeVisible();
    await expect.poll(async () => (await finish.isVisible()) || (await where()) !== offlineQuestion).toBe(true);
    await page.context().setOffline(false);

    for (let q = 0; q < 40 && !(await finish.isVisible()); q += 1) {
      const shown = await where();
      if (await answerItem(page, screen)) {
        // Wait for the saved answer to move the check on (next question, or the finish button).
        await expect.poll(async () => (await finish.isVisible()) || (await where()) !== shown).toBe(true);
        idle = 0;
      } else {
        idle += 1;
        expect(idle, "the unit check stalled").toBeLessThan(50);
        await page.waitForTimeout(300);
      }
    }
    await tap(finish);
    await expect(page.getByText(t("progression.result.title"))).toBeVisible();
    await expect(
      page.getByText(t("progression.result.passedTitle")).or(page.getByText(t("progression.result.notYetTitle"))),
    ).toBeVisible();
  });

  test("sits the math end-of-grade examination and sees the result", async () => {
    test.setTimeout(180_000);
    await page.goto("/student/exams");
    const math = mathExamCard();
    await expect(math, "finishing every math lesson's practice opens the examination").toHaveAttribute("data-status", "available");
    await tap(math.getByRole("link"));
    await page.waitForURL("**/student/exams/math");
    await expect(page.getByText(t("examination.claim")).first()).toBeVisible();
    await tap(page.getByRole("button", { name: t("examination.start"), exact: true }));

    const screen = { chooseGroup: t("progression.check.answers"), submitLabel: t("progression.check.save"), chooseSubmits: true };
    const submit = page.getByRole("button", { name: t("examination.submit"), exact: true });
    const position = page.getByText(pattern("examination.questionOf"));
    const where = async () => ((await position.first().isVisible()) ? await position.first().innerText() : "");
    let answered = 0;
    let idle = 0;
    for (let q = 0; q < 40 && !(await submit.isVisible()); q += 1) {
      const shown = await where();
      if (await answerItem(page, screen)) {
        answered += 1;
        await expect.poll(async () => (await submit.isVisible()) || (await where()) !== shown).toBe(true);
        idle = 0;
      } else {
        idle += 1;
        expect(idle, "the examination stalled").toBeLessThan(50);
        await page.waitForTimeout(300);
      }
    }
    expect(answered).toBeGreaterThan(0);
    await expect(page.getByText(pattern("examination.allAnswered"))).toBeVisible();
    await tap(submit);
    await expect(
      page.getByRole("heading", { name: t("examination.result.passedTitle") }).or(
        page.getByRole("heading", { name: t("examination.result.notYetTitle") }),
      ),
    ).toBeVisible();
    await expect(page.getByText(pattern("examination.result.score", ["score"]))).toBeVisible();
  });
});
