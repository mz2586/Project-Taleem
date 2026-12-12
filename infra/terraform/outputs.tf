output "residency_decided" {
  description = "True once a residency-compliant region is set (FD-02)."
  value       = local.residency_decided
}

output "environment" {
  value = var.environment
}

output "core_api_environment" {
  description = "Non-secret Core API environment for this environment (from modules/security)."
  value       = module.security.core_api_environment
}

output "core_api_secret_files" {
  description = "NAME_FILE variables and the paths the platform secret store must mount."
  value       = module.security.secret_files
}

output "kms_key_requirements" {
  description = "Signing key type and least-privilege permissions, per provider."
  value       = module.security.kms_key_requirements
}
