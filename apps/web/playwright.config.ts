import { defineConfig, devices } from "@playwright/test";

import { API_PORT, API_URL, WEB_PORT, WEB_URL } from "./e2e/support/env";

// Cross-role end-to-end suite (`npm run e2e`): the school as ONE product — guardian, learner,
// Studio staff and the safeguarding lead — through the real UI against the real API.
//
// Playwright starts both servers:
//   1. e2e/scripts/start-api.sh — fresh SQLite seeded with the synthetic demo cohort, then uvicorn
//   2. a production `next build` of apps/web pointed at that API, then `next start`
//      (E2E_SKIP_BUILD=1 reuses an existing .next built for the same API URL)
// Synthetic data only. Specs are `e2e/**/*.e2e.ts` so the vitest unit suite never collects them.
const CI = Boolean(process.env.CI);
const skipBuild = process.env.E2E_SKIP_BUILD === "1";
const next = "node node_modules/next/dist/bin/next";
const OUT = process.env.E2E_OUT ?? ".e2e-output";

export default defineConfig({
  testDir: "./e2e",
  testMatch: /.*\.e2e\.ts$/,
  // One worker: the specs share one seeded database and the API's per-client sign-in limit.
  workers: 1,
  fullyParallel: false,
  forbidOnly: CI,
  retries: CI ? 1 : 0,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  globalSetup: "./e2e/global-setup.ts",
  // A dot directory: outside markdownlint's globs (Playwright writes error-context.md files there).
  // Git-ignored.
  outputDir: `${OUT}/test-results`,
  reporter: CI
    ? [["list"], ["github"], ["html", { outputFolder: `${OUT}/html-report`, open: "never" }]]
    : [["list"], ["html", { outputFolder: `${OUT}/html-report`, open: "never" }]],
  use: {
    baseURL: WEB_URL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
    locale: "en-US",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } } }],
  webServer: [
    {
      command: "bash e2e/scripts/start-api.sh",
      url: `${API_URL}/health`,
      timeout: 180_000,
      reuseExistingServer: false,
      stdout: "pipe",
      stderr: "pipe",
      env: { E2E_API_PORT: String(API_PORT), E2E_WEB_PORT: String(WEB_PORT) },
    },
    {
      command: skipBuild
        ? `${next} start -H 127.0.0.1 -p ${WEB_PORT}`
        : `${next} build && ${next} start -H 127.0.0.1 -p ${WEB_PORT}`,
      url: WEB_URL,
      timeout: 600_000,
      reuseExistingServer: false,
      stdout: "ignore",
      stderr: "pipe",
      env: { NEXT_PUBLIC_API_URL: API_URL, NEXT_TELEMETRY_DISABLED: "1" },
    },
  ],
});
