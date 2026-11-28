variable "name_prefix" {
  description = "Prefix used for application IAM resources."
  type        = string
}

variable "cluster_name" {
  description = "Name of the target EKS cluster."
  type        = string
}

variable "cluster_arn" {
  description = "ARN of the target EKS cluster."
  type        = string
}

variable "namespace" {
  description = "Application Kubernetes namespace."
  type        = string
}

variable "service_account_name" {
  description = "Application Kubernetes ServiceAccount."
  type        = string
}

variable "secret_name" {
  description = "Secrets Manager secret assigned to the application."
  type        = string
}
