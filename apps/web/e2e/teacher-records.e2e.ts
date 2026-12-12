// The teacher's view of report cards and academic records (REPORT_CARD_CONTRACT.md §2,
// ACADEMIC_RECORDS_CONTRACT.md §3). The demo cohort's teacher signs in through the real form, opens
// their one class, finds the demo learner on the roster, and previews that learner's report card for
// the seeded demo dates (a preview stores nothing). With the teacher's own browser session they read
// the learner's academic record (read only: issuing is refused). Then isolation: demo family B's
// learner is in no class of this teacher, so the records, the learner's cards and the card itself are
// all a 404 to the teacher, and that learner never appears in the class or the preview.
// Synthetic data only (tools/demo_cohort.py).
import { DEMO, DEMO_FAMILY_B, DEMO_TEACHER } from "./support/env";
import { apiGet, apiPost, expect, familyBLearner, readSession, signInTeacher, t, tap, test } from "./support/fixtures";

interface ClassDetailWire {
  class_id: string;
  learners: { student_ref: string; display_name: string }[];
}

interface RecordsOverviewWire {
  student_ref?: string;
  issued?: boolean;
  grades?: unknown[];
  documents?: unknown[];
}

test("a teacher sees their own class learner's report card and records, and not another family's learner", async ({ page }) => {
  test.setTimeout(180_000);
  await signInTeacher(page);

  // My classes -> the seeded demo class.
  await expect(page.getByRole("heading", { name: t("teacher.classes.title"), level: 1 })).toBeVisible();
  await tap(page.getByRole("link", { name: DEMO_TEACHER.className, exact: true }));
  await page.waitForURL("**/teacher/classes/**");
  const classId = decodeURIComponent(new URL(page.url()).pathname.split("/").pop() ?? "");
  expect(classId).not.toBe("");

  // The roster shows the demo learner, and not family B's learner (never joined this class).
  const roster = page.getByRole("region", { name: t("teacher.detail.learnersTitle") });
  await expect(roster.getByText(DEMO.learnerName, { exact: true })).toBeVisible();
  await expect(roster.getByText(DEMO_FAMILY_B.learnerName, { exact: true })).toHaveCount(0);

  // Report cards for the class: preview the seeded demo dates (September to mid-October 2026).
  await tap(page.getByRole("link", { name: t("teacher.reportCards.open") }));
  await page.waitForURL("**/report-cards");
  await page.getByLabel(t("teacher.reportCards.startLabel")).fill("2026-09-01");
  await page.getByLabel(t("teacher.reportCards.endLabel")).fill("2026-10-20");
  await tap(page.getByRole("button", { name: t("teacher.reportCards.preview"), exact: true }));
  await expect(page.getByRole("heading", { name: t("teacher.reportCards.previewTitle") })).toBeVisible();
  const card = page.getByRole("article", { name: `${t("common.reportCard.title")}: ${DEMO.learnerName}`, exact: true });
  await expect(card).toHaveCount(1);
  await expect(card).toBeVisible();
  await expect(page.getByText(DEMO_FAMILY_B.learnerName, { exact: true })).toHaveCount(0);

  // The teacher's own session (the token the app keeps) reads the learner's academic record.
  const session = await readSession(page);
  expect(session.accessToken, "the teacher has a browser session").toBeTruthy();
  const token = session.accessToken;
  const detail = await apiGet<ClassDetailWire>(`/v1/school/classes/${encodeURIComponent(classId)}`, token);
  expect(detail.status).toBe(200);
  const learner = detail.body.learners.find((l) => l.display_name === DEMO.learnerName);
  expect(learner, "the demo learner is on the teacher's roster").toBeTruthy();
  const ref = encodeURIComponent(learner!.student_ref);

  const records = await apiGet<RecordsOverviewWire>(`/v1/records/learners/${ref}`, token);
  expect(records.status, "a teacher reads their own class learner's record").toBe(200);
  expect(records.body.student_ref).toBe(learner!.student_ref);
  expect(records.body.issued).toBe(false);
  expect(Array.isArray(records.body.grades) && records.body.grades.length > 0).toBe(true);
  const documents = await apiGet<{ documents?: unknown[] }>(`/v1/records/learners/${ref}/documents`, token);
  expect(documents.status).toBe(200);
  expect(Array.isArray(documents.body.documents)).toBe(true);
  const cards = await apiGet<{ report_cards?: unknown[] }>(`/v1/reporting/learners/${ref}/report-cards`, token);
  expect(cards.status).toBe(200);
  expect(Array.isArray(cards.body.report_cards)).toBe(true);

  // Read only: a teacher may not issue a signed record (issuing is learner and guardian only).
  const issue = await apiPost(`/v1/records/learners/${ref}/report-cards`, token, { period_key: "term-1" });
  expect(issue.status, "a teacher cannot issue an academic record").toBe(403);

  // Isolation: demo family B's learner is in no class of this teacher.
  const other = await familyBLearner();
  expect(other.studentRef).not.toBe(learner!.student_ref);
  const otherRef = encodeURIComponent(other.studentRef);
  expect((await apiGet(`/v1/records/learners/${otherRef}`, token)).status).toBe(404);
  expect((await apiGet(`/v1/records/learners/${otherRef}/documents`, token)).status).toBe(404);
  expect((await apiGet(`/v1/reporting/learners/${otherRef}/report-cards`, token)).status).toBe(404);
  // Family B's own seeded card (its guardian can read it) is not the teacher's to open.
  const ownCards = await apiGet<{ report_cards?: { card_id: string }[] }>(
    `/v1/reporting/children/${otherRef}/report-cards`,
    other.guardianToken,
  );
  expect(ownCards.status).toBe(200);
  const otherCard = ownCards.body.report_cards?.[0]?.card_id;
  expect(otherCard, "family B has a seeded card").toBeTruthy();
  expect((await apiGet(`/v1/reporting/report-cards/${encodeURIComponent(otherCard!)}`, token)).status).toBe(404);
});
