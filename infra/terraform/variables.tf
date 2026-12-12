# Provider-agnostic inputs. Provider + region bound once FOUNDER_DECISIONS FD-02 resolves.

variable "environment" {
  description = "Deployment environment (staging|production)."
  type        = string
  default     = "staging"
}

variable "region" {
  description = "Cloud region. MUST satisfy the data-residency decision (FD-02/FD-03)."
  type        = string
  default     = "" # intentionally empty until FD-02
}

variable "core_api_replicas" {
  description = "Baseline Core API replica count (see 54-capacity-and-scale-model §3)."
  type        = number
  default     = 3
}

variable "postgres_shard_count" {
  description = "Number of Postgres shards for high-volume contexts (54 §4)."
  type        = number
  default     = 8
}

# ---- security contract (modules/security): KMS signing key + secret mounts (FD-14, FD-02) ----

variable "hosting_provider" {
  description = "aws, gcp, or other once FD-02 is decided; empty until then."
  type        = string
  default     = ""
}

variable "signer_backend" {
  description = "TALEEM_SIGNER_BACKEND: env (staging/synthetic only), aws-kms or gcp-kms."
  type        = string
  default     = "env"
}

variable "token_signing_key_ref" {
  description = "AWS KMS key ARN or Cloud KMS CryptoKeyVersion name of the token signing key."
  type        = string
  default     = ""
}

variable "token_signing_kid" {
  description = "JWKS kid for the signing key; empty uses the key's RFC 7638 thumbprint."
  type        = string
  default     = ""
}

variable "token_previous_key_refs" {
  description = "Previous signing keys kept in the JWKS during a rotation overlap (\"[kid=]key_ref\")."
  type        = list(string)
  default     = []
}

variable "token_public_key_pin_hex" {
  description = "Optional hex pin of the signing key's public key."
  type        = string
  default     = ""
}

variable "ai_provider_enabled" {
  description = "Mount the AI provider key (only after FD-03 approval)."
  type        = bool
  default     = false
}
