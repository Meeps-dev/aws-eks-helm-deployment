resource "aws_eks_pod_identity_association" "application" {
  cluster_name    = var.cluster_name
  namespace       = var.namespace
  service_account = var.service_account_name

  role_arn = aws_iam_role.this.arn

  disable_session_tags = false

  depends_on = [
    aws_iam_role_policy_attachment.secret_access,
  ]

  tags = {
    Name    = "${var.name_prefix}-app-identity"
    purpose = "application-pod-identity"
  }
}
