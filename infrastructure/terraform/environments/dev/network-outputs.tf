output "network" {
  description = "Network identifiers required by EKS and RDS."

  value = {
    vpc_id                  = module.network.vpc_id
    vpc_cidr                = module.network.vpc_cidr
    public_subnet_ids       = module.network.public_subnet_ids
    private_eks_subnet_ids  = module.network.private_eks_subnet_ids
    private_rds_subnet_ids  = module.network.private_rds_subnet_ids
    nat_gateway_id          = module.network.nat_gateway_id
    public_route_table_id   = module.network.public_route_table_id
    private_eks_route_table = module.network.private_eks_route_table_id
    private_rds_route_table = module.network.private_rds_route_table_id
  }
}

output "ecr_controls" {
  description = "Security controls on the selected existing or newly managed ECR repository."

  value = {
    repository_name = local.application_ecr.name
    tag_mutability  = local.application_ecr.image_tag_mutability
    encryption_type = local.application_ecr.encryption_type
    scan_on_push    = local.application_ecr.scan_on_push
  }
}

output "ecr_repository_url" {
  description = "Selected ECR repository URL used for image delivery."
  value       = local.application_ecr.repository_url
  sensitive   = true
}
