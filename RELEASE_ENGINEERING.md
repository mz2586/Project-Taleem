# Release Engineering

How Project Taleem changes reach `main`, which checks must pass, how a release is tagged, and how
to run every gate on your own machine. Companion to
[48 Repository Standards](docs/07-engineering/48-repository-standards.md),
[37 CI/CD Pipeline](docs/07-engineering/37-cicd-pipeline.md) and
[END_TO_END_VALIDATION.md](END_TO_END_VALIDATION.md).

The rule this document exists to enforce: **a release never ships a broken integration.** Unit
tests prove the parts; the cross-role end-to-end suite proves the school works as one product —
guardian, learner, Studio staff and the safeguarding lead — and a release cannot be tagged
without it.

## 1. Branch and merge policy

- **Trunk-based.** `main` is always releasable. Work happens on short-lived branches off `main`
  (`feat/…`, `fix/…`, `docs/…`, `test/…`, `chore/…`), merged within days, not weeks.
- **No direct pushes to `main`.** Every change lands through a pull request with all required
  checks green and the reviews [CODEOWNERS](.github/CODEOWNERS) requires (AI, safety, privacy and
  safeguarding changes need their owner).
- **Squash-merge** with a [Conventional Commits](CONTRIBUTING.md#commit--pr-conventions) title, so
  `main` stays linear and every commit on it passed CI as one unit. Rebase on `main` before merging
  when the branch is behind; do not merge `main` into feature branches.
- **Small PRs.** A PR that changes a flow across roles (identity, learning, homework, Studio,
  safeguarding) must keep the cross-role e2e suite green in the same PR — never "fix the test
  later".
- **Synthetic data only**, everywhere in CI and in every test: the reserved `@example.org` demo
  cohort, `example.invalid` addresses, fake phone numbers. No real child data, ever.
- **Tags are cut from `main` only, by the release workflow** (section 4). Nobody tags by hand on
  a laptop, and a tag is never moved or re-used.

## 2. Required checks

Configure these as **required status checks** on the `main` branch protection rule (Settings →
Branches). Names are the job names GitHub shows.

| Workflow | Job (required check) | What it proves |
| --- | --- | --- |
| Code CI (`ci.yml`) | Lint · type · coverage | ruff, black, mypy strict, pytest with the 85% coverage gate (includes `tests/test_e2e_journey.py`) |
| Code CI | Postgres migration + integration | Alembic reversibility + PostgreSQL-gated tests |
| Code CI | E2E journey (uvicorn + PostgreSQL) · backup drill | Recorded HTTP journey against a real server + restore drill |
| Code CI | OpenAPI contract lint | Every `packages/contracts/*.yaml` lints (Redocly, pinned) |
| Code CI | Web build | typecheck, vitest, production build |
| Code CI | Alert rules (promtool), Container build | Monitoring rules and the API image |
| Cross-role e2e (`e2e.yml`) | Playwright cross-role journey (Chromium) | The school as one product through the real UI (section 3) |
| Migrations (`migrations.yml`) | Alembic up -> down -> up (PostgreSQL 16, schema diff) | Downgrades leave nothing behind; the re-upgraded schema is identical |
| Accessibility scan (`a11y.yml`) | axe WCAG 2.2 A/AA; Browser journey through the real UI | No serious/critical violations; offline + withdrawal journey on PostgreSQL |
| Docs CI (`docs.yml`) | Markdown lint, Cross-reference link check | Docs lint-clean, no broken relative links |
| Dependency audit (`security.yml`) | pip-audit, npm audit | No known-vulnerable runtime dependencies |

Path-filtered workflows only run when their paths change; GitHub treats a required check that did
not run as pending, so mark path-filtered checks required only together with a "skipped is
success" rule, or require them on the release workflow instead (which always runs all of them).

ESLint (jsx-a11y strict) runs in `make web-test` and in the release workflow's web gate.

## 3. The cross-role end-to-end suite

`apps/web/e2e` (Playwright, Chromium only). `playwright.config.ts` starts both servers itself:

1. `e2e/scripts/start-api.sh` — deletes and re-creates a SQLite database, seeds the synthetic
   demo cohort (`services/core-api/src/taleem_core/tools/demo_cohort.py`), then runs uvicorn.
2. A production `next build` of `apps/web` pointed at that API, then `next start`.
3. `e2e/global-setup.ts` provisions synthetic staff accounts (author, subject expert,
   safeguarding lead) exactly as an operator does (`POST /v1/identity/staff`).

| Spec | Flow |
| --- | --- |
| `guardian.e2e.ts` | Guardian sign-in; enrol a synthetic child and give consent; read the demo learner's progress |
| `learner.e2e.ts` | Family code + PIN sign-in; the examinations overview (internal, online only, closed until practice is done); a chosen lesson with the deterministic AI Teacher ("explain another way", "ask your teacher", answering until the teacher steps back; the rest of its practice is then answered through the sessions API, as the suite has no answer key); homework submit with the contact-details redaction note; the unit check that lesson opens (one question answered with the connection cut: saved on the phone, replayed once when back online); the math end-of-grade examination it opens |
| `offline-packages.e2e.ts` | Save a whole grade-4 subject to the phone (signed package, verified in the browser), survive a reload, remove it |
| `offline-play.e2e.ts` | Save a lesson, cut the connection (Playwright offline context), play it from IndexedDB with every answer saved on the phone, reconnect and see the sync badge reach "All work sent" |
| `placement.e2e.ts` | Grade placement ("Find your level"): choose who is answering, answer every subject's adaptive run, see a starting point per subject |
| `studio.e2e.ts` | Author creates a draft through the form (and sees it is not yet submittable), completes it in the draft editor (prose, details, recorded audio, a registered diagram, items of every scored kind, hints, misconception, remediation) and submits it; a different person (subject expert) approves the stage |
| `safeguarding.e2e.ts` | A child uses "Tell a grown-up"; a non-lead staff account is refused the queue; the safeguarding lead sees the concern |
| `report-cards.e2e.ts` | The guardian opens a seeded system-issued report card and marks it seen; the learner finds the same card under "My report cards" |
| `pending.e2e.ts` | `test.fixme` placeholder (the teacher's class report-card view) for a flow not yet covered |

Selectors are roles, labels and the app's own i18n strings (`t()` from `lib/i18n`), so copy
changes do not break the suite and a removed message key fails `tsc`. Specs are `*.e2e.ts`, so the
vitest unit suite never collects them.

The same journey runs **without a browser** in the normal pytest gate:
`services/core-api/tests/test_e2e_journey.py` (`TestClient` over the composed app).

When a pending flow is signed off (report cards, offline play), replace its `test.fixme` in
`pending.e2e.ts` with a real spec in the same PR.

## 4. Releasing

Release workflow: `.github/workflows/release.yml`, manual (`workflow_dispatch`) from `main` only.

1. Bump the version: `VERSION.md` ("Current version", "Milestone", history row) and a matching
   `CHANGELOG.md` section, through a normal PR.
2. Actions → **Release** → Run workflow on `main` with `create_tag` **off** (dry run). Every gate
   runs on that exact commit:
   - **backend** — ruff, black, mypy strict, pytest + 85% coverage (includes the API journey)
   - **migrations** — Alembic up → down → up on PostgreSQL with a schema diff
   - **web** — typecheck, ESLint, vitest, production build
   - **e2e** — the Playwright cross-role suite
   - **contracts** — Redocly lint of every OpenAPI contract
   - **docs** — markdownlint with the repository config
   - **release checks** — `scripts/release.sh` (versions agree, tag not yet cut)
3. Re-run with `create_tag` **on**. The `tag` job waits for approval from the `release`
   environment's required reviewers (configure the environment under Settings → Environments),
   then pushes the annotated tag named by `VERSION.md`'s milestone at the tested commit.

A failed gate means no tag. Fix forward on `main` and run the workflow again; never tag around a
red gate.

## 5. Running everything locally

One-time setup:

```bash
make install                          # backend venv + dev deps (services/core-api/.venv)
cd apps/web && npm ci                 # web deps (includes @playwright/test)
npm run e2e:install                   # Playwright Chromium (once per Playwright version)
```

The gates, as CI runs them:

```bash
make lint                             # ruff + black --check + mypy (strict)
make test                             # pytest with the 85% coverage gate
cd services/core-api && .venv/bin/pytest tests/test_e2e_journey.py   # the API journey alone
make web-test                         # tsc + eslint + vitest
make contracts                        # Redocly lint of every OpenAPI contract
make docs-verify                      # markdownlint (repo config)
make gates                            # all of the above in one go
```

The cross-role browser suite (starts and stops the API and web servers itself):

```bash
cd apps/web
npm run e2e                           # build + run; report in .e2e-output/html-report/
E2E_SKIP_BUILD=1 npm run e2e          # reuse .next (only if it was built for the same API URL)
npx playwright test e2e/studio.e2e.ts --headed   # one spec, watching the browser
npm run e2e:report                    # open the last HTML report
```

Ports default to API `8780` and web `3280`; override with `E2E_API_PORT` / `E2E_WEB_PORT`. The
SQLite file defaults to `$TMPDIR/taleem-e2e.sqlite` (`E2E_DB_FILE`) and is re-created every run.
`E2E_CORE_SRC` points the API at another checkout's `services/core-api/src` (default: this one).
Output (traces, screenshots, the HTML report) goes to `apps/web/.e2e-output/` (`E2E_OUT`), which
is git-ignored.

The migration round trip against a local PostgreSQL (a disposable database only):

```bash
export CS_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/taleem_scratch
cd services/core-api && . .venv/bin/activate
alembic upgrade head && alembic downgrade base && alembic upgrade head
```

The other journeys stay available: `make e2e` (recorded HTTP journey on PostgreSQL),
`make e2e-web` (PostgreSQL browser journey with offline sync and withdrawal), `make a11y`.

## Change Log

| Date | Change | Owner |
| --- | --- | --- |
| 2026-12-12 | Initial release engineering: branch/merge policy, required checks, cross-role e2e suite, migration round trip, gated release workflow, local runbook. | Engineering |
