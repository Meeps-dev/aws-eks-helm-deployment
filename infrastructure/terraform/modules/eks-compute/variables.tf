variable "name_prefix" {
  description = "Prefix used for EKS compute resources."
  type        = string
}

variable "cluster_name" {
  description = "Name of the EKS cluster."
  type        = string
}

variable "kubernetes_version" {
  description = "Pinned Kubernetes version used by the cluster and node group."
  type        = string
}

variable "oidc_issuer_url" {
  description = "OIDC issuer URL exposed by the EKS cluster."
  type        = string

  validation {
    condition     = startswith(var.oidc_issuer_url, "https://")
    error_message = "The EKS OIDC issuer URL must start with https://."
  }
}

variable "node_role_arn" {
  description = "ARN of the IAM role used by managed nodes."
  type        = string
}

variable "private_subnet_ids" {
  description = "Private subnet IDs used by the managed node group."
  type        = list(string)

  validation {
    condition     = length(var.private_subnet_ids) == 2
    error_message = "Exactly two private EKS subnets are required."
  }
}

variable "addon_versions" {
  description = "Pinned EKS-managed add-on versions."

  type = object({
    vpc_cni                = string
    coredns                = string
    kube_proxy             = string
    eks_pod_identity_agent = string
  })
}

variable "node_instance_types" {
  description = "EC2 instance types allowed for the managed node group."
  type        = list(string)

  validation {
    condition     = length(var.node_instance_types) > 0
    error_message = "At least one EC2 instance type is required."
  }
}

variable "node_ami_type" {
  description = "EKS-optimized AMI family used by the managed nodes."
  type        = string
}

variable "node_capacity_type" {
  description = "Capacity model used by the managed node group."
  type        = string

  validation {
    condition = contains(
      ["ON_DEMAND", "SPOT"],
      var.node_capacity_type,
    )

    error_message = "Node capacity type must be ON_DEMAND or SPOT."
  }
}

variable "node_desired_size" {
  description = "Initial desired number of managed nodes."
  type        = number

  validation {
    condition     = var.node_desired_size >= 1
    error_message = "Desired node count must be at least one."
  }
}

variable "node_min_size" {
  description = "Minimum number of managed nodes."
  type        = number

  validation {
    condition     = var.node_min_size >= 1
    error_message = "Minimum node count must be at least one."
  }
}

variable "node_max_size" {
  description = "Maximum number of managed nodes."
  type        = number

  validation {
    condition     = var.node_max_size >= 1
    error_message = "Maximum node count must be at least one."
  }
}

variable "node_root_volume_size" {
  description = "Encrypted root-volume size in GiB."
  type        = number

  validation {
    condition     = var.node_root_volume_size >= 20
    error_message = "Node root volume must be at least 20 GiB."
  }
}

variable "node_labels" {
  description = "Kubernetes labels assigned through the managed-node API."
  type        = map(string)
  default     = {}
}

variable "resource_tags" {
  description = "Tags applied to supporting compute resources."
  type        = map(string)
  default     = {}
}
