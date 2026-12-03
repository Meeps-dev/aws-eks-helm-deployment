output "role_arn" {
  description = "ARN of the application Pod Identity role."
  value       = aws_iam_role.this.arn
}

output "role_name" {
  description = "Name of the application IAM role."
  value       = aws_iam_role.this.name
}

output "policy_arn" {
  description = "ARN of the scoped secret access policy."
  value       = aws_iam_policy.secret_access.arn
}

output "secret_arn" {
  description = "Exact ARN of the application database secret."
  value       = aws_secretsmanager_secret.database.arn
}

output "secret_name" {
  description = "Name of the application database secret."
  value       = aws_secretsmanager_secret.database.name
}

output "association_id" {
  description = "EKS Pod Identity association identifier."
  value       = aws_eks_pod_identity_association.application[var.service_account_name].association_id
}
