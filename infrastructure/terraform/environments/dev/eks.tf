module "eks_iam" {
  source = "../../modules/eks-iam"

  name_prefix  = local.name_prefix
  aws_region   = var.aws_region
  cluster_name = "${local.name_prefix}-eks"

  administrator_trusted_principal_arn = (
    var.cluster_admin_trusted_principal_arn
  )
}

module "eks_control_plane" {
  source = "../../modules/eks-control-plane"

  cluster_name         = "${local.name_prefix}-eks"
  kubernetes_version   = local.kubernetes_version
  cluster_support_type = local.cluster_support_type

  cluster_role_arn = module.eks_iam.cluster_role_arn

  private_subnet_ids = (
    module.network.private_eks_subnet_ids
  )

  public_access_cidrs = (
    var.cluster_endpoint_public_access_cidrs
  )

  service_ipv4_cidr = (
    var.kubernetes_service_ipv4_cidr
  )

  administrator_role_arn = (
    module.eks_iam.administrator_role_arn
  )

  control_plane_log_retention_days = (
    var.control_plane_log_retention_days
  )

  depends_on = [
    module.eks_iam,
  ]
}
