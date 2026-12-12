// Placeholders for surfaces other workstreams are still building. Each is `test.fixme`: listed in
// every report as a known gap, never run, never failing the gate. Replace the body and drop
// `.fixme` once the owning workstream marks the page done.
import { test } from "./support/fixtures";

test.describe("pending surfaces", () => {
  // TODO(placement): drive /student/placement as a NEW synthetic learner (enrol + consent through
  // /guardian/family first — the demo learner already has a seeded placement): answer until the
  // placement finishes, then assert Today recommends a starting lesson that matches the result.
  test.fixme("placement: a new learner is placed and Today starts at the placed level", async () => {});

  // TODO(offline packages): /student/offline save -> context.setOffline(true) -> play from the
  // service worker -> back online -> sync badge reaches "All work sent". Needs the build pinned to
  // the API's offline signing key (NEXT_PUBLIC_OFFLINE_SIGNING_KEYS, see scripts/e2e-web) and demo
  // lessons with real (non-placeholder) offline packages. The Postgres browser journey in
  // tests/a11y/web.journey.spec.ts covers the fixture-lesson path today.
  test.fixme("offline packages: save, learn offline, and sync back", async () => {});

  // TODO(report cards): guardian opens /guardian/children/<ref>/report-cards, sees the two seeded
  // system-issued cards (September, 1-15 October 2026), opens one and acknowledges it; the learner
  // sees the same card under /student/report-cards; the teacher view under
  // /teacher/classes/<id>/report-cards lists it.
  test.fixme("report cards: guardian, learner and teacher see the same issued card", async () => {});
});
