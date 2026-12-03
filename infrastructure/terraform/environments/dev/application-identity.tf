module "application_pod_identity" {
  source = "../../modules/application-pod-identity"

  name_prefix = local.name_prefix

  cluster_name = module.eks_control_plane.cluster_name
  cluster_arn  = module.eks_control_plane.cluster_arn

  namespace            = "meeps-dev"
  service_account_name = "users-posts-sa"

  secret_name = "meeps/eks-helm/${var.environment}/database"

  depends_on = [
    module.eks_compute,
  ]
}

output "application_identity" {
  description = "Application workload identity and secret metadata."

  value = {
    role_arn       = module.application_pod_identity.role_arn
    role_name      = module.application_pod_identity.role_name
    policy_arn     = module.application_pod_identity.policy_arn
    secret_arn     = module.application_pod_identity.secret_arn
    secret_name    = module.application_pod_identity.secret_name
    association_id = module.application_pod_identity.association_id
  }
}
