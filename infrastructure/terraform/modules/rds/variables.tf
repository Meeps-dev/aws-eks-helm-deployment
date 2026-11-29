variable "name_prefix" {
  description = "Environment-specific resource naming prefix."
  type        = string
}

variable "vpc_id" {
  description = "VPC containing the private database subnets."
  type        = string
}

variable "private_subnet_ids" {
  description = "Isolated database subnet identifiers."
  type        = list(string)

  validation {
    condition     = length(distinct(var.private_subnet_ids)) >= 2
    error_message = "At least two database subnets are required."
  }
}

variable "workload_security_group_id" {
  description = "Approved EKS workload security boundary."
  type        = string
}

variable "engine_version" {
  description = "Explicitly selected PostgreSQL 15 version."
  type        = string
}

variable "instance_class" {
  description = "RDS database instance class."
  type        = string
  default     = "db.t4g.micro"
}

variable "database_name" {
  description = "Initial application database."
  type        = string
  default     = "users_posts"
}

variable "master_username" {
  description = "Database administrator username."
  type        = string
  default     = "meeps_admin"
}
