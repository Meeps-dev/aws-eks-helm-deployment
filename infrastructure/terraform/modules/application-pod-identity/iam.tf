data "aws_iam_policy_document" "assume_role" {
  statement {
    sid    = "AllowEksPodIdentity"
    effect = "Allow"

    principals {
      type        = "Service"
      identifiers = ["pods.eks.amazonaws.com"]
    }

    actions = [
      "sts:AssumeRole",
      "sts:TagSession",
    ]

    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/eks-cluster-arn"
      values   = [var.cluster_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/kubernetes-namespace"
      values   = [var.namespace]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/kubernetes-service-account"
      values   = [var.service_account_name]
    }
  }
}

resource "aws_iam_role" "this" {
  name        = "${var.name_prefix}-app-role"
  description = "Dedicated EKS Pod Identity role for the FastAPI application."

  assume_role_policy = data.aws_iam_policy_document.assume_role.json

  tags = {
    Name    = "${var.name_prefix}-app-role"
    purpose = "application-pod-identity"
  }
}

data "aws_iam_policy_document" "secret_access" {
  statement {
    sid    = "ReadApplicationDatabaseSecret"
    effect = "Allow"

    actions = [
      "secretsmanager:GetSecretValue",
      "secretsmanager:DescribeSecret",
    ]

    resources = [
      aws_secretsmanager_secret.database.arn,
    ]
  }
}

resource "aws_iam_policy" "secret_access" {
  name        = "${var.name_prefix}-app-secrets-policy"
  description = "Read-only access to the application's database secret."

  policy = data.aws_iam_policy_document.secret_access.json

  tags = {
    Name    = "${var.name_prefix}-app-secrets-policy"
    purpose = "application-secret-access"
  }
}

resource "aws_iam_role_policy_attachment" "secret_access" {
  role       = aws_iam_role.this.name
  policy_arn = aws_iam_policy.secret_access.arn
}
