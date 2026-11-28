output "name_prefix" {
  description = "Common naming prefix for environment-specific resources."
  value       = local.name_prefix
}

output "common_tags" {
  description = "Mandatory AWS tags."
  value       = local.common_tags
}
