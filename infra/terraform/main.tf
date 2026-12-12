# Terraform settings only. Provider + module bodies are added when FD-02 (cloud/residency) resolves.
# This file is intentionally provisioning-free so `terraform validate` on the skeleton stays honest.

terraform {
  required_version = ">= 1.6.0"
  # backend "..." {}          # remote state — region-bound, added with FD-02
  # required_providers {}     # provider pinned with FD-02
}

# Module layout (bodies pending FD-02):
#   module "network"  { source = "./modules/network"  ... }   # VPC, subnets, default-deny SGs (36 §3)
#   module "data"     { source = "./modules/data"     ... }   # sharded Postgres, Redis tiers, broker (54)
#   module "compute"  { source = "./modules/compute"  ... }   # K8s node pools (35 §4)

locals {
  # Guardrail: fail fast if a region is used before the residency decision is made.
  residency_decided = var.region != ""
}

# Provider-neutral security contract (FD-14): the Core API's signer backend, KMS key references
# and secret mounts, with the production release conditions checked at plan time. It creates no
# resources; the provider-specific KMS key, IAM binding and secret store are written once FD-02
# names the host, from the `kms_key_requirements` output.
module "security" {
  source = "./modules/security"

  environment              = var.environment
  hosting_provider         = var.hosting_provider
  signer_backend           = var.signer_backend
  token_signing_key_ref    = var.token_signing_key_ref
  token_signing_kid        = var.token_signing_kid
  token_previous_key_refs  = var.token_previous_key_refs
  token_public_key_pin_hex = var.token_public_key_pin_hex
  kms_region               = var.region
  ai_provider_enabled      = var.ai_provider_enabled
}
