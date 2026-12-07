variable "name_prefix" {
  description = "Prefix used for EKS IAM resources."
  type        = string
}

variable "aws_region" {
  description = "AWS Region containing the EKS cluster."
  type        = string
}

variable "cluster_name" {
  description = "Name of the EKS cluster."
  type        = string
}

variable "administrator_trusted_principal_arn" {
  description = "IAM user or role permitted to assume the cluster administrator role."
  type        = string

  validation {
    condition = can(
      regex(
        "^arn:[^:]+:iam::[0-9]{12}:(user|role)/.+$",
        var.administrator_trusted_principal_arn,
      )
    )

    error_message = "The administrator principal must be an IAM user or IAM role ARN."
  }
}
