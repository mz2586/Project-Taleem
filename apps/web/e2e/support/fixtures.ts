// Test fixtures and helpers shared by every spec.
//
// - `test` pins the interface language to English the way the app stores it (localStorage
//   `taleem.uiLocale.v1`), so strings come from the app's own catalog through `t()`: a copy change
//   updates the test automatically and a removed key fails `tsc`, not a run.
// - Selectors are roles and accessible names (the app is jsx-a11y strict), never CSS classes.
// - Sign-in helpers drive the real forms. The API rate-limits sign-ins per client (10/min), so each
//   spec signs in once per role and keeps the page.
import { expect, test as base, type Locator, type Page } from "@playwright/test";

import type { MessageKey } from "../../lib/i18n/messages";
import { translate, type MessageParams } from "../../lib/i18n/translate";

import { API_URL, DEMO, DEMO_FAMILY_B, DEMO_TEACHER, STAFF, type StaffKey } from "./env";

/** The app's own English string for `key`. */
export function t(key: MessageKey, params?: MessageParams): string {
  return translate("en", key, params);
}

/** The static text of a message before its first {placeholder}. */
export function prefix(key: MessageKey): string {
  return t(key).split("{")[0]!.trim();
}

/**
 * A message as a whole-text pattern: every {placeholder} matches a number, except those named in
 * `text`, which match any text (a subject name, a grade label).
 */
export function pattern(key: MessageKey, text: readonly string[] = []): RegExp {
  const escaped = t(key).replace(/[.*+?^$()|[\]\\]/g, "\\$&");
  const filled = escaped.replace(/\{(\w+)\}/g, (_, name: string) => (text.includes(name) ? ".+?" : "[\\d٠-٩۰-۹]+"));
  return new RegExp(`^${filled}$`);
}

export const test = base.extend({
  context: async ({ context }, provide) => {
    await context.addInitScript(() => window.localStorage.setItem("taleem.uiLocale.v1", "en"));
    await provide(context);
  },
});

export { expect };

/**
 * Click with the control in the middle of the viewport: the student app's fixed bottom navigation
 * can cover a control Playwright scrolled only to the viewport edge.
 */
export async function tap(target: Locator): Promise<void> {
  await target.scrollIntoViewIfNeeded();
  await target.evaluate((el) => el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" }));
  await target.click();
}

// ------------------------------------------------------------------------------------- API reads

interface GuardianEnvelope {
  guardian: { guardian_ref: string; family_code: string };
  session: { access_token: string };
}

/** A guardian's sign-in envelope through the real API (the same route the guardian form calls). */
async function guardianSignIn(email: string, passphrase: string): Promise<GuardianEnvelope> {
  const signIn = () =>
    fetch(`${API_URL}/v1/identity/guardians:signin`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ email, passphrase }),
    });
  let response = await signIn();
  if (response.status === 429) {
    // The per-client sign-in limit (10 a minute) is shared by the whole suite: wait it out once.
    await new Promise((resolve) => setTimeout(resolve, 61_000));
    response = await signIn();
  }
  if (!response.ok) throw new Error(`guardian sign-in failed: ${response.status}`);
  return (await response.json()) as GuardianEnvelope;
}

/** The demo family's code, read the way a guardian sees it (sign-in envelope). */
export async function demoFamily(): Promise<{ familyCode: string; guardianToken: string }> {
  const body = await guardianSignIn(DEMO.guardianEmail, DEMO.guardianPassphrase);
  return { familyCode: body.guardian.family_code, guardianToken: body.session.access_token };
}

/**
 * Demo family B's learner (in no class of the demo teacher), read the way its own guardian sees
 * it — the isolation check needs a real learner the teacher must NOT reach, not a made-up ref.
 */
export async function familyBLearner(): Promise<{ studentRef: string; guardianToken: string }> {
  const body = await guardianSignIn(DEMO_FAMILY_B.guardianEmail, DEMO_FAMILY_B.guardianPassphrase);
  const token = body.session.access_token;
  const { status, body: list } = await apiGet<{ learners?: { student_ref: string; display_name: string }[] }>(
    "/v1/identity/learners",
    token,
  );
  const learner = list.learners?.find((l) => l.display_name === DEMO_FAMILY_B.learnerName);
  if (status !== 200 || !learner) throw new Error(`family B learner not found: ${status}`);
  return { studentRef: learner.student_ref, guardianToken: token };
}

/** The signed-in browser session (subject + access token) the app keeps in localStorage. */
export async function readSession(page: Page): Promise<{ subject: string; accessToken: string }> {
  return page.evaluate(() => JSON.parse(window.localStorage.getItem("taleem.session.v1") ?? "{}"));
}

export async function apiGet<T>(path: string, token: string): Promise<{ status: number; body: T }> {
  const response = await fetch(`${API_URL}${path}`, { headers: { authorization: `Bearer ${token}` } });
  return { status: response.status, body: (await response.json().catch(() => ({}))) as T };
}

export async function apiPost<T>(path: string, token: string, body: unknown = {}): Promise<{ status: number; body: T }> {
  const response = await fetch(`${API_URL}${path}`, {
    method: "POST",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  return { status: response.status, body: (await response.json().catch(() => ({}))) as T };
}

// -------------------------------------------------------------------------------------- sign-in

export async function signInGuardian(page: Page): Promise<void> {
  await page.goto("/guardian/signin");
  await expect(page.getByRole("heading", { name: t("auth.guardianSignIn.title") })).toBeVisible();
  await page.getByLabel(t("auth.guardianSignIn.email")).fill(DEMO.guardianEmail);
  await page.getByLabel(t("auth.guardianSignIn.passphrase")).fill(DEMO.guardianPassphrase);
  await page.getByRole("button", { name: t("auth.guardianSignIn.submit") }).click();
  await page.waitForURL("**/guardian");
}

/** Child sign-in: family code -> tap own name on the roster -> PIN. Lands on Today. */
export async function signInLearner(page: Page, familyCode: string, name: string = DEMO.learnerName, pin: string = DEMO.learnerPin): Promise<void> {
  await page.goto("/signin");
  await page.getByLabel(t("auth.learner.familyCode")).fill(familyCode);
  await page.getByRole("button", { name: t("auth.learner.next"), exact: true }).click();
  await expect(page.getByRole("heading", { name: t("auth.learner.whoTitle") })).toBeVisible();
  await page.getByRole("button", { name, exact: true }).click();
  await page.getByLabel(t("auth.learner.pinLabel", { name })).fill(pin);
  await page.getByRole("button", { name: t("auth.learner.start") }).click();
  // The API allows 10 sign-ins per client per minute, and the whole suite signs in from one
  // address: when a spec meets that (real, unchanged) limit, wait the window out once and retry.
  const tooMany = page.getByText(t("auth.errors.tooMany"));
  await page.waitForURL("**/student/today", { timeout: 10_000 }).catch(() => undefined);
  if (!page.url().includes("/student/today") && (await tooMany.isVisible())) {
    await page.waitForTimeout(61_000);
    await page.getByLabel(t("auth.learner.pinLabel", { name })).fill(pin);
    await page.getByRole("button", { name: t("auth.learner.start") }).click();
  }
  await page.waitForURL("**/student/today");
}

/**
 * Teacher sign-in through the real form (/teacher/signin -> POST /v1/school/teachers:signin), as the
 * demo cohort's teacher that tools/demo_cohort.py seeds with a synthetic passphrase. Lands on "My
 * classes". No shortcut: the same route, limits and token checks as any teacher.
 */
export async function signInTeacher(page: Page): Promise<void> {
  const submit = async () => {
    await page.getByLabel(t("teacher.signIn.email")).fill(DEMO_TEACHER.email);
    await page.getByLabel(t("teacher.signIn.passphrase")).fill(DEMO_TEACHER.passphrase);
    await page.getByRole("button", { name: t("teacher.signIn.submit") }).click();
  };
  await page.goto("/teacher/signin");
  await expect(page.getByRole("heading", { name: t("teacher.signIn.title") })).toBeVisible();
  await submit();
  // The per-client sign-in limit (10 a minute) is real and shared by the suite: wait it out once.
  await page.waitForURL(/\/teacher$/, { timeout: 10_000 }).catch(() => undefined);
  if (!/\/teacher$/.test(new URL(page.url()).pathname) && (await page.getByText(t("teacher.signIn.tooMany")).isVisible())) {
    await page.waitForTimeout(61_000);
    await submit();
  }
  await page.waitForURL(/\/teacher$/);
}

/** Staff sign-in through the gate a Studio or safeguarding route renders when signed out. */
export async function signInStaff(page: Page, route: "/studio" | "/safeguarding", who: StaffKey): Promise<void> {
  const account = STAFF[who];
  await page.goto(route);
  const heading = route === "/studio" ? t("studio.signIn.heading") : t("safeguarding.console.signInHeading");
  await expect(page.getByRole("heading", { name: heading })).toBeVisible();
  await page.getByLabel(t("auth.guardianSignIn.email")).fill(account.email);
  await page.getByLabel(t("auth.guardianSignIn.passphrase")).fill(account.passphrase);
  const submit = route === "/studio" ? t("studio.signIn.submit") : t("safeguarding.console.signIn");
  await page.getByRole("button", { name: submit }).click();
  await expect(page.getByRole("heading", { name: heading })).toBeHidden();
}
