output "role_arn" {
  description = "ARN of the controller IRSA role."
  value       = aws_iam_role.this.arn

  depends_on = [
    aws_iam_role_policy_attachment.this,
  ]
}

output "role_name" {
  description = "Name of the controller IAM role."
  value       = aws_iam_role.this.name
}

output "policy_arn" {
  description = "ARN of the controller IAM policy."
  value       = aws_iam_policy.this.arn
}
