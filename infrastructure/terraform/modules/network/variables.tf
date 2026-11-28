variable "name_prefix" {
  description = "Prefix used for network resource names."
  type        = string
}

variable "vpc_cidr" {
  description = "IPv4 CIDR assigned to the VPC."
  type        = string
}

variable "availability_zones" {
  description = "Two Availability Zones used by the network."
  type        = list(string)

  validation {
    condition = (
      length(var.availability_zones) == 2
      && length(distinct(var.availability_zones)) == 2
    )

    error_message = "Exactly two unique Availability Zones are required."
  }
}

variable "public_subnet_cidrs" {
  description = "CIDRs for public ALB subnets."
  type        = list(string)

  validation {
    condition     = length(var.public_subnet_cidrs) == 2
    error_message = "Exactly two public subnet CIDRs are required."
  }
}

variable "private_eks_subnet_cidrs" {
  description = "CIDRs for private EKS node and Pod subnets."
  type        = list(string)

  validation {
    condition     = length(var.private_eks_subnet_cidrs) == 2
    error_message = "Exactly two private EKS subnet CIDRs are required."
  }
}

variable "private_rds_subnet_cidrs" {
  description = "CIDRs for isolated private RDS subnets."
  type        = list(string)

  validation {
    condition     = length(var.private_rds_subnet_cidrs) == 2
    error_message = "Exactly two private RDS subnet CIDRs are required."
  }
}
