terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

resource "aws_db_subnet_group" "this" {
  name        = "${var.name_prefix}-db-subnets"
  description = "Isolated PostgreSQL database subnets."
  subnet_ids  = var.private_subnet_ids

  tags = {
    Name    = "${var.name_prefix}-db-subnets"
    purpose = "private-database-network"
  }
}

resource "aws_security_group" "this" {
  name        = "${var.name_prefix}-rds-sg"
  description = "Restrict PostgreSQL access to the EKS workload boundary."
  vpc_id      = var.vpc_id

  tags = {
    Name    = "${var.name_prefix}-rds-sg"
    purpose = "private-database-security"
  }
}

resource "aws_vpc_security_group_ingress_rule" "postgres" {
  security_group_id = aws_security_group.this.id

  description = "PostgreSQL from approved EKS security group."

  referenced_security_group_id = var.workload_security_group_id

  ip_protocol = "tcp"
  from_port   = 5432
  to_port     = 5432
}

resource "aws_db_instance" "this" {
  identifier = "${var.name_prefix}-postgres"

  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = var.instance_class

  engine_lifecycle_support = "open-source-rds-extended-support-disabled"

  db_name  = var.database_name
  username = var.master_username

  manage_master_user_password = true

  port = 5432

  allocated_storage = 20
  storage_type      = "gp3"
  storage_encrypted = true

  db_subnet_group_name = aws_db_subnet_group.this.name

  vpc_security_group_ids = [
    aws_security_group.this.id
  ]

  publicly_accessible = false
  multi_az            = false

  parameter_group_name = "default.postgres15"

  backup_retention_period = 1
  copy_tags_to_snapshot   = true

  auto_minor_version_upgrade  = true
  allow_major_version_upgrade = false

  performance_insights_enabled = false
  monitoring_interval          = 0

  # Temporary development environment only.
  deletion_protection      = false
  skip_final_snapshot      = true
  delete_automated_backups = true

  tags = {
    Name    = "${var.name_prefix}-postgres"
    purpose = "application-database"
  }
}
