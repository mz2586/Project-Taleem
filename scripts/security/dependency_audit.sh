#!/usr/bin/env bash
# Dependency vulnerability audit: the same checks as .github/workflows/security.yml, runnable
# locally through `make audit` (and `make security`).
#
#   scripts/security/dependency_audit.sh            # pip-audit (core-api lock) + npm audit (web)
#   AUDIT_SKIP_NPM=1 scripts/security/dependency_audit.sh
#   AUDIT_KMS_EXTRAS=1 scripts/security/dependency_audit.sh   # also audit the optional KMS SDKs
#
# pip-audit runs from a throwaway virtualenv pinned to the CI version (2.10.1) unless PIP_AUDIT
# names an existing binary, so the project venv is never modified. Both tools query public
# advisory databases (network required). Findings are never suppressed: a non-zero exit means
# "upgrade the dependency", not "add an ignore".
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOCK="$ROOT/services/core-api/requirements.lock"
WEB="$ROOT/apps/web"
PIP_AUDIT_VERSION="2.10.1"
status=0

if [ -z "${PIP_AUDIT:-}" ]; then
  tool_dir="${PIP_AUDIT_DIR:-${TMPDIR:-/tmp}/taleem-pip-audit-$PIP_AUDIT_VERSION}"
  if [ ! -x "$tool_dir/bin/pip-audit" ]; then
    echo "== pip-audit: installing $PIP_AUDIT_VERSION into $tool_dir (isolated venv)"
    python3 -m venv "$tool_dir"
    "$tool_dir/bin/pip" install --quiet --upgrade pip
    "$tool_dir/bin/pip" install --quiet "pip-audit==$PIP_AUDIT_VERSION"
  fi
  PIP_AUDIT="$tool_dir/bin/pip-audit"
fi

echo "== pip-audit: $LOCK"
"$PIP_AUDIT" --strict --desc on -r "$LOCK" || status=1

if [ "${AUDIT_KMS_EXTRAS:-0}" = "1" ]; then
  # The KMS SDKs are optional extras installed only on a host that selects that backend; they are
  # not in the lock, so audit the current releases the extras would resolve to.
  echo "== pip-audit: optional KMS extras (boto3, google-cloud-kms)"
  extras="$(mktemp)"
  printf 'boto3\ngoogle-cloud-kms\n' >"$extras"
  "$PIP_AUDIT" --desc on -r "$extras" || status=1
  rm -f "$extras"
fi

if [ "${AUDIT_SKIP_NPM:-0}" != "1" ]; then
  echo "== npm audit: $WEB (production dependencies, high and above)"
  (cd "$WEB" && npm audit --omit=dev --audit-level=high) || status=1
fi

if [ "$status" -ne 0 ]; then
  echo "== dependency audit: FINDINGS (see above)"
else
  echo "== dependency audit: clean"
fi
exit "$status"
