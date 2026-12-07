output "database" {
  description = "Database connection and infrastructure metadata."

  value = {
    identifier               = aws_db_instance.this.identifier
    address                  = aws_db_instance.this.address
    port                     = aws_db_instance.this.port
    database_name            = aws_db_instance.this.db_name
    engine_version           = aws_db_instance.this.engine_version
    security_group_id        = aws_security_group.this.id
    subnet_group_name        = aws_db_subnet_group.this.name
    source_security_group_id = var.workload_security_group_id
    publicly_accessible      = aws_db_instance.this.publicly_accessible
    storage_encrypted        = aws_db_instance.this.storage_encrypted
  }
}

output "master_secret_arn" {
  description = "ARN of the RDS-managed administrator secret."
  value       = aws_db_instance.this.master_user_secret[0].secret_arn
  sensitive   = true
}
