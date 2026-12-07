variable "cluster_admin_trusted_principal_arn" {
  description = "IAM user or role permitted to assume the EKS administrator role."
  type        = string
  sensitive   = true

  validation {
    condition = can(
      regex(
        "^arn:[^:]+:iam::[0-9]{12}:(user|role)/.+$",
        var.cluster_admin_trusted_principal_arn,
      )
    )

    error_message = "The cluster administrator principal must be an IAM user or IAM role ARN."
  }
}

variable "cluster_endpoint_public_access_cidrs" {
  description = "Approved IPv4 /32 networks for the public Kubernetes API endpoint."
  type        = list(string)
  sensitive   = true

  validation {
    condition = (
      length(var.cluster_endpoint_public_access_cidrs) > 0
      && alltrue([
        for cidr in var.cluster_endpoint_public_access_cidrs :
        can(cidrhost(cidr, 0))
        && can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}/32$", cidr))
      ])
    )

    error_message = "Each public endpoint entry must be a valid IPv4 /32 network."
  }
}

variable "kubernetes_service_ipv4_cidr" {
  description = "Non-overlapping CIDR assigned to Kubernetes ClusterIP Services."
  type        = string
  default     = "172.20.0.0/16"
}

variable "control_plane_log_retention_days" {
  description = "CloudWatch retention for EKS control-plane logs."
  type        = number
  default     = 3
}
