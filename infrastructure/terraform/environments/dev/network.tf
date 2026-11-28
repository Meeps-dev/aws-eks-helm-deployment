module "network" {
  source = "../../modules/network"

  name_prefix = local.name_prefix

  vpc_cidr                 = var.vpc_cidr
  availability_zones       = var.availability_zones
  public_subnet_cidrs      = var.public_subnet_cidrs
  private_eks_subnet_cidrs = var.private_eks_subnet_cidrs
  private_rds_subnet_cidrs = var.private_rds_subnet_cidrs
}
