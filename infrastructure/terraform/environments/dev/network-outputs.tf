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
  description = "Security controls detected on the existing ECR repository."

  value = {
    repository_name = data.aws_ecr_repository.application.name
    tag_mutability  = data.aws_ecr_repository.application.image_tag_mutability

    encryption_type = (
      data.aws_ecr_repository.application
      .encryption_configuration[0]
      .encryption_type
    )

    scan_on_push = (
      data.aws_ecr_repository.application
      .image_scanning_configuration[0]
      .scan_on_push
    )
  }
}

output "ecr_repository_url" {
  description = "Existing ECR repository URL used for image delivery."
  value       = data.aws_ecr_repository.application.repository_url
  sensitive   = true
}
