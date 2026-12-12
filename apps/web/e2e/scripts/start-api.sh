#!/usr/bin/env bash
# Playwright `webServer` for the cross-role e2e suite: a fresh SQLite database seeded with the
# SYNTHETIC demo cohort (services/core-api/src/taleem_core/tools/demo_cohort.py), then uvicorn in
# the foreground. (The Studio spec creates and completes its own draft through the UI.)
#
# Synthetic data only: the reserved @example.org demo families, a demo teacher, demo lessons
# labelled "[DEMO · unreviewed AI draft]". The database file is deleted and re-created every run.
#
#   E2E_API_PORT  (8780)                     the API port (must match playwright.config.ts)
#   E2E_WEB_PORT  (3280)                     the web origin allowed by CORS
#   E2E_DB_FILE   (<tmp>/taleem-e2e.sqlite)  the SQLite file (deleted first)
#   E2E_JWT_SECRET, E2E_GUARDIAN_PASSPHRASE, E2E_LEARNER_PIN, E2E_TEACHER_PASSPHRASE,
#   E2E_GUARDIAN_B_PASSPHRASE
#                 synthetic credentials (defaults in e2e/support/env.ts; same defaults here)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../../.." && pwd)"
CORE="$ROOT/services/core-api"

API_PORT="${E2E_API_PORT:-8780}"
WEB_PORT="${E2E_WEB_PORT:-3280}"
DB_FILE="${E2E_DB_FILE:-${TMPDIR:-/tmp}/taleem-e2e.sqlite}"

if [ "${TALEEM_ENV:-}" = "production" ]; then
  echo "refusing: TALEEM_ENV=production (the e2e suite writes synthetic data)" >&2
  exit 1
fi

# The project venv when present (local); CI installs into the runner's Python.
if [ -f "$CORE/.venv/bin/activate" ]; then
  # shellcheck disable=SC1091
  . "$CORE/.venv/bin/activate"
fi
# E2E_CORE_SRC lets a run target another checkout's backend source (default: this worktree).
export PYTHONPATH="${E2E_CORE_SRC:-$CORE/src}${PYTHONPATH:+:$PYTHONPATH}"

rm -f "$DB_FILE" "$DB_FILE-journal" "$DB_FILE-wal" "$DB_FILE-shm"
export TALEEM_ENV=local
export TALEEM_DATABASE_URL="sqlite:///$DB_FILE"
export TALEEM_JWT_DEV_SECRET="${E2E_JWT_SECRET:-e2e-synthetic-dev-secret-not-for-any-deployment-0001}"
export TALEEM_CORS_ALLOWED_ORIGINS="http://127.0.0.1:$WEB_PORT,http://localhost:$WEB_PORT"
export TALEEM_LOG_LEVEL="${TALEEM_LOG_LEVEL:-WARNING}"
export TALEEM_DEMO_GUARDIAN_PASSPHRASE="${E2E_GUARDIAN_PASSPHRASE:-synthetic e2e guardian passphrase 7719}"
export TALEEM_DEMO_LEARNER_PIN="${E2E_LEARNER_PIN:-4826}"
export TALEEM_DEMO_TEACHER_PASSPHRASE="${E2E_TEACHER_PASSPHRASE:-synthetic e2e teacher passphrase 3307}"
# Family B (the isolation family: its learner is in no class of the demo teacher) gets a known
# synthetic passphrase so the teacher spec can read that learner's ref. This throwaway database only.
export TALEEM_DEMO_GUARDIAN_B_PASSPHRASE="${E2E_GUARDIAN_B_PASSPHRASE:-synthetic e2e family b passphrase 8843}"
# The deterministic AI Teacher: no provider configured, so explanations come from the lesson only.
unset TALEEM_AI_PROVIDER

cd "$CORE"
echo "== e2e api: seeding the synthetic demo cohort into $DB_FILE"
# The seeders log every domain event as JSON lines; show only their own summary lines, and the
# full log if one fails.
SEED_LOG="$(mktemp "${TMPDIR:-/tmp}/taleem-e2e-seed.XXXXXX")"
seed() {
  if ! "$@" >"$SEED_LOG" 2>&1; then
    echo "== e2e api: seeding failed: $*" >&2
    tail -n 40 "$SEED_LOG" >&2
    exit 1
  fi
  grep -v '^{' "$SEED_LOG" || true
}
seed python -m taleem_core.tools.demo_cohort
rm -f "$SEED_LOG"

echo "== e2e api: uvicorn on http://127.0.0.1:$API_PORT"
exec python -m uvicorn taleem_core.main:app --host 127.0.0.1 --port "$API_PORT" --workers 1 --log-level warning
