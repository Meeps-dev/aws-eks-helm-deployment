output "cluster_role_arn" {
  description = "ARN of the EKS control-plane IAM role."
  value       = aws_iam_role.cluster.arn

  depends_on = [
    aws_iam_role_policy_attachment.cluster_policy,
  ]
}

output "cluster_role_name" {
  description = "Name of the EKS control-plane IAM role."
  value       = aws_iam_role.cluster.name
}

output "node_role_arn" {
  description = "ARN of the managed-node IAM role."
  value       = aws_iam_role.node.arn

  depends_on = [
    aws_iam_role_policy_attachment.node_worker,
    aws_iam_role_policy_attachment.node_ecr_pull,
  ]
}

output "node_role_name" {
  description = "Name of the managed-node IAM role."
  value       = aws_iam_role.node.name
}

output "administrator_role_arn" {
  description = "ARN of the dedicated cluster-administrator role."
  value       = aws_iam_role.administrator.arn

  depends_on = [
    aws_iam_role_policy_attachment.administrator_aws_access,
  ]
}

output "administrator_role_name" {
  description = "Name of the dedicated cluster-administrator role."
  value       = aws_iam_role.administrator.name
}

output "node_managed_policy_arns" {
  description = "AWS-managed policies attached to the node role."

  value = [
    aws_iam_role_policy_attachment.node_worker.policy_arn,
    aws_iam_role_policy_attachment.node_ecr_pull.policy_arn,
  ]
}
