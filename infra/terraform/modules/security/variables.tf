# Provider-neutral security contract for one Core API environment.
#
# No provider block and no resources: the cloud is the open FD-02 decision and the key store the
# open FD-14 decision. This module turns the chosen host's identifiers into the exact Core API
# configuration (non-secret environment + secret file mounts) and refuses, at plan time, a
# production configuration that would hold the token signing key in an environment variable.

variable "environment" {
  description = "Deployment environment (staging|production)."
  type        = string

  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment must be staging or production."
  }
}

variable "hosting_provider" {
  description = "Where the Core API runs, once FD-02 is decided: aws, gcp, or other (a PaaS reaching a cloud KMS through workload identity federation). Empty until then."
  type        = string
  default     = ""

  validation {
    condition     = contains(["", "aws", "gcp", "other"], var.hosting_provider)
    error_message = "hosting_provider must be one of: \"\", aws, gcp, other."
  }
}

variable "signer_backend" {
  description = "TALEEM_SIGNER_BACKEND: env (in-memory seed; development and the synthetic pilot only), aws-kms or gcp-kms. Production requires a KMS backend."
  type        = string
  default     = "env"

  validation {
    condition     = contains(["env", "aws-kms", "gcp-kms"], var.signer_backend)
    error_message = "signer_backend must be env, aws-kms or gcp-kms."
  }
}

variable "token_signing_key_ref" {
  description = "The token signing key: an AWS KMS key ARN (not an alias) or a Cloud KMS CryptoKeyVersion resource name."
  type        = string
  default     = ""
}

variable "token_signing_kid" {
  description = "JWKS kid for the signing key. Empty publishes the key under its RFC 7638 thumbprint."
  type        = string
  default     = ""
}

variable "token_previous_key_refs" {
  description = "Previous signing keys kept in the JWKS during a rotation overlap, as \"[kid=]key_ref\" strings. Remove each once its last token has expired."
  type        = list(string)
  default     = []
}

variable "token_public_key_pin_hex" {
  description = "Optional pin: the signing key's raw public key as hex (65-byte P-256 point or 32-byte Ed25519). Boot fails if the KMS returns a different key."
  type        = string
  default     = ""

  validation {
    condition     = var.token_public_key_pin_hex == "" || can(regex("^([0-9a-f]{64}|04[0-9a-f]{128})$", lower(var.token_public_key_pin_hex)))
    error_message = "token_public_key_pin_hex must be a 32-byte Ed25519 key or a 65-byte uncompressed P-256 point, as hex."
  }
}

variable "kms_region" {
  description = "AWS region of the KMS key (TALEEM_KMS_REGION). Must satisfy the FD-02 residency decision. Not used for Cloud KMS (the key name carries the location)."
  type        = string
  default     = ""
}

variable "secret_mount_dir" {
  description = "Directory where the platform secret store mounts secret files into the Core API container."
  type        = string
  default     = "/run/secrets/taleem"
}

variable "ai_provider_enabled" {
  description = "Mount the AI provider API key (only once FD-03 is approved)."
  type        = bool
  default     = false
}
