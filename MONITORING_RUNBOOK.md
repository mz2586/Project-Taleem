# Monitoring Runbook

Status: **Software Completion Mode.** Operational runbook for the observability that is **actually
implemented** in `core-api`: the golden-signal metrics, the `/v1/ops/status` summary, the
`/metrics` exposition, the operator kill switch, and the alert rules defined as code in
[`infra/monitoring/alerts.yml`](infra/monitoring/alerts.yml). It maps each alert to its meaning and a
first response. Design rationale lives in
[docs/07-engineering/38-monitoring.md](docs/07-engineering/38-monitoring.md); incident handling in
[INCIDENT_RESPONSE.md](INCIDENT_RESPONSE.md); pilot operations in
[PILOT0_OPERATIONS.md](PILOT0_OPERATIONS.md); database backup and restore in
[BACKUP_RESTORE_RUNBOOK.md](BACKUP_RESTORE_RUNBOOK.md); load, soak and spike evidence in
[tests/perf/README.md](tests/perf/README.md).

> **Overriding rule:** a child-safety signal outranks any availability or latency alert. When a
> safety concern and a technical alert coincide, act on safety first (see INCIDENT_RESPONSE.md).

**No alert reaches a person yet.** The rules are written, validated (`promtool check rules`) and
unit-tested (`promtool test rules`) in CI, but **no Prometheus, Alertmanager, paging tool or on-call
rota is configured**. Choosing and staffing the destination is an owner decision under M-Safe (§6).
Until then an alert that fires is seen by nobody.

---

## 1. What is instrumented

Every request passes through the observability middleware. Path-like labels carry the matched
**route template** (`/v1/learning/sessions/{session_id}:answer`), never the raw path, so the number
of series stays bounded however many sessions and learners exist. Unrouted requests share the label
`<unmatched>`; requests refused by the kill switch share `<halted>`.

| Metric (`/metrics`) | Type | Meaning |
| --- | --- | --- |
| `taleem_requests_total{method,path}` | counter | Traffic — one per request. |
| `taleem_errors_total{kind="client"}` | counter | Responses with status 4xx. |
| `taleem_errors_total{kind="server"}` | counter | Responses with status 5xx, including unhandled exceptions. |
| `taleem_request_duration_ms{path}` | sum + count | Latency mean (the `/v1/ops/status` average). |
| `taleem_http_request_duration_seconds{method,route,le}` | histogram | Bucketed latency for p95/p99 alerts. Bucket edges include 0.3 s and 0.8 s (PERF-01). |
| `taleem_problem_responses_total{status,code}` | counter | Every RFC 9457 problem response by stable code (`CONSENT_REQUIRED`, `RATE_LIMITED`, …). |
| `taleem_sync_deltas_total{status}` | counter | Offline-sync deltas by outcome: `applied`, `duplicate`, `ignored`, `conflict`. |
| `taleem_sync_batches_refused_total{code}` | counter | Whole sync batches refused by the learner gate (`CONSENT_REQUIRED`, `LEARNER_INACTIVE`). |
| `taleem_kill_switch_engaged` | gauge | `1` while the kill switch is engaged (read at scrape time). |
| `taleem_kill_switch_blocked_total` | counter | Child-facing requests refused while halted. |
| `taleem_ready` | gauge | `1` when `/health/ready` would return 200 (read at scrape time). |
| `taleem_rate_limit_store_errors_total{scope}` | counter | The shared PostgreSQL rate limiter failed and fell back to a per-process limit. |
| `taleem_rate_limited_total{scope}` | counter | Requests refused with 429 by the shared limiter. |
| `taleem_signer_errors_total{kind}` | counter | The KMS-held token signer failed: `remote` (the KMS refused, timed out or is unreachable) or `invalid_signature` (the KMS returned a signature that does not verify against the published public key). Zero on the `env` seed backend. |
| `taleem_db_pool_checked_out{pool}` / `taleem_db_pool_capacity{pool}` | gauge | SQLAlchemy pool connections in use vs `size + max_overflow`, per pool (`curriculum`, `learning`, `ops`, `identity`; school shares `identity`). |
| `taleem_backup_last_success_timestamp_seconds` | gauge (textfile) | Written by [`infra/monitoring/record_backup_success.sh`](infra/monitoring/record_backup_success.sh) after a successful backup. No scheduled backup calls it yet. |
| `taleem_safeguarding_concerns_unacknowledged{priority}` | gauge | Safeguarding concerns still `open` (no lead has acknowledged), per tier `T1`–`T3`. Read from the database at scrape time, so every instance reports the same value. |
| `taleem_safeguarding_concerns_overdue{priority}` | gauge | Unacknowledged concerns past the configured SLA for the tier. Always `0` for a tier with no threshold (the SLA is FD-06). |
| `taleem_safeguarding_sla_configured` | gauge | `1` only when every tier has a threshold in `TALEEM_SAFEGUARDING_ACK_SLA_SECONDS`. |
| `taleem_safeguarding_concerns_raised_total{priority,raised_by}` | counter | Concerns raised, by tier and by `student` / `guardian`. No ref, no category, no text. |
| `taleem_safeguarding_gauge_errors_total` | counter | The scrape could not read the safeguarding queue (the gauges above are then stale). |
| `taleem_ai_platform_daily_cost_micros` | gauge | AI inference spend for the current UTC day across every learner, in micro-USD, read from the shared usage ledger at scrape time (same value on every instance). |
| `taleem_ai_platform_daily_cost_cap_micros` | gauge | `TALEEM_AI_PLATFORM_DAILY_COST_MICROS`; present only when a platform cap is set. |
| `taleem_ai_spend_gauge_errors_total` | counter | The scrape could not read the AI usage ledger (the spend gauge is then stale). |
| `taleem_ai_teacher_budget_refusals_total{reason}` | counter | Generative calls not made because the budget refused them: `learner_quota_exhausted`, `platform_spend_cap_exhausted` or `usage_ledger_unreadable`. The learner got the authored explanation. |
| `taleem_sessions_started_total`, `taleem_objectives_mastered_total`, `taleem_misconceptions_detected_total` | counter | Learning activity. |

The same signals are summarised, authenticated, at **`GET /v1/ops/status`** (role `system` or
`mentor`) under the `monitoring` and `counters` keys — use this when you cannot scrape `/metrics`:

```json
{
  "kill_switch": {"engaged": false, "reason": "", "changed_at": 0.0},
  "ready": true,
  "version": "0.1.0",
  "counters": {"sessions_started": 20, "objectives_mastered": 15, "misconceptions_detected": 1},
  "monitoring": {
    "requests_total": 214, "errors_server": 0, "errors_client": 3,
    "server_error_rate": 0.0, "avg_request_ms": 24.6
  }
}
```

The registry is per process. With more than one instance (or serverless invocations), Prometheus
must scrape each instance and the alert expressions aggregate across them.

---

## 2. Health probes

| Probe | Endpoint | Healthy | Use |
| --- | --- | --- | --- |
| Liveness | `GET /health` | `200` | Is the process up? (restart target) |
| Readiness | `GET /health/ready` | `200` (else `503`) | Are dependencies ready? (traffic gate) |
| Ops status | `GET /v1/ops/status` | `200` + `ready:true` | Operator dashboard / alert source |

`/health` and `/metrics` and `/v1/ops/*` stay reachable **even when the kill switch is engaged**, so
an operator can always observe and disengage.

---

## 3. Engaging / disengaging the halt

```sh
# Engage (halts child-facing routes with 503; health/ops stay up)
curl -XPOST /v1/ops/kill-switch:engage -H "Authorization: Bearer <system>" -d '{"reason":"incident"}'
# Disengage
curl -XPOST /v1/ops/kill-switch:disengage -H "Authorization: Bearer <system>"
```

Only a `system` operator may flip it (deny-by-default PDP). See INCIDENT_RESPONSE.md for when.

---

## 4. Alert rules as code

| File | Purpose |
| --- | --- |
| [`infra/monitoring/alerts.yml`](infra/monitoring/alerts.yml) | Prometheus alerting rules (27 rules in 9 groups). |
| [`infra/monitoring/alerts_test.yml`](infra/monitoring/alerts_test.yml) | `promtool test rules` cases: each alert fires on a bad synthetic series and stays quiet on a good one. |
| [`infra/monitoring/prometheus.yml`](infra/monitoring/prometheus.yml) | Template scrape config (job `taleem-core-api`); placeholder targets, no Alertmanager. |
| [`infra/monitoring/check_rules.sh`](infra/monitoring/check_rules.sh) | Runs `promtool check rules`, `check config` and `test rules` (pinned Prometheus 2.53.2). `make alerts-check`; CI job `Alert rules (promtool)`. |

Thresholds: API latency follows PERF-01 in
[docs/01-product/04-non-functional-requirements.md](docs/01-product/04-non-functional-requirements.md)
(p95 < 300 ms, p99 < 800 ms). Every other threshold is a **proposal** to tune once a real traffic
baseline exists; the dev-Codespace measurements behind them are in
[tests/perf/README.md](tests/perf/README.md).

| Alert | Severity | Fires when |
| --- | --- | --- |
| `TaleemApiDown` | critical | `up{job="taleem-core-api"} == 0` for 2 min |
| `TaleemNotReady` | critical | `taleem_ready == 0` for 2 min |
| `TaleemHigh5xxRate` / `…Critical` | warning / critical | 5xx > 1% of requests for 5 min / > 5% for 2 min |
| `TaleemLatencyP95OverBudget` | warning | p95 > 300 ms for 10 min (credential routes excluded) |
| `TaleemLatencyP99OverBudget` | warning | p99 > 800 ms for 10 min (credential routes excluded) |
| `TaleemSignInLatencyOverBudget` | warning | sign-in p95 > 1.5 s for 10 min (proposed budget) |
| `TaleemKillSwitchEngaged` | critical | `taleem_kill_switch_engaged == 1` |
| `TaleemConsentRefusalSpike` | warning | > 20 `CONSENT_REQUIRED` responses in 15 min |
| `TaleemRateLimitStoreErrors` | warning | any shared-limiter store error in 5 min |
| `TaleemAuthFailureSpike` | warning | > 200 responses with status 401 in 10 min, sustained 5 min |
| `TaleemAuthRateLimitedSpike` | warning | > 30 `RATE_LIMITED` responses in 10 min |
| `TaleemTokenSigningFailing` | critical | any KMS token-signing failure in 5 min |
| `TaleemSyncBatchRejectionSpike` | warning | > 20 sync batches refused or invalid in 15 min |
| `TaleemSyncConflictRatioHigh` | warning | > 5% of synced deltas conflict for 15 min |
| `TaleemDbPoolSaturation` | warning | a pool > 80% checked out for 5 min |
| `TaleemDbPoolExhausted` | critical | a pool 100% checked out for 2 min |
| `TaleemBackupStale` | critical | last successful backup > 26 h old |
| `TaleemBackupNeverReported` | warning | no backup has ever reported success (expected today) |
| `TaleemSafeguardingConcernAwaiting` | critical, `team: safeguarding` | a T1 concern is unacknowledged |
| `TaleemSafeguardingConcernAwaitingLowerTier` | warning, `team: safeguarding` | a T2/T3 concern is unacknowledged |
| `TaleemSafeguardingConcernOverdue` | critical, `team: safeguarding` | a concern is past its configured SLA (never while unset) |
| `TaleemSafeguardingSlaNotSet` | warning, `team: safeguarding` | a tier has no SLA threshold for 1 h (expected today: FD-06) |
| `TaleemSafeguardingGaugesFailing` | critical, `team: safeguarding` | the scrape could not read the safeguarding queue |
| `TaleemAiSpendNearDailyCap` | warning | today's AI spend ≥ 80% of `TALEEM_AI_PLATFORM_DAILY_COST_MICROS` (silent with no cap) |
| `TaleemAiSpendCapReached` | warning | today's AI spend ≥ the platform cap: AI rephrasing is off until 00:00 UTC |
| `TaleemAiSpendGaugeFailing` | warning | the scrape could not read the AI usage ledger |

The `team: safeguarding` rules go to the safeguarding lead, not to engineering on-call — and **no
receiver routes that label yet**. The destination is unconfigured until M-Safe (§6).

---

## 5. Each alert: meaning and first response

Capture the `x-correlation-id` of a failing response and the matching log lines before changing
anything. If children are affected and the cause is not understood within minutes, engage the kill
switch (§3) and then triage.

### TaleemApiDown

**Meaning:** Prometheus cannot scrape `/metrics`: the process has crashed, is not listening, or the
network path is broken. **First response:** check `GET /health` directly; read the platform's
deploy and process logs; if a deploy just happened, roll back. If the database is reachable but the
process will not start, check configuration refusals at boot (production refuses a dev JWT seed and
a KDF below 600 000 iterations).

### TaleemNotReady

**Meaning:** the process is up but `/health/ready` probes fail, so it should not receive traffic.
**First response:** `GET /health/ready` shows which check failed. Fix the dependency (usually the
database); do not route traffic to the instance until it reports ready.

### TaleemHigh5xxRate

**Meaning:** more than 1% (warning) or 5% (critical) of requests end in a server error, unhandled
exceptions included. **First response:** group recent `"status": 5xx` log lines by `path`; one route
points to a code or data defect, every route points to the database or a bad deploy. An unhandled
exception answers the client with a generic `INTERNAL_ERROR` problem (no exception text, no stack
trace) and logs one `unhandled_exception` line with the exception type, the route template and the
last code locations (`file:line:function`, no values); search by the `traceId` the client quotes.
Roll back a deploy first; otherwise follow INCIDENT_RESPONSE.md.

### TaleemLatencyP95OverBudget

**Meaning:** p95 (or p99) latency of non-credential routes is over the PERF-01 budget for 10
minutes. **First response:** check `TaleemDbPoolSaturation` and host CPU first. Find the slow route:
`histogram_quantile(0.95, sum by (le, route) (rate(taleem_http_request_duration_seconds_bucket[10m])))`.
In the dev-Codespace runs, `GET /v1/offline/packages` was the costliest read (tests/perf/README.md).

### TaleemSignInLatencyOverBudget

**Meaning:** sign-in p95 is over the proposed 1.5 s. Every sign-in runs PBKDF2 at 600 000 iterations,
so this means CPU saturation or a sign-in burst (a class arriving at once, or a credential-stuffing
attempt). **First response:** check `taleem_rate_limited_total` and the 429 count — a rising 429 rate
with many distinct addresses is an attack, not load. Never lower the KDF cost to recover latency; add
capacity instead.

### TaleemKillSwitchEngaged

**Meaning:** an operator engaged the halt; child-facing routes return 503. **First response:**
confirm with the incident lead that it was intended and that an incident record exists
(INCIDENT_RESPONSE.md). Disengage only when the incident lead says so (§3). An unexplained engage is
itself a security incident.

### TaleemConsentRefusalSpike

**Meaning:** many learners are being refused for missing consent. Causes: a guardian bulk-withdrawal,
a consent policy-version bump that invalidated existing grants, or a regression in consent
derivation. **First response:** compare with recent deploys and policy changes; check the identity
audit trail for `consent.withdrawn` and `learner.sign_in_denied_no_consent`. If it is a regression,
treat it as a child-data incident (children's state is being misread) and follow INCIDENT_RESPONSE.md
— never "fix" it by bypassing the consent gate.

### TaleemRateLimitStoreErrors

**Meaning:** the PostgreSQL-backed limiter failed and each instance fell back to its own in-process
limit, so sign-in throttling is weaker across instances (the per-account lockout is unaffected).
**First response:** check database health and the `identity.rate_limit_bucket` table; log lines
`rate_limit_store_unavailable` carry the error type. Restore the store; the limiter recovers by
itself.

### TaleemAuthFailureSpike

Also covers `TaleemAuthRateLimitedSpike`.

**Meaning:** an unusual number of 401 responses (rejected bearer tokens and failed sign-ins share
one uniform response) or of `RATE_LIMITED` refusals on the public credential routes. Causes, most
likely first: credential stuffing against guardian accounts, PIN guessing against a family code, a
client or build sending expired tokens, a signing-key rotation that dropped the previous kid from the
JWKS too early, or (for 429s) many families behind one address when `TALEEM_CLIENT_IP_HEADER` is not
set for the edge. **First response:** split by route:
`sum by (path) (increase(taleem_requests_total{path=~".*(signin|recover|roster|refresh).*"}[10m]))`.
Check the identity audit trail for `guardian.sign_in_failed`, `learner.sign_in_failed` and lockout
events, and whether many accounts or one are targeted. If tokens fail right after a key rotation,
put the previous key back in `TALEEM_KMS_TOKEN_PREVIOUS_KEY_REFS` (or `TALEEM_JWT_VERIFICATION_KEYS`)
and redeploy (§10). A targeted attack on children's accounts is a child-safety incident:
INCIDENT_RESPONSE.md. Never raise the rate limits or the lockout threshold to make the alert stop.

### TaleemTokenSigningFailing

**Meaning:** the KMS-held token signing key could not produce a valid signature, so sign-in, session
refresh and teacher sign-in fail. `kind="remote"`: the KMS refused or is unreachable (key disabled
or scheduled for deletion, permission removed from the workload identity, regional outage, network
policy). `kind="invalid_signature"`: the KMS answered with a signature that does not verify against
the public key read at boot, meaning the key reference now points at a different key (an AWS alias
re-pointed, a Cloud KMS version disabled and another used) or the response was tampered with.
**First response:** check the KMS key's state and the workload's permission on it in the provider
console or audit log (every `Sign` call is logged there). Do not switch production to the `env` seed
backend to restore sign-in: production refuses it, and a seed in an environment variable is the
exposure FD-14 removes. For `invalid_signature`, treat it as a possible key compromise
(INCIDENT_RESPONSE.md) until the cause is known. Learners already signed in keep working until their
access tokens expire.

### TaleemSyncBatchRejectionSpike

**Meaning:** devices' offline batches are being refused (learner gate: consent withdrawn or account
inactive) or are invalid (`UNKNOWN_DELTA_TYPE`, `MISSING_STUDENT_REF`). Devices keep refused deltas,
so nothing is lost yet, but children's offline work is not arriving. `TaleemSyncConflictRatioHigh`
means deltas arrive but conflict. **First response:** split by code
(`taleem_sync_batches_refused_total` vs `taleem_problem_responses_total`). Invalid deltas after a
client release point to a client/server contract mismatch: hold the client rollout. Refusals point
back to consent state (see the consent alert).

### TaleemDbPoolSaturation

**Meaning:** a SQLAlchemy pool is over 80% (warning) or fully (critical) checked out; further
requests wait for a connection and then fail. **First response:** check for slow queries and lock
waits (`pg_stat_activity`), then for a traffic surge. Each process holds up to 15 connections per
pool across 4 pools; confirm the server's `max_connections` covers every instance before adding
instances.

### TaleemBackupStale

**Meaning:** no successful database backup for over 26 hours. `TaleemBackupNeverReported` means no
backup job has ever reported — **expected today**, because no scheduled backup exists
(BACKUP_RESTORE_RUNBOOK.md §5). **First response:** check the backup job's own logs; run a manual
dump and the drill (`make backup-drill`). The job must call `record_backup_success.sh` only after a
verified dump.

### TaleemSafeguardingConcernAwaiting

**Meaning:** a child or a guardian raised a safeguarding concern and no safeguarding lead has
acknowledged it (`…LowerTier` for T2/T3). This is a child-safety signal and outranks every technical
alert. **First response:** the safeguarding lead signs in at `/safeguarding`, opens the concern and
acknowledges it. Engineering never opens a concern's free text and never contacts the family. A
concern a child raised may be about their own household: do not contact the guardian until they are
ruled out ([docs/03-security-privacy/59-safeguarding-concerns.md](docs/03-security-privacy/59-safeguarding-concerns.md)).

### TaleemSafeguardingConcernOverdue

**Meaning:** an unacknowledged concern is older than the tier's configured threshold
(`TALEEM_SAFEGUARDING_ACK_SLA_SECONDS`). It cannot fire while the SLA is unset. **First response:** as
above, and record the breach for the safeguarding review.

### TaleemSafeguardingSlaNotSet

**Meaning:** at least one tier has no acknowledge-within threshold. **Expected today**: the numbers are
an owner decision (FD-06); doc 52's values are planning assumptions awaiting clinical sign-off, and
the software never invents one. **First response:** none in engineering; it resolves when the owner
sets the thresholds.

### TaleemSafeguardingGaugesFailing

**Meaning:** `/metrics` could not read the safeguarding queue (database error), so the two alerts
above are blind. **First response:** treat as a database incident (§`TaleemNotReady`); the log line
`safeguarding_gauges_unavailable` carries the error type. Until fixed, the lead checks `/safeguarding`
by hand.

### TaleemAiSpendNearDailyCap

Also covers `TaleemAiSpendCapReached` and `TaleemAiSpendGaugeFailing`.

**Meaning:** today's (UTC) AI inference spend, read from the shared usage ledger, has reached 80% of
the platform cap `TALEEM_AI_PLATFORM_DAILY_COST_MICROS` (FD-03 §9.6). At 100% every generative call
is refused before it is made, and every child is served the authored explanation until 00:00 UTC.
Lessons are not affected. `…GaugeFailing` means the scrape cannot read the ledger, so the two spend
alerts are blind. **First response:** compare `taleem_ai_teacher_generation_total` and
`taleem_ai_teacher_budget_refusals_total{reason}` with the usual daily pattern. A spike in one
learner's usage is capped by the per-learner quota, so a platform-wide spike means many learners or
a cost change: check the per-learner view (`by_learner` on the ledger) and the adapter's price
constants. Raise the cap only with the founder's agreement (FD-07 envelope). To stop all spend at
once, turn off the `ai_teacher.generative_rephrase` flag; the authored path is unchanged. For
`…GaugeFailing`, treat it as a database incident (§`TaleemNotReady`); the log line
`ai_spend_gauge_unavailable` carries the error type.

---

## 6. Alert destination — not configured (owner decision, M-Safe)

The rules evaluate nowhere and notify no one until the following exist. None of them is an
engineering decision:

| Needed | Why | Owner |
| --- | --- | --- |
| A deployed Prometheus (or a managed equivalent) scraping every instance | Rules need an evaluator; the scrape config is a template with placeholder targets | Hosting decision (FD-02) |
| An Alertmanager (or the managed tool's router) with receivers per severity | `critical` pages, `warning` goes to a channel | Engineering, once the tool is chosen |
| A paging tool account (for example PagerDuty or Opsgenie) | Somewhere a page can reach a phone | Owner / budget |
| A staffed on-call rota with named primary and secondary | Master scope §19: on-call is ⚫ M-Safe | Owner + safeguarding lead |
| Routing for child-safety signals to the safeguarding lead | Child-safety signals outrank availability (overriding rule above). The rules already carry `team: safeguarding`; a receiver matching that label must reach the lead's rota, not engineering on-call | Safeguarding lead (M-Safe) |

When these exist: fill in the `alerting:` block in `infra/monitoring/prometheus.yml`, route
`severity="critical"` to the pager, run a game-day that fires each alert once
(OBS-04), and record the result here.

---

## 7. Pre-flight smoke check

Before opening a pilot session, run the synthetic-user simulator against the target build. It drives
complete journeys, verifies signed offline packages, injects failures, and confirms recovery. A
non-zero exit means **do not proceed**.

```sh
make simulate                       # 20 students, offline + failure-injection, quiet
# or, for a JSON artifact to attach to the session record:
python -m taleem_core.tools.pilot_simulator --students 20 --offline --fail-inject --json smoke.json
```

Expected: `verdict: PASS`, all invariants `PASS`, `errors: []`. Investigate any `FAIL` before use.

---

## 8. Escalation

1. Capture the `correlation_id` from the failing response header (`x-correlation-id`) and the
   matching log lines.
2. For any child-safety or child-data signal → INCIDENT_RESPONSE.md (S0/S1) immediately.
3. For availability/latency → engage the kill switch if children are affected, then triage.

---

## 9. Rotating the AI provider key (`TALEEM_AI_ANTHROPIC_API_KEY`)

Applies only after FD-03 is approved and the Claude adapter is configured
([FD-03](docs/decisions/FD-03-ai-provider-residency.md) §9.1). Rotate
on a schedule, when someone with access leaves, and immediately if the key may have leaked.

Why there is no downtime: an Anthropic workspace can hold more than one active key, and each
instance reads the key once at boot. Old and new instances run side by side during a rolling
deploy, each with a valid key. If a call fails anyway (for example a revoked key returns 401), the
adapter raises `ProviderResponseError` and the child gets the authored explanation; nothing errors.

1. **Create the new key** in the dedicated FD-03 workspace (the one with
   `allowed_inference_geos: ["us"]`), never in another workspace. Name it with the date, for example
   `taleem-core-api-2027-01`. Do not test it from the Console or a laptop.
2. **Store it** as the new value of `TALEEM_AI_ANTHROPIC_API_KEY` in the target environment's
   secret store. Change nothing else. The key never goes into the repository, a ticket or a chat.
3. **Roll the instances** with the platform's normal rolling deploy or restart. Production refuses to
   boot if the variable is empty or malformed (`load_settings`), so a bad paste stops at the first
   new instance instead of reaching children.
4. **Verify on live traffic** for at least one school session:
   - the safety-event log has `decision=accepted` events again, and no new run of
     `decision=unavailable reason=ProviderResponseError`;
   - `taleem_ai_teacher_generation_total{status="unavailable"}` is not rising;
   - in the Console, the new key shows recent use and the old key shows none after the deploy
     finished (if the Console shows key usage for this organisation; otherwise rely on the two
     checks above).
5. **Disable the old key** in the Console (or with the Admin API). Watch the same signals for
   15 minutes; a rise in `unavailable` means an instance still holds the old key, so restart it.
6. **Delete the old key** after 24 hours without use. Record the rotation date and who did it
   (never the key) with the environment's deploy record.

**Suspected leak:** do steps 1–3 at once, then disable the old key without waiting for step 4.
Children see only the authored explanation while instances restart. If the new key cannot be
created quickly, turn off the `ai_teacher.generative_rephrase` flag first; that stops every call.

---

## 10. Rotating the token signing key (KMS backends)

Applies once FD-14 names a KMS and production runs `TALEEM_SIGNER_BACKEND=aws-kms` or `gcp-kms`.
Configuration, permissions and secret injection are in
[docs/03-security-privacy/SECRETS_AND_SIGNING_KEYS.md](docs/03-security-privacy/SECRETS_AND_SIGNING_KEYS.md).
Rotation is an overlap, never a flag day: verifiers accept the previous key until every token it
signed has expired.

1. **Create the new key version** (AWS: a new asymmetric key; Cloud KMS: a new version of the same
   key) with the same algorithm and the same least-privilege grant to the Core API identity.
2. **Deploy with both keys:** `TALEEM_KMS_TOKEN_KEY_REF` = the new key, and the old one added to
   `TALEEM_KMS_TOKEN_PREVIOUS_KEY_REFS` (`kid=ref`, using the kid the old key was published under;
   leave the kid out if it was the thumbprint). New tokens carry the new kid; old tokens still verify.
3. **Verify:** `GET /.well-known/jwks.json` lists both kids; sign-in works; `TaleemTokenSigningFailing`
   and `TaleemAuthFailureSpike` stay quiet.
4. **After the longest token lifetime has passed** (access-token TTL in
   `identity/application/tokens.py`), remove the old key from `TALEEM_KMS_TOKEN_PREVIOUS_KEY_REFS`
   and redeploy, then disable the old key version in the KMS. Schedule destruction per the key
   inventory that FD-14 approval must include.

**Suspected compromise of a signing key:** skip the overlap. Deploy with the new key and *without*
the old one, then disable the old key at once. Every session signed by the old key is rejected and
children sign in again; that is the intended cost. Record it as an S1 incident (INCIDENT_RESPONSE.md).

The offline-package signing key (`TALEEM_OFFLINE_SIGNING_SEED`) is still a seed injected as a secret
file; moving it to a KMS needs a client-side key-set change in the offline module and is listed as
open in the threat model.
