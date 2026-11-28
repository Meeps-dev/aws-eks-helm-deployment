module "eks_compute" {
  source = "../../modules/eks-compute"

  name_prefix        = local.name_prefix
  cluster_name       = module.eks_control_plane.cluster_name
  kubernetes_version = local.kubernetes_version

  oidc_issuer_url = (
    module.eks_control_plane.oidc_issuer_url
  )

  node_role_arn = module.eks_iam.node_role_arn

  private_subnet_ids = (
    module.network.private_eks_subnet_ids
  )

  depends_on = [
    module.network,
    module.eks_control_plane,
  ]
  addon_versions = {
    vpc_cni = (
      local.eks_addon_versions.vpc_cni
    )

    coredns = (
      local.eks_addon_versions.coredns
    )

    kube_proxy = (
      local.eks_addon_versions.kube_proxy
    )

    eks_pod_identity_agent = (
      local.eks_addon_versions.eks_pod_identity_agent
    )
  }

  node_instance_types   = var.node_instance_types
  node_ami_type         = var.node_ami_type
  node_capacity_type    = var.node_capacity_type
  node_desired_size     = var.node_desired_size
  node_min_size         = var.node_min_size
  node_max_size         = var.node_max_size
  node_root_volume_size = var.node_root_volume_size
  node_labels           = var.node_labels

  resource_tags = local.common_tags
}
