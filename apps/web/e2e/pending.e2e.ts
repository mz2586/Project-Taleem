// Placeholders for surfaces not yet covered end to end. Each is `test.fixme`: listed in every report
// as a known gap, never run, never failing the gate. Replace the body and drop `.fixme` once the
// owning workstream marks the flow done. (Grade placement, offline packages and examinations
// graduated to placement.e2e.ts, offline-packages.e2e.ts and learner.e2e.ts.)
import { test } from "./support/fixtures";

test.describe("pending surfaces", () => {
  // TODO(report cards): guardian opens /guardian/children/<ref>/report-cards, sees the two seeded
  // system-issued cards (September, 1-15 October 2026), opens one and acknowledges it; the learner
  // sees the same card under /student/report-cards; the teacher view under
  // /teacher/classes/<id>/report-cards lists it. Pages exist; not yet signed off by their workstream.
  test.fixme("report cards: guardian, learner and teacher see the same issued card", async () => {});

  // TODO(offline play): after saving a subject (offline-packages.e2e.ts), context.setOffline(true),
  // play a lesson from /student/offline/play, go back online and see the sync badge reach "All work
  // sent". Needs the service worker in the production build and a pinned signing key
  // (NEXT_PUBLIC_OFFLINE_SIGNING_KEYS, see scripts/e2e-web/run_e2e_web.sh).
  test.fixme("offline play: learn offline and sync back", async () => {});
});
