output "eks_cluster" {
  description = "EKS control-plane identifiers."

  value = {
    name                      = module.eks_control_plane.cluster_name
    arn                       = module.eks_control_plane.cluster_arn
    cluster_security_group_id = module.eks_control_plane.cluster_security_group_id
    oidc_issuer_url           = module.eks_control_plane.oidc_issuer_url
    log_group_name            = module.eks_control_plane.control_plane_log_group_name
  }
}

output "eks_iam" {
  description = "IAM roles used by the EKS environment."

  value = {
    cluster_role_name       = module.eks_iam.cluster_role_name
    node_role_name          = module.eks_iam.node_role_name
    administrator_role_name = module.eks_iam.administrator_role_name
    node_managed_policies   = module.eks_iam.node_managed_policy_arns
  }
}

output "eks_cluster_endpoint" {
  description = "Kubernetes API endpoint."
  value       = module.eks_control_plane.cluster_endpoint
  sensitive   = true
}

output "eks_cluster_certificate_authority_data" {
  description = "Base64-encoded Kubernetes certificate authority data."
  value       = module.eks_control_plane.cluster_certificate_authority_data
  sensitive   = true
}
