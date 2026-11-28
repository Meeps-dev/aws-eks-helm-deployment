output "eks_compute" {
  description = "EKS managed-compute and add-on identifiers."

  value = {
    node_group_name    = module.eks_compute.node_group_name
    node_group_arn     = module.eks_compute.node_group_arn
    node_group_status  = module.eks_compute.node_group_status
    launch_template_id = module.eks_compute.launch_template_id
    oidc_provider_arn  = module.eks_compute.oidc_provider_arn
    vpc_cni_role_name  = module.eks_compute.vpc_cni_role_name
    managed_addon_versions = (
      module.eks_compute.managed_addon_versions
    )
  }
}
