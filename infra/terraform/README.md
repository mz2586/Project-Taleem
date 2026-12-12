# Infrastructure as Code (Terraform) — provider-neutral skeleton

**Status: no provider, no resources.** The concrete cloud provider and region are an open **founder
decision** ([FOUNDER_DECISIONS.md](../../FOUNDER_DECISIONS.md) FD-02, coupled to data residency and to
signing-key storage FD-14). No provider block is committed until that decision lands, so this
configuration provisions nothing.

What is here (governance-safe):

- `variables.tf` — the inputs every environment needs (region, environment name, sizing, and the
  security contract below), so the moment FD-02 resolves only the provider block and module bodies
  are filled in.
- `main.tf` — the `terraform` settings block, the module layout stubs (network, data, compute), and
  the `security` module.
- `modules/security` — a **provider-neutral security contract** for the Core API. From the chosen
  host's identifiers it produces the non-secret Core API environment (`TALEEM_SIGNER_BACKEND`,
  `TALEEM_KMS_TOKEN_KEY_REF`, rotation keys, region) and the secret-file mounts (`NAME_FILE` paths),
  and it **refuses at plan time** a production configuration that signs tokens with an in-memory
  seed, a KMS backend that does not match the host, an AWS alias instead of a key ARN, or a Cloud KMS
  reference that is not a single key version. It also outputs the KMS key type and least-privilege
  permissions each provider needs (`kms_key_requirements`).
- `outputs.tf` — the outputs downstream tooling consumes.

The application-side behaviour these outputs configure is in
[docs/03-security-privacy/SECRETS_AND_SIGNING_KEYS.md](../../docs/03-security-privacy/SECRETS_AND_SIGNING_KEYS.md).

When FD-02 and FD-14 land: add the provider block, the remote state backend (region-bound), and the
module bodies per [36 Infrastructure](../../docs/02-architecture/36-infrastructure-architecture.md)
and [54 Capacity](../../docs/02-architecture/54-capacity-and-scale-model.md) — including the KMS key,
its IAM binding to the Core API workload identity, and the secret store — and feed their identifiers
into `module "security"`. Everything is Terraform-managed; no click-ops (04-NFR MNT-04).

Checks: `make infra-check` runs `terraform fmt -check`, `terraform init -backend=false` and
`terraform validate`, then the alert-rule checks.
