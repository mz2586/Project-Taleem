# Secrets and Signing Keys: Injection per Provider

| | |
| --- | --- |
| **Status** | Engineering ready; the provider is **not chosen** (FD-02 hosting, FD-14 key storage) |
| **Last updated** | 2026-12-12 |
| **Code** | `services/core-api/src/taleem_core/platform/config.py`, `auth/signer.py`, `auth/kms_providers.py`, `auth/setup.py` |
| **Infrastructure** | `infra/terraform/modules/security` (provider-neutral contract) |
| **Related** | [FD-14 brief](../decisions/FD-14-signing-key-storage.md) · [Threat model 2026-12](THREAT_MODEL_2026-12.md) · [Monitoring runbook §10](../../MONITORING_RUNBOOK.md) |

This document says how secrets and the token signing key reach the Core API on each candidate
host. It does not choose a host. Every section below is ready to apply once the founder records
FD-02 and FD-14; until then development and the synthetic pilot keep the `env` seed backend.

## 1. What the application enforces

Production (`TALEEM_ENV=production`) refuses to start when any of these is true
(`_assert_production_safe`, tests in `test_secrets_config.py`, `test_kms_providers.py`,
`test_signer_port.py`):

- the token signing seed is the well-known development seed, is not 32 bytes, or equals the
  offline-package seed;
- the offline-package seed is the built-in development seed;
- a KMS backend is selected without a key reference, or with a signing seed still set;
- the database URL uses a repository or placeholder password (`local-dev-only`, `changeme`,
  `password`, `postgres`, …) or sets `sslmode=disable` / `allow`;
- the AI provider key is a placeholder value;
- a CORS origin is `*`, a wildcard pattern, or not `https://`;
- the KDF work factor is below 600 000 iterations, or the database URL is unset.

At boot, a KMS backend also reads the key's public half from the KMS and refuses a key of the
wrong type or usage, a key that does not offer the expected signing algorithm, a public key that
does not match the optional pin, and (Cloud KMS) a reference that is not a single key version.

`Settings` never prints a secret: seeds, the database URL, the development secret and the AI key are
excluded from its `repr`.

## 2. How secrets are injected

Every secret setting can be supplied as a file instead of a plaintext environment variable:
set `NAME_FILE=/path/to/file` and the application reads the file (a trailing newline is removed).
Setting both `NAME` and `NAME_FILE` is refused, as is an unreadable file.

| Secret setting | Needed when |
| --- | --- |
| `TALEEM_DATABASE_URL` | always in production |
| `TALEEM_OFFLINE_SIGNING_SEED` | always in production (offline packages; see §5) |
| `TALEEM_JWT_SIGNING_SEED` | only on the `env` signer backend (not production once FD-14 lands) |
| `TALEEM_AI_ANTHROPIC_API_KEY` | only after FD-03 approval |
| `TALEEM_JWT_DEV_SECRET` | development and CI only; unused in production |

Prefer file mounts: a file is not visible in the process environment, in `/proc/<pid>/environ`,
in crash dumps of the environment, or in a platform's "show environment" screen. The Terraform
`security` module outputs the exact `NAME_FILE` variables and mount paths
(`core_api_secret_files`).

## 3. The token signing key

| `TALEEM_SIGNER_BACKEND` | Where the private key is | Use |
| --- | --- | --- |
| `env` (default) | an Ed25519 seed in process memory | development, CI, synthetic pilot |
| `aws-kms` | an AWS KMS asymmetric key; never exported | production, if FD-02/FD-14 choose AWS |
| `gcp-kms` | a Google Cloud KMS key version; never exported | production, if FD-02/FD-14 choose Google Cloud |
| `kms` | anywhere, through an injected remote signer | tests and future adapters only |

Settings for the KMS backends:

| Setting | Value |
| --- | --- |
| `TALEEM_KMS_TOKEN_KEY_REF` | AWS: the key **ARN** (not an alias). Cloud KMS: the full `projects/…/cryptoKeyVersions/N` name |
| `TALEEM_KMS_TOKEN_PUBLIC_KEY` | optional pin: the raw public key as hex; boot fails if the KMS returns another key |
| `TALEEM_JWT_SIGNING_KID` | optional; when left at the development default the kid is the key's RFC 7638 thumbprint |
| `TALEEM_KMS_TOKEN_PREVIOUS_KEY_REFS` | `[kid=]ref,…` of previous keys kept in the JWKS during rotation |
| `TALEEM_KMS_REGION` | AWS only; must satisfy FD-02 residency |

Algorithms: the verifier accepts `ES256` (P-256) and `EdDSA` (Ed25519), each only with a key of its
own type. P-256 is available in every KMS; Ed25519 availability depends on the provider, region and
protection level and must be confirmed when FD-14 is decided. The JWKS at `/.well-known/jwks.json`
publishes the active key and every rotation-overlap key; the procedure is
[Monitoring runbook §10](../../MONITORING_RUNBOOK.md).

Each signature the KMS returns is verified locally against the public key read at boot before a
token is issued, so a re-pointed alias, a disabled version or a misrouted request fails closed and
is counted (`taleem_signer_errors_total`, alert `TaleemTokenSigningFailing`).

KMS credentials are never Taleem settings. The SDK uses the workload's own identity.

## 4. Per-provider recipes

The SDKs are optional extras: install `taleem-core[aws-kms]` (boto3) or `taleem-core[gcp-kms]`
(google-cloud-kms) in the image for the chosen host. Without the extra, a KMS backend refuses to
start with a message naming it.

### 4.1 AWS (ECS, EKS or EC2)

- **Key:** customer-managed KMS key, key spec `ECC_NIST_P256` (or `ECC_NIST_EDWARDS25519` if
  confirmed available in the FD-02 region), key usage `SIGN_VERIFY`, one key per purpose and per
  environment.
- **Permission:** the Core API task/pod/instance role gets `kms:Sign` and `kms:GetPublicKey` on that
  key ARN only. Key administrators get no `kms:Sign`. CloudTrail records every `Sign` call.
- **Identity:** ECS task role, EKS IAM Roles for Service Accounts / Pod Identity, or the EC2 instance
  profile. No access keys in environment variables.
- **Secrets:** AWS Secrets Manager. ECS: the task definition `secrets` field injects an environment
  variable (acceptable) or, preferably, a sidecar or init container writes the files to a shared
  in-memory volume referenced by `NAME_FILE`. EKS: the Secrets Store CSI driver mounts each secret
  as a file.
- **Config:** `TALEEM_SIGNER_BACKEND=aws-kms`, `TALEEM_KMS_TOKEN_KEY_REF=<key ARN>`,
  `TALEEM_KMS_REGION=<FD-02 region>`.

### 4.2 Google Cloud (Cloud Run or GKE)

- **Key:** Cloud KMS key with purpose `ASYMMETRIC_SIGN`, algorithm `EC_SIGN_P256_SHA256` (or
  `EC_SIGN_ED25519` if confirmed available at the chosen protection level), in a key ring located
  in the FD-02 region.
- **Permission:** the Core API service account gets `roles/cloudkms.signerVerifier` on that key
  only (it carries `useToSign` and `viewPublicKey`). Cloud Audit Logs record data-access events
  once enabled for Cloud KMS.
- **Identity:** the Cloud Run service account, or GKE Workload Identity. No key files.
- **Secrets:** Secret Manager. Cloud Run: mount each secret as a volume file and set `NAME_FILE`.
  GKE: the Secret Manager CSI driver.
- **Config:** `TALEEM_SIGNER_BACKEND=gcp-kms`,
  `TALEEM_KMS_TOKEN_KEY_REF=projects/<p>/locations/<l>/keyRings/<r>/cryptoKeys/<k>/cryptoKeyVersions/<n>`.

### 4.3 A platform-as-a-service host (other)

Hosts such as Render, Railway, Koyeb or Vercel (all referenced elsewhere in this repository for
demos) offer environment variables and, on some plans, secret files; none offers a KMS of its own
that this code supports. Options, in order of preference:

1. Use AWS KMS or Cloud KMS from the PaaS through **workload identity federation** (an OIDC token
   the platform issues, exchanged for short-lived cloud credentials). Confirm the platform issues
   such tokens before choosing it.
2. If federation is unavailable, a cloud credential would itself become a long-lived secret on the
   PaaS; that only moves the exposure FD-14 is meant to remove and needs an explicit FD-14 decision.

Secrets on a PaaS: use its secret-file feature with `NAME_FILE` where it exists, otherwise its
encrypted environment variables, and record the residual risk.

## 5. Not covered yet

- **Offline-package signing** still uses an Ed25519 seed (`TALEEM_OFFLINE_SIGNING_SEED`), injected
  as a secret file. Moving it to a KMS needs Ed25519 in the chosen KMS (devices verify Ed25519
  only) and a change in the offline module, which this work did not touch.
- **Envelope encryption and crypto-shred** for per-subject data keys (FD-14 brief) are not built.
- **Enforcing a KMS backend in production in the application** is deliberately not done yet:
  production today has no KMS. The Terraform `security` module already refuses an `env` backend
  for `environment = "production"` at plan time. Once FD-14 is decided, make the application refuse
  it too (one check in `_assert_production_safe`).
