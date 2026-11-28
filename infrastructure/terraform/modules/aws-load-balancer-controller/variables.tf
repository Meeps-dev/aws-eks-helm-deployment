variable "name_prefix" {
  description = "Prefix used for controller IAM resources."
  type        = string
}

variable "oidc_provider_arn" {
  description = "ARN of the existing EKS IAM OIDC provider."
  type        = string
}

variable "oidc_issuer_url" {
  description = "OIDC issuer URL of the target EKS cluster."
  type        = string

  validation {
    condition     = startswith(var.oidc_issuer_url, "https://")
    error_message = "The OIDC issuer must start with https://."
  }
}

variable "namespace" {
  description = "Namespace containing the controller ServiceAccount."
  type        = string
  default     = "kube-system"
}

variable "service_account_name" {
  description = "Kubernetes ServiceAccount used by the controller."
  type        = string
  default     = "aws-load-balancer-controller"
}
