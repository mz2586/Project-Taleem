// Shared configuration for the cross-role e2e suite. Every credential here is SYNTHETIC and only
// ever used against the throwaway SQLite database e2e/scripts/start-api.sh creates for one run.
// The same defaults are repeated in start-api.sh (it seeds the accounts these sign in as).

export const API_PORT = Number(process.env.E2E_API_PORT ?? 8780);
export const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 3280);
export const API_URL = `http://127.0.0.1:${API_PORT}`;
export const WEB_URL = `http://127.0.0.1:${WEB_PORT}`;

/** HS256 secret the local API verifies development tokens with (operator token in global setup). */
export const JWT_SECRET =
  process.env.E2E_JWT_SECRET ?? "e2e-synthetic-dev-secret-not-for-any-deployment-0001";

/** The reserved synthetic demo family (tools/demo_cohort.py), created by the seeder. */
export const DEMO = {
  guardianEmail: "taleem.demo.guardian@example.org",
  guardianPassphrase: process.env.E2E_GUARDIAN_PASSPHRASE ?? "synthetic e2e guardian passphrase 7719",
  learnerName: "Demo Learner",
  learnerPin: process.env.E2E_LEARNER_PIN ?? "4826",
} as const;

/** Operator-provisioned staff accounts (created by global-setup.ts through POST /v1/identity/staff). */
export const STAFF = {
  author: {
    email: "e2e.author@example.org",
    passphrase: "synthetic e2e studio author passphrase 5150",
    displayName: "E2E Author (synthetic)",
    role: "subject_author",
  },
  reviewer: {
    email: "e2e.subject-expert@example.org",
    passphrase: "synthetic e2e subject expert passphrase 6261",
    displayName: "E2E Subject Expert (synthetic)",
    role: "subject_expert",
  },
  safeguardingLead: {
    email: "e2e.safeguarding-lead@example.org",
    passphrase: "synthetic e2e safeguarding lead passphrase 7372",
    displayName: "E2E Safeguarding Lead (synthetic)",
    role: "safeguarding_lead",
  },
} as const;

export type StaffKey = keyof typeof STAFF;

/** The complete synthetic draft e2e/support/seed_studio_draft.py stores for the review flow. */
export const STUDIO_DRAFT_ID = process.env.E2E_STUDIO_DRAFT_ID ?? "E2E-SYNTHETIC-STUDIO-REVIEW-01";
