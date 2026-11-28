variable "node_instance_types" {
  description = "EC2 instance types used by the development managed node group."
  type        = list(string)

  default = [
    "t3.small",
  ]
}

variable "node_ami_type" {
  description = "EKS-optimized AMI family used by managed nodes."
  type        = string
  default     = "AL2023_x86_64_STANDARD"
}

variable "node_capacity_type" {
  description = "Capacity model used by the managed node group."
  type        = string
  default     = "ON_DEMAND"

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
  default     = 2
}

variable "node_min_size" {
  description = "Minimum number of managed nodes."
  type        = number
  default     = 1
}

variable "node_max_size" {
  description = "Maximum number of managed nodes."
  type        = number
  default     = 3
}

variable "node_root_volume_size" {
  description = "Encrypted root volume size in GiB."
  type        = number
  default     = 30
}

variable "node_labels" {
  description = "Kubernetes labels applied to managed nodes."
  type        = map(string)

  default = {
    environment = "dev"
    workload    = "general"
    capacity    = "on-demand"
  }
}
