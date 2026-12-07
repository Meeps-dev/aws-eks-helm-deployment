variable "aws_region" {
  description = "AWS Region used for the EKS and Helm development environment."
  type        = string
  default     = "eu-north-1"
}

variable "expected_aws_account_id" {
  description = "AWS account guard; defaults to the active Stockholm destination account."
  type        = string
  default     = "753833838884"
  nullable    = true

  validation {
    condition = (
      var.expected_aws_account_id == null
      ? true
      : can(regex("^[0-9]{12}$", var.expected_aws_account_id))
    )

    error_message = "The expected AWS account ID must be null or exactly 12 digits."
  }
}

variable "project" {
  description = "Professional project identifier."
  type        = string
  default     = "meeps-eks-helm"
}

variable "workstream" {
  description = "Technical workstream identifier."
  type        = string
  default     = "eks-helm"
}

variable "platform" {
  description = "Primary compute platform."
  type        = string
  default     = "eks"
}

variable "workload" {
  description = "Application workload identifier."
  type        = string
  default     = "users-posts-api"
}

variable "environment" {
  description = "Deployment environment."
  type        = string
  default     = "dev"

  validation {
    condition = contains(
      ["dev", "staging", "prod"],
      var.environment,
    )

    error_message = "Environment must be dev, staging, or prod."
  }
}

variable "owner" {
  description = "Resource owner."
  type        = string
  default     = "meeps"
}

variable "repository" {
  description = "Source repository."
  type        = string
  default     = "aws-eks-helm-deployment"
}

variable "additional_tags" {
  description = "Optional tags merged with the mandatory tag set."
  type        = map(string)
  default     = {}
}
