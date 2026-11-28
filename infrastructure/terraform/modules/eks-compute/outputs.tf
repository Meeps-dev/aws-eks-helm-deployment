output "oidc_provider_arn" {
  description = "ARN of the IAM OIDC provider used by IRSA."
  value       = aws_iam_openid_connect_provider.cluster.arn
}

output "vpc_cni_role_arn" {
  description = "ARN of the VPC CNI IRSA role."
  value       = aws_iam_role.vpc_cni.arn

  depends_on = [
    aws_iam_role_policy_attachment.vpc_cni,
  ]
}

output "vpc_cni_role_name" {
  description = "Name of the VPC CNI IRSA role."
  value       = aws_iam_role.vpc_cni.name
}

output "launch_template_id" {
  description = "ID of the managed-node launch template."
  value       = aws_launch_template.nodes.id
}

output "launch_template_latest_version" {
  description = "Latest launch-template version."
  value       = aws_launch_template.nodes.latest_version
}

output "node_group_name" {
  description = "Name of the EKS managed node group."
  value       = aws_eks_node_group.this.node_group_name
}

output "node_group_arn" {
  description = "ARN of the EKS managed node group."
  value       = aws_eks_node_group.this.arn
}

output "node_group_status" {
  description = "Current status of the managed node group."
  value       = aws_eks_node_group.this.status
}

output "managed_addon_versions" {
  description = "Pinned versions installed for core EKS add-ons."

  value = {
    vpc_cni                = aws_eks_addon.vpc_cni.addon_version
    coredns                = aws_eks_addon.coredns.addon_version
    kube_proxy             = aws_eks_addon.kube_proxy.addon_version
    eks_pod_identity_agent = aws_eks_addon.pod_identity_agent.addon_version
  }
}
