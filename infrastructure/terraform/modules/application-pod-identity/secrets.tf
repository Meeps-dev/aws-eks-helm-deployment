resource "aws_secretsmanager_secret" "database" {
  name        = var.secret_name
  description = "Database connection credentials for the Meeps FastAPI application."

  recovery_window_in_days = 7

  tags = {
    Name    = var.secret_name
    purpose = "application-database-credentials"
  }
}
