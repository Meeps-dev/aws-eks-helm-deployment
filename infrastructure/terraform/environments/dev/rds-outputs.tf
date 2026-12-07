output "rds" {
  description = "Private PostgreSQL infrastructure metadata."
  value       = module.rds.database
}

output "rds_master_secret_arn" {
  description = "RDS-managed administrator secret ARN."
  value       = module.rds.master_secret_arn
  sensitive   = true
}
