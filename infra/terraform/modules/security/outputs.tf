output "core_api_environment" {
  description = "Non-secret Core API environment variables for this environment."
  value       = local.core_api_environment

  # Release condition (master scope Phase G/H): no signing key in an environment variable in
  # production. Enforced here at plan time, and by the application at boot.
  precondition {
    condition     = !local.is_production || local.uses_kms
    error_message = "Production must sign tokens with a KMS-held key (signer_backend aws-kms or gcp-kms); the env seed backend is for development and the synthetic pilot only (FD-14)."
  }

  precondition {
    condition     = !local.uses_kms || var.token_signing_key_ref != ""
    error_message = "A KMS signer backend needs token_signing_key_ref."
  }

  precondition {
    condition     = var.signer_backend == local.expected_backend
    error_message = "signer_backend does not match hosting_provider (aws uses aws-kms, gcp uses gcp-kms)."
  }

  precondition {
    condition     = var.signer_backend != "gcp-kms" || can(regex("^projects/[^/]+/locations/[^/]+/keyRings/[^/]+/cryptoKeys/[^/]+/cryptoKeyVersions/[^/]+$", var.token_signing_key_ref))
    error_message = "For gcp-kms, token_signing_key_ref must be a full CryptoKeyVersion resource name."
  }

  precondition {
    condition     = var.signer_backend != "aws-kms" || can(regex("^arn:aws[a-z-]*:kms:[^:]+:[0-9]+:key/", var.token_signing_key_ref))
    error_message = "For aws-kms, token_signing_key_ref must be a key ARN (arn:...:kms:<region>:<account>:key/<id>), not an alias."
  }
}

output "secret_files" {
  description = "NAME_FILE environment variables -> paths where the platform secret store must mount each secret."
  value       = local.secret_files
}

output "kms_key_requirements" {
  description = "Key type and least-privilege permissions the signing key needs, per provider."
  value       = local.kms_key_requirements
}
