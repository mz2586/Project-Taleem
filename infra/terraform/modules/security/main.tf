locals {
  is_production = var.environment == "production"
  uses_kms      = contains(["aws-kms", "gcp-kms"], var.signer_backend)

  # The KMS backend that matches each hosting choice. "other" may use either (workload identity
  # federation into a cloud KMS); "" means FD-02 is undecided.
  expected_backend = {
    aws   = "aws-kms"
    gcp   = "gcp-kms"
    other = var.signer_backend
    ""    = var.signer_backend
  }[var.hosting_provider]

  # Secret settings the Core API reads from NAME_FILE (platform/config.py SECRET_SETTINGS). The
  # JWT seed exists only on the env backend; the AI key only once FD-03 is approved.
  secret_settings = concat(
    ["TALEEM_DATABASE_URL", "TALEEM_OFFLINE_SIGNING_SEED"],
    local.uses_kms ? [] : ["TALEEM_JWT_SIGNING_SEED"],
    var.ai_provider_enabled ? ["TALEEM_AI_ANTHROPIC_API_KEY"] : [],
  )

  secret_files = {
    for name in local.secret_settings :
    "${name}_FILE" => "${var.secret_mount_dir}/${lower(replace(trimprefix(name, "TALEEM_"), "_", "-"))}"
  }

  # Non-secret configuration. Credentials for the KMS are never settings: the workload's identity
  # (instance/task role, attached service account, workload identity federation) is used.
  core_api_environment = merge(
    {
      TALEEM_ENV            = var.environment
      TALEEM_SIGNER_BACKEND = var.signer_backend
    },
    local.uses_kms ? {
      TALEEM_KMS_TOKEN_KEY_REF           = var.token_signing_key_ref
      TALEEM_KMS_TOKEN_PREVIOUS_KEY_REFS = join(",", var.token_previous_key_refs)
    } : {},
    var.signer_backend == "aws-kms" && var.kms_region != "" ? { TALEEM_KMS_REGION = var.kms_region } : {},
    var.token_signing_kid != "" ? { TALEEM_JWT_SIGNING_KID = var.token_signing_kid } : {},
    var.token_public_key_pin_hex != "" ? { TALEEM_KMS_TOKEN_PUBLIC_KEY = lower(var.token_public_key_pin_hex) } : {},
  )

  # What the KMS key must be, per provider, for whoever writes the provider-specific module body.
  kms_key_requirements = {
    aws = {
      key_spec    = "ECC_NIST_P256 (ES256) or ECC_NIST_EDWARDS25519 (EdDSA), if available in the region"
      key_usage   = "SIGN_VERIFY"
      permissions = ["kms:Sign", "kms:GetPublicKey"]
      grantee     = "the Core API workload role only; administrators get no kms:Sign"
    }
    gcp = {
      key_spec    = "EC_SIGN_P256_SHA256 (ES256) or EC_SIGN_ED25519 (EdDSA), if available at the protection level"
      key_usage   = "ASYMMETRIC_SIGN"
      permissions = ["cloudkms.cryptoKeyVersions.useToSign", "cloudkms.cryptoKeyVersions.viewPublicKey"]
      grantee     = "the Core API service account only (roles/cloudkms.signerVerifier on the key)"
    }
  }
}
