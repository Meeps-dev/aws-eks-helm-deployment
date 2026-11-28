variable "vpc_cidr" {
  description = "IPv4 CIDR assigned to the EKS VPC."
  type        = string
  default     = "10.60.0.0/16"
}

variable "availability_zones" {
  description = "Availability Zones used by the development network."
  type        = list(string)

  default = [
    "eu-west-2a",
    "eu-west-2b",
  ]

  validation {
    condition = (
      length(var.availability_zones) == 2
      && length(distinct(var.availability_zones)) == 2
    )

    error_message = "Exactly two unique Availability Zones are required."
  }
}

variable "public_subnet_cidrs" {
  description = "CIDRs for the public ALB subnets."
  type        = list(string)

  default = [
    "10.60.0.0/24",
    "10.60.1.0/24",
  ]
}

variable "private_eks_subnet_cidrs" {
  description = "CIDRs for private EKS nodes and Pods."
  type        = list(string)

  default = [
    "10.60.16.0/20",
    "10.60.32.0/20",
  ]
}

variable "private_rds_subnet_cidrs" {
  description = "CIDRs for isolated private RDS subnets."
  type        = list(string)

  default = [
    "10.60.48.0/24",
    "10.60.49.0/24",
  ]
}

variable "ecr_repository_name" {
  description = "Existing ECR repository used by the application."
  type        = string
  default     = "meeps-users-posts-api"
}
