// Placeholders for surfaces not yet covered end to end. Each is `test.fixme`: listed in every report
// as a known gap, never run, never failing the gate. Replace the body and drop `.fixme` once the
// owning workstream marks the flow done. (Grade placement, offline packages, offline play + sync,
// examinations and the guardian/learner report cards graduated to placement.e2e.ts,
// offline-packages.e2e.ts, offline-play.e2e.ts, learner.e2e.ts and report-cards.e2e.ts.)
import { test } from "./support/fixtures";

test.describe("pending surfaces", () => {
  // TODO(report cards, teacher): the demo teacher signs in and /teacher/classes/<id>/report-cards
  // lists the same issued card the guardian and learner see (report-cards.e2e.ts). Needs a teacher
  // sign-in helper for the seeded demo teacher (E2E_TEACHER_PASSPHRASE in e2e/scripts/start-api.sh).
  test.fixme("report cards: the teacher's class view lists the issued card", async () => {});
});
