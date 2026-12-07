variable "cluster_name" {
  description = "Name of the EKS cluster."
  type        = string
}

variable "kubernetes_version" {
  description = "Pinned EKS Kubernetes version."
  type        = string
}

variable "cluster_support_type" {
  description = "EKS Kubernetes-version support policy."
  type        = string

  validation {
    condition = contains(
      ["STANDARD", "EXTENDED"],
      var.cluster_support_type,
    )

    error_message = "Cluster support type must be STANDARD or EXTENDED."
  }
}

variable "cluster_role_arn" {
  description = "ARN of the EKS control-plane IAM role."
  type        = string
}

variable "private_subnet_ids" {
  description = "Private subnet IDs used for EKS control-plane network interfaces."
  type        = list(string)

  validation {
    condition     = length(var.private_subnet_ids) >= 2
    error_message = "At least two private subnet IDs are required."
  }
}

variable "public_access_cidrs" {
  description = "Approved IPv4 /32 networks permitted to access the public Kubernetes API endpoint."
  type        = list(string)

  validation {
    condition = (
      length(var.public_access_cidrs) > 0
      && alltrue([
        for cidr in var.public_access_cidrs :
        can(cidrhost(cidr, 0))
        && can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}/32$", cidr))
      ])
    )

    error_message = "Each public endpoint CIDR must be a valid IPv4 /32 network."
  }
}

variable "service_ipv4_cidr" {
  description = "IPv4 CIDR used by Kubernetes ClusterIP Services."
  type        = string
}

variable "administrator_role_arn" {
  description = "IAM role receiving cluster-administrator access."
  type        = string
}

variable "control_plane_log_retention_days" {
  description = "CloudWatch retention period for EKS control-plane logs."
  type        = number

  validation {
    condition = contains(
      [1, 3, 5, 7, 14, 30],
      var.control_plane_log_retention_days,
    )

    error_message = "Log retention must be 1, 3, 5, 7, 14, or 30 days."
  }
}
